"""Project all candidate parents, keeping submitted measurements separate from failed attempts."""

from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path

from ..domain.identity import CandidateRef, RunRef
from ..domain.models import EvolutionGraph
from .legacy_artifacts_git import git_files
from .legacy_artifacts_io import Reader, obj, rows, text
from .legacy_artifacts_measurements import Measurements

_SENSITIVE = re.compile(
    r"password|passwd|credential|secret|token|api[_-]?key|authorization|bearer|private[ _-]?key|"
    r"sk-[\w-]{12,}|gh[pousr]_\w+|AKIA[A-Z0-9]{16}|[a-z]:[\\/]|\\\\|(?<![\w.])/\w|://",
    re.IGNORECASE,
)


def _diff(reader: Reader, folder: Path, node: dict) -> list[dict]:
    """Return a bounded preview of changed lines from the submitted version only."""
    if not node["commit"] or not node["base_commit"]:
        return []
    path = folder / "diff.json"
    if path.exists() or path.is_symlink():
        saved = obj(reader.load(path))
        if not saved:
            return []
        if any(saved.get(key) != node[key] for key in ("commit", "base_commit")):
            reader.warnings.append("Skipped mismatched code changes")
            return []
        files = rows(saved.get("files"))
    else:
        files = git_files(reader, node["base_commit"], node["commit"])
    preview = []
    remaining = 16384
    for file in files[:12]:
        name = text(file.get("path"))
        if len(name) > 240 or ".." in name or not re.fullmatch(r"(?:[\w.-]+/)*[\w.-]+", name):
            continue
        if _SENSITIVE.search(name) or re.search(r"(^|/)\.env|\.(pem|key|p12)$", name, re.IGNORECASE):
            continue
        lines = []
        for line in text(file.get("patch")).splitlines():
            if not line.startswith(("+", "-")) or line.startswith(("+++ ", "--- ")):
                continue
            if len(line) > 512 or _SENSITIVE.search(line):
                line = line[0] + " […]"
            size = len(line.encode("utf-8", errors="replace")) + 1
            if len(lines) == 80 or size > remaining:
                break
            lines.append(line)
            remaining -= size
        if lines:
            preview.append({"path": name, "patch": "\n".join(lines)})
    return preview


def candidate_id(record: dict) -> str:
    value = text(record.get("branch")) or text(record.get("candidate_id")) or text(record.get("id"))
    return value.removeprefix("cand/")


def parent_ids(record: dict) -> list[str]:
    declared = record.get("parents")
    if isinstance(declared, list):
        parents = [text(item) or text(obj(item).get("id")) for item in declared]
    else:
        parent = text(record.get("parent_branch"))
        if parent == "mars/base" and text(record.get("base_commit")):
            parent = "baseline:" + record["base_commit"]
        parents = [parent]
    return list(dict.fromkeys(name.removeprefix("cand/") for name in parents if name))


def _origin(route: dict, proposals: list[dict], record: dict, iteration: int) -> dict | None:
    """Evolution round numbers and research round numbers are independent."""
    if route.get("history"):
        submitted = [item for item in rows(route["history"]) if item.get("iteration") == iteration]
        if len(submitted) != 1:
            return None
        if any(submitted[0][key] != record.get(key) for key in ("branch", "commit") if key in submitted[0]):
            return None
    proposal = obj(route.get("proposal"))
    ref = obj(route.get("proposal_ref"))
    reference = text(ref.get("reference"))
    pid = text(ref.get("id")) or text(proposal.get("id")) or text(route.get("proposal_id")) or text(route.get("id"))
    round_id = "r" + str(route["proposal_round"]).removeprefix("r") if "proposal_round" in route else ""
    matches = []
    for plan in proposals:
        if plan["proposal_id"] != pid or (round_id and round_id != plan["round_id"]):
            continue
        if reference and plan["reference"] != reference:
            continue
        matches.append(plan)
    if not matches:
        for source in (ref, proposal):
            if pid and text(source.get("id")) == pid and text(source.get("title")):
                return {"round_id": round_id or "r0", "proposal_id": pid, "title": text(source["title"])}
    if len(matches) > 1:
        handed = [plan for plan in matches if plan["handoff"]]
        if len(handed) == 1:
            return handed[0]
        matches = [plan for plan in handed if proposal and all(
            proposal.get(key) == value for key, value in plan["handoff"].items()
        )]
    return matches[0] if len(matches) == 1 else None


def _checks(evidence: dict) -> dict:
    checks = {}
    for name, report in obj(evidence.get("checks")).items():
        fields = {}
        for key, value in obj(report).items():
            if isinstance(value, (bool, int)) or (isinstance(value, float) and math.isfinite(value)):
                fields[key] = value
            elif isinstance(value, str) and value.strip():
                fields[key] = value[:512]
            if len(fields) == 64:
                break
        if fields:
            checks[name] = fields
        if len(checks) == 12:
            break
    return checks


def _attempts(reader: Reader, folder: Path | None, record: dict) -> list[dict]:
    precheck = obj(record.get("pretrain"))
    journal = obj(reader.load(folder / "pretrain.json")) if folder else {}
    attempts = rows(journal.get("attempts", precheck.get("attempts")))
    if precheck.get("repairs", len(attempts)) != len(attempts):
        reader.warnings.append("Incomplete precheck history")
        return []
    base, _, count = candidate_id(record).rpartition("-repair")
    result = []
    for index, attempt in enumerate(attempts):
        rejected = text(attempt.get("repair_from"))
        expected = base + (f"-repair{index}" if index else "")
        if base and (count != str(len(attempts)) or attempt.get("candidate", expected) != expected):
            reader.warnings.append("Conflicting precheck candidate")
            return []
        if rejected and rejected == record.get("commit"):
            reader.warnings.append("Conflicting precheck commit")
            continue
        report = obj(obj(attempt.get("report")).get("consistency"))
        result.append(
            {
                "candidate": text(attempt.get("candidate")),
                "failed": text(attempt.get("failed")),
                "repair_from": rejected,
                "mismatches": rows(report.get("mismatches")),
                "task": text(obj(attempt.get("task")).get("summary")),
            }
        )
    return result


