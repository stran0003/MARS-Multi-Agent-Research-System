"""Match handoffs to route history, and failed attempts to the recorded implementation."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

from .fields import items, key, number, obj, rows
from .reader import Reader


def _canonical(value: object) -> str | None:
    # Keep JSON types distinct, e.g. true is not iteration 1. Never return the snapshot to the client.
    try:
        return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    except (ValueError, RecursionError):
        return None


def _signature(row: dict) -> tuple[str, str, str] | None:
    proposal = obj(row.get("proposal"))
    pid = key(proposal.get("id"))
    spec = proposal.get("implementation_spec")
    if not pid or not (
        any(isinstance(row.get("change"), str) and row["change"].strip() for row in rows(proposal.get("changes")))
        or (isinstance(spec, str) and spec.strip())
        or obj(proposal.get("configuration"))
        or obj(proposal.get("config_change"))
    ):
        return None
    reference = ""
    if "proposal_ref" in row:
        ref = obj(row["proposal_ref"])
        reference = key(ref.get("reference"))
        if (
            not reference
            or reference.startswith("unavailable:")
            or ref.get("id", pid) != pid
            or ref.get("stage", "proposal") != "proposal"
        ):
            return None
    content = _canonical(proposal)
    return (pid, reference, content) if content else None


def _history_matches(route: dict, record: dict, entry: dict) -> bool:
    # A route may be renamed or started in a later round. Neither family nor round alone identifies its proposal.
    history = route.get("history")
    if not isinstance(history, list) or len(history) > 100:
        return False
    snapshots = [
        row
        for row in rows(history)
        if row.get("branch") == record["branch"] or row.get("iteration") == entry["iteration"]
    ]
    if len(snapshots) != 1:
        return False
    snapshot = snapshots[0]
    if (
        snapshot.get("branch") != record["branch"]
        or snapshot.get("commit") != entry["commit"]
        or type(snapshot.get("iteration")) is not int
        or snapshot["iteration"] != entry["iteration"]
    ):
        return False
    for field in ("base_commit", "parents", "round", "family", "task", "code_signature"):
        if field in snapshot and field in record:
            value = _canonical(snapshot[field])
            if value is None or value != _canonical(record[field]):
                return False
    return True


def _spec(proposal: dict, task: dict) -> str:
    proposed = proposal.get("implementation_spec")
    actual = task.get("implementation_spec")
    if not all(isinstance(x, str) and x.strip() for x in (proposed, actual)):
        return "unknown"
    return "same" if proposed.strip() == actual.strip() else "changed"


def _mismatches(attempt: dict) -> list[dict]:
    report = obj(obj(attempt.get("report")).get("consistency"))
    result = []
    for row in rows(report.get("mismatches"))[:6]:
        name = key(row.get("field"))
        declared = number(row.get("declared"))
        measured = items(row.get("measured"), 8)
        if name and declared is not None and measured and all(number(v) is not None for v in measured):
            result.append({"name": name, "declared": declared, "measured": measured})
    return result


def _attempts(journal: dict, entry: dict, proposal: dict) -> list[dict]:
    # repair_from is the *failed* commit used as the parent of the next attempt.
    # The final commit comes only from record.json. A description failure may have no commit.
    attempts = journal.get("attempts")
    count = entry["repairs"]
    if type(count) is not int or not 0 < count <= 16 or not isinstance(attempts, list) or len(attempts) != count:
        return []
    base, _, seq = entry["id"].rpartition("-repair")
    if not base or seq != str(count):
        return []
    result = []
    for i, attempt in enumerate(attempts):
        candidate = base + (f"-repair{i}" if i else "")
        if not isinstance(attempt, dict) or attempt.get("candidate") != candidate:
            return []
        check = key(attempt.get("failed"))
        if not check:
            return []
        commit = key(attempt.get("repair_from"))
        if "repair_from" in attempt and (
            check not in ("consistency", "initialization")
            or not re.fullmatch(r"[a-fA-F0-9]{7,64}", commit)
            or commit.lower() == entry["commit"].lower()
        ):
            return []
        result.append(
            {
                "candidate": candidate,
                "commit": commit,
                "check": check,
                "mismatches": _mismatches(attempt),
                "spec_change": _spec(proposal, obj(attempt.get("task"))),
            }
        )
    return result


class Origins:
    def __init__(self):
        self.duplicates: set[str] = set()
        self.ready = defaultdict(list)
        self.versions: dict[str, tuple[dict, Path]] = {}

    def accept(self, plan: dict, proposal: dict, handoffs: list[dict]) -> bool:
        if len(handoffs) != 1 or not proposal:
            return False
        signature = _signature(handoffs[0])
        if signature and signature[0] == plan["id"] and signature[2] == _canonical(proposal):
            self.ready[signature].append((plan["round"], plan["id"]))
            return True
        return False

    def record(self, entry: dict, record: dict, folder: Path) -> None:
        self.versions[entry["id"]] = (record, folder)

    def connect(self, reader: Reader, plans: list[dict], entries: list[dict]) -> None:
        # An explicit final snapshot, even an empty or unreadable JSON list, supersedes families.json.
        if not entries:
            return
        by_plan = {(plan["round"], plan["id"]): plan for plan in plans}
        final = reader.root / "step2/routes_final.json"
        routes = defaultdict(list)
        for route in reader.collection(final if reader.permitted(final) else "step2/families.json"):
            if family := key(route.get("id")):
                routes[family].append(route)
        for entry in entries:
            entry.update(origin=None, spec_change="unknown", attempts=[], reused=False)
            cid = entry["id"]
            if cid not in self.versions or cid in self.duplicates or entry["identity_conflict"]:
                continue
            record, folder = self.versions[cid]
            evidence = obj(record.get("evidence"))
            entry["reused"] = bool(
                record.get("status") == "duplicate"
                or record.get("duplicate_of")
                or record.get("reused_candidate")
                or evidence.get("duplicate")
                or evidence.get("reused_from")
            )
            if not entry["commit"] or entry["commit"] != record.get("commit") or record.get("branch") != "cand/" + cid:
                continue
            proposal = {}
            found = routes.get(entry["family"], [])
            if len(found) == 1 and _history_matches(found[0], record, entry):
                matches = self.ready.get(_signature(found[0]), [])
                if len(matches) == 1 and matches[0] in by_plan:
                    plan = by_plan[matches[0]]
                    proposal = found[0]["proposal"]
                    entry["origin"] = {"round": plan["round"], "id": plan["id"]}
                    entry["spec_change"] = _spec(proposal, obj(record.get("task")))
                    plan["implementations"].append(cid)
            if entry["repairs"]:
                journal = obj(reader.load(folder / "pretrain.json"))
                entry["attempts"] = _attempts(journal, entry, proposal)
                if not entry["attempts"]:
                    reader.warnings.add("预检退回记录缺失或与最终提交不一致")
