"""Project all candidate parents, keeping submitted measurements separate from failed attempts."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from ..domain.identity import CandidateRef, RunRef
from ..domain.models import EvolutionGraph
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
    saved = obj(reader.load(folder / "diff.json"))
    if not saved:
        return []
    if any(saved.get(key) != node[key] for key in ("commit", "base_commit")):
        reader.warnings.append("Skipped mismatched code changes")
        return []
    preview = []
    remaining = 16384
    for file in rows(saved.get("files"))[:12]:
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
            if len(lines) == 80 or len(line) + 1 > remaining:
                break
            lines.append(line)
            remaining -= len(line) + 1
        if lines:
            preview.append({"path": name, "patch": "\n".join(lines)})
    return preview


def _candidate_id(record: dict) -> str:
    value = text(record.get("branch")) or text(record.get("candidate_id")) or text(record.get("id"))
    return value.removeprefix("cand/")


def _parents(record: dict) -> list[str]:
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
    if "history" in route:
        submitted = [item for item in rows(route["history"]) if item.get("iteration") == iteration]
        if len(submitted) != 1:
            return None
        if any(submitted[0][key] != record.get(key) for key in ("branch", "commit") if key in submitted[0]):
            return None
    proposal = obj(route.get("proposal"))
    reference = text(obj(route.get("proposal_ref")).get("reference"))
    pid = text(proposal.get("id")) or text(route.get("proposal_id")) or text(route.get("id"))
    matches = []
    for plan in proposals:
        if plan["proposal_id"] != pid or not plan["handoff"]:
            continue
        if proposal and not all(plan["handoff"].get(key) == value for key, value in proposal.items()):
            continue
        if reference and plan["reference"] != reference:
            continue
        if "proposal_round" in route and str(route["proposal_round"]).removeprefix("r") != plan["round_id"][1:]:
            continue
        matches.append(plan)
    return matches[0] if len(matches) == 1 else None


def _attempts(reader: Reader, folder: Path | None, record: dict) -> list[dict]:
    precheck = obj(record.get("pretrain"))
    journal = obj(reader.load(folder / "pretrain.json")) if folder else {}
    attempts = rows(journal.get("attempts", precheck.get("attempts")))
    if precheck.get("repairs", len(attempts)) != len(attempts):
        reader.warnings.append("Incomplete precheck history")
        return []
    base, _, count = _candidate_id(record).rpartition("-repair")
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


def _records(reader: Reader, routes: dict):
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
                if key in found and _candidate_id(record) and _candidate_id(record) != _candidate_id(found[key][0]):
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


def evolution(reader: Reader, ref: RunRef, proposals: list[dict]) -> EvolutionGraph:
    final = "step2/routes_final.json"
    snapshot = reader.load(final if reader.permitted(final) else "step2/families.json")
    entries = rows(obj(snapshot).get("routes", snapshot))
    counts = Counter(text(route.get("id")) for route in entries)
    routes = {route["id"]: route for route in entries if text(route.get("id")) and counts[text(route["id"])] == 1}
    ledger = Measurements(reader)
    nodes = {}
    edges = []
    parents = {}
    for family, number, record, folder in _records(reader, routes):
        cid = _candidate_id(record) or f"{family}-i{number}"
        if cid in nodes:
            reader.warnings.append(f"Duplicate candidate: {cid}")
            continue
        route = routes.get(family, {"id": family} if snapshot is None else {})
        precheck = obj(record.get("pretrain"))
        node = {
            **CandidateRef(ref, family, number).as_dict(),
            "id": cid,
            "kind": "candidate",
            "commit": text(record.get("commit")),
            "base_commit": text(record.get("base_commit")),
            "parents": [],
            "origin": _origin(route, proposals, record, number),
            "task": text(obj(record.get("task")).get("summary")),
            "status": text(record.get("status")) or text(obj(record.get("decision")).get("verdict")),
            "precheck": precheck.get("passed"),
            "repairs": precheck.get("repairs"),
            "attempts": _attempts(reader, folder, record),
        }
        reused = record.get("status") == "duplicate" or record.get("duplicate_of") or record.get("reused_candidate")
        nodes[cid] = node
        parents[cid] = node["parents"]
        for source in _parents(record):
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
        node["measurements"] = [] if reused else ledger.for_candidate(node, evidence)
    # Parents outside this run are references, never fabricated local iterations.
    for edge in edges:
        source = edge["source"]
        if source not in nodes:
            kind = "baseline" if source.startswith("baseline:") or source in {"baseline", "mars/base"} else "external"
            nodes[source] = {"id": source, "kind": kind, "parents": []}
    return EvolutionGraph(ref, list(nodes.values()), edges)