def evolution_records(reader: Reader, routes: dict):
    """Prefer the durable iteration record. A route snapshot can fill missing history."""
    found = {}
    for folder in reader.dirs("step2", r"[\w.-]+"):
        if folder.name in {"rounds", "baseline"}:
            continue
        for iteration in reader.dirs(folder, r"i[0-9]+"):
            key = (folder.name, int(iteration.name[1:]))
            record = obj(reader.load(iteration / "record.json"))
            if record:
                found[key] = (record, iteration)
    for family, route in routes.items():
        for record in rows(route.get("history")):
            number = record.get("iteration")
            if type(number) is int and number >= 0:
                key = (family, number)
                if key in found and candidate_id(record) and candidate_id(record) != candidate_id(found[key][0]):
                    reader.warnings.append("Route snapshot disagrees with submitted candidate")
                found.setdefault(key, (record, None))
    for (family, number), (record, folder) in sorted(found.items()):
        if record.get("family", family) != family or record.get("iteration", number) != number:
            reader.warnings.append("Conflicting route or iteration in candidate record")
            continue
        yield family, number, record, folder


def _would_cycle(parents: dict, source: str, target: str) -> bool:
    pending = [source]
    seen = set()
    while pending:
        current = pending.pop()
        if current == target:
            return True
        if current not in seen:
            seen.add(current)
            pending.extend(parents.get(current, []))
    return False


def route_snapshot(reader: Reader):
    final = "step2/routes_final.json"
    snapshot = reader.load(final if reader.permitted(final) else "step2/families.json")
    entries = rows(obj(snapshot).get("routes", snapshot))
    counts = Counter(text(route.get("id")) for route in entries)
    routes = {route["id"]: route for route in entries if text(route.get("id")) and counts[text(route["id"])] == 1}
    return snapshot, routes


def evolution(reader: Reader, ref: RunRef, proposals: list[dict]) -> EvolutionGraph:
    snapshot, routes = route_snapshot(reader)
    ledger = Measurements(reader)
    nodes = {}
    edges = []
    parents = {}
    for family, number, record, folder in evolution_records(reader, routes):
        cid = candidate_id(record) or f"{family}-i{number}"
        if cid in nodes:
            reader.warnings.append(f"Duplicate candidate: {cid}")
            continue
        route = routes.get(family, {"id": family} if snapshot is None else {})
        precheck = obj(record.get("pretrain"))
        decision = obj(record.get("decision"))
        node = {
            **CandidateRef(ref, family, number).as_dict(),
            "id": cid,
            "kind": "candidate",
            "commit": text(record.get("commit")),
            "base_commit": text(record.get("base_commit")),
            "parents": [],
            "origin": _origin(route, proposals, record, number),
            "task": text(obj(record.get("task")).get("summary")),
            "status": text(record.get("status")) or text(decision.get("verdict")),
            "decision_summary": text(obj(decision.get("conclusion")).get("text")) or text(decision.get("reason")),
            "decision_detail": text(decision.get("mechanism_assessment"))[:1200],
            "precheck": precheck.get("passed"),
            "repairs": precheck.get("repairs"),
            "attempts": _attempts(reader, folder, record),
        }
        reused = record.get("status") == "duplicate" or record.get("duplicate_of") or record.get("reused_candidate")
        nodes[cid] = node
        parents[cid] = node["parents"]
        for source in parent_ids(record):
            if _would_cycle(parents, source, cid):
                reader.warnings.append("Skipped cyclic parent reference")
                continue
            node["parents"].append(source)
            edges.append({"source": source, "target": cid})
        evidence = obj(record.get("evidence"))
        node["diff"] = []
        if folder and not reused:
            node["diff"] = _diff(reader, folder, node)
            evidence = evidence or obj(reader.load(folder / "measurement.json"))
            if "verify" not in evidence:
                evidence = {**evidence, "verify": obj(reader.load(folder / "acceptance.json"))}
        if reused:
            evidence = {}
        if not node["status"]:
            node["status"] = "screen_failed" if evidence.get("screen_passed") is False else text(record.get("result_level"))
        node["checks"] = _checks(evidence)
        node["stage_errors"] = [
            {"stage": stage, "dataset": dataset, "error": error}
            for stage in ("screen", "verify")
            for dataset, result in obj(evidence.get(stage)).items()
            if obj(result).get("ok") is False and (error := text(result.get("error")))
        ]
        node["measurements"] = [] if reused else ledger.for_candidate(node, evidence)
    # Parents outside this run are references, never fabricated local iterations.
    for edge in edges:
        source = edge["source"]
        if source not in nodes:
            kind = "baseline" if source.startswith("baseline:") or source in {"baseline", "mars/base"} else "external"
            nodes[source] = {"id": source, "kind": kind, "parents": []}
    project = Reader(reader.root.parent.parent)
    metrics = obj(project.config(".mars/project.yaml").get("metrics"))
    reader.warnings.extend(project.warnings)
    labels = {
        key: label for key, spec in obj(metrics.get("fields")).items()
        if isinstance(key, str) and (label := text(obj(spec).get("label")))
    }
    return EvolutionGraph(ref, list(nodes.values()), edges, labels)
