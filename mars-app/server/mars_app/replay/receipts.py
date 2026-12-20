"""Resolve measured seeds without following any path named in an evaluation receipt."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from math import isclose
from statistics import median

from .fields import key, metrics, obj, unpack

SCOPE = ("run_id", "task_id", "binding_id", "project_id")
MAX_SEEDS = 32
IDENTITY = SCOPE + (
    "experiment_id",
    "candidate_id",
    "commit",
    "condition_fingerprint",
    "dataset",
    "stage",
    "seed",
    "steps",
    "completed_steps",
    "target_steps",
    "baseline",
    "route",
    "iteration",
    "run_dir",
)
SUMMARY_IDENTITY = tuple(k for k in IDENTITY if k != "run_dir")


def agrees(left, right, fields=IDENTITY):
    return all(
        k not in left or k not in right or (type(left[k]) is type(right[k]) and left[k] == right[k]) for k in fields
    )


def matches(expected, actual):
    return bool(expected) and all(k in actual and isclose(v, actual[k], rel_tol=1e-10) for k, v in expected.items())


def unique(values, kind):
    return (
        isinstance(values, list)
        and 0 < len(values) <= MAX_SEEDS
        and all(type(x) is kind for x in values)
        and len(set(values)) == len(values)
    )


def _completed(record, steps):
    # Zero requests the project's full budget. Its actual step count can be a positive integer.
    if type(steps) is not int or steps < 0:
        return False
    target = record.get("target_steps", steps)
    actual = record.get("completed_steps", target)
    return (
        type(target) is int
        and type(actual) is int
        and min(target, actual) >= 0
        and (not steps or target == steps)
        and (not target or actual == target)
    )


def observation(index, event, activity, sample):
    """Extract only join keys and numeric results from a completed evaluation."""
    inputs = obj(activity.get("inputs"))
    output = obj(activity.get("output"))
    raw = output.get("stdout")
    result = unpack(raw.strip().splitlines()[-1]) if isinstance(raw, str) and raw.strip() else {}
    valid = (
        activity.get("activity_id", event.get("activity_id")) == event.get("activity_id")
        and agrees(activity, event, ("tag", "family", "iteration"))
        and agrees(inputs, result)
        and agrees(inputs, sample)
        and activity.get("status", "completed") == "completed"
        and output.get("returncode", 0) == 0
        and result.get("ok", True) is True
        and _completed(result, sample["steps"])
    )
    identity = {k: result[k] for k in IDENTITY if k in result}
    return {
        **sample,
        "index": index,
        "inputs": inputs,
        "identity": identity,
        "valid": valid,
        "metrics": metrics(result.get("metrics")),
    }


def medians(measured, names):
    return {k: median(values[k] for values in measured.values()) for k in names}


@dataclass
class Measurement:
    """Private provenance stays separate from the public evaluation row."""

    row: dict
    record: dict
    values: dict = field(default_factory=dict)
    budgets: dict = field(default_factory=dict)
    scope: dict = field(default_factory=dict)
    commit: str = ""
    fingerprint: str = ""


def _group(group, entry, arm, ids, *, nested):
    row, record = arm.row, arm.record
    seeds = [obj(m).get("seed") for m in group]
    if not unique(seeds, int) or (row["seeds"] and set(seeds) != set(row["seeds"])):
        return {}
    declared = [key(m.get("experiment_id")) for m in group if "experiment_id" in m]
    if declared and (len(declared) != len(group) or not all(declared) or not unique(declared, str)):
        return {}
    if ids and sorted(ids) != sorted(declared):
        return {}
    baseline = entry["id"] == "baseline"
    expected = {"stage": row["stage"], "dataset": row["dataset"], "baseline": baseline}
    if not agrees(record, expected):
        return {}
    # Older inline seed_results inherit the enclosing evaluation's identity.
    # Standalone receipts must always identify themselves.
    defaults = {k: record[k] for k in SUMMARY_IDENTITY if k in record}
    defaults.setdefault("commit", entry["commit"])
    defaults.setdefault("candidate_id", entry["id"])
    members = {}
    for member in group:
        if nested:
            member = {"ok": True, **expected, **defaults, **member}
        steps = member.get("steps")
        commit = key(member.get("commit"))
        candidate = member.get("candidate_id")
        if (
            member.get("ok") is not True
            or member.get("baseline") is not baseline
            or member.get("dataset") != row["dataset"]
            or member.get("stage") != row["stage"]
            or not _completed(member, steps)
            or not _completed(record, steps)
            or not agrees(member, record, SUMMARY_IDENTITY)
            or (not commit and (not nested or member.get("commit") != ""))
            or ("condition_fingerprint" in member and not key(member["condition_fingerprint"]))
            or not row["metrics"].keys() <= metrics(member.get("metrics")).keys()
        ):
            return {}
        if baseline:
            if candidate not in ("baseline", "baseline:" + commit):
                return {}
        elif candidate != entry["id"] or commit != entry["commit"]:
            return {}
        members[member["seed"]] = member
    for field_name in ("commit", "steps", "condition_fingerprint"):
        if len({m.get(field_name) for m in members.values()}) != 1:
            return {}
    if "run_dir" in record and not any(m.get("run_dir") == record["run_dir"] for m in members.values()):
        return {}
    return members


def _compatible(obs, expected, member, label):
    data = obs["inputs"]
    return (
        obs["valid"]
        and agrees(data, expected)
        and agrees(data, label)
        and agrees(data, member)
        and agrees(obs["identity"], member)
        and agrees(obs["identity"], label)
        and (not member.get("run_dir") or member["run_dir"] == data.get("output"))
        and obs["steps"] == member["steps"]
        and matches(metrics(member["metrics"]), obs["metrics"])
    )


def _events(row, observations, expected, members, labels, cached):
    indices = []
    for seed in row["seeds"]:
        events = [obs for obs in observations if type(obs["seed"]) is int and obs["seed"] == seed]
        # A completed cache hit has a receipt but does not launch a new command.
        if not events and seed in cached:
            continue
        hits = [obs["index"] for obs in events if _compatible(obs, expected, members[seed], labels.get(seed, {}))]
        if len(hits) != 1:
            return "ambiguous" if hits else "conflict"
        indices.extend(hits)
    if len(indices) != len(row["seeds"]):
        return "measured"
    row.update(sample_indices=indices, index=max(indices))
    return "linked"


class Ledger:
    def __init__(self, reader):
        self.by_id = defaultdict(list)
        self.by_folder = defaultdict(list)
        budget = obj(reader.load("budget.json"))
        self.present = "evaluations" in budget
        for receipt in obj(budget.get("evaluations")).values():
            result = obj(obj(receipt).get("result"))
            eid = key(result.get("experiment_id"))
            if eid:
                self.by_id[eid].append(receipt)
            folder = result.get("run_dir")
            if isinstance(folder, str) and folder:
                # Different stages can reuse a cache directory, but have distinct experiment IDs.
                self.by_folder[folder, key(result.get("stage"))].append(receipt)

    def _receipts(self, record, ids, stage):
        if not self.present:
            return "", []
        if ids:
            buckets = [self.by_id.get(eid, []) for eid in ids]
        elif "run_dir" in record:
            buckets = [self.by_folder.get((record["run_dir"], stage), [])]
        else:
            return "missing", []
        if any(not hits for hits in buckets):
            return "missing", []
        if any(len(hits) != 1 for hits in buckets):
            return "ambiguous", []
        receipts = [hits[0] for hits in buckets]
        for receipt in receipts:
            member = receipt["result"]
            folder = member.get("run_dir")
            if "label" in receipt and not isinstance(receipt["label"], dict):
                return "conflict", []
            if receipt.get("status") != "completed" or (
                "run_dir" in member and (not isinstance(folder, str) or not folder)
            ):
                return "conflict", []
            if folder and len(self.by_folder[folder, stage]) != 1:
                return "ambiguous", []
            if len(self.by_id.get(key(member.get("experiment_id")), [])) != 1:
                return "ambiguous", []
        return "", receipts

    def resolve(self, arm, entry, embedded, observations):
        row, record = arm.row, arm.record
        ids = record.get("evaluation_ids", [])
        if "evaluation_ids" in record and (not unique(ids, str) or not all(key(i) for i in ids)):
            return "conflict"
        if "run_dir" in record and (not isinstance(record["run_dir"], str) or not record["run_dir"]):
            return "conflict"
        if row["seeds"] is None or ("steps" in record and (type(row["steps"]) is not int or row["steps"] < 0)):
            return "conflict"
        if record.get("ok", True) is not True or entry.get("identity_conflict"):
            return "conflict"
        failure, receipts = self._receipts(record, ids, row["stage"])
        if failure:
            return failure
        raw = [r["result"] for r in receipts]
        if not raw and not embedded:
            return "missing"
        members = _group(raw or embedded, entry, arm, ids, nested=not raw)
        if not members:
            return "conflict"
        if raw and embedded:
            saved = _group(embedded, entry, arm, ids, nested=True)
            if saved.keys() != members.keys() or any(
                not agrees(m, saved[seed]) or not matches(metrics(m["metrics"]), metrics(saved[seed]["metrics"]))
                for seed, m in members.items()
            ):
                return "conflict"
        if not agrees(record, {"seed_count": len(members)}, ("seed_count",)):
            return "conflict"
        labels = {r["result"]["seed"]: obj(r.get("label")) for r in receipts}
        expected = {"route": entry["family"], "iteration": entry["iteration"], "stage": row["stage"]}
        for seed, member in members.items():
            label = labels.get(seed, {})
            if not agrees(label, member) or not agrees(label, expected) or not agrees(member, expected):
                return "conflict"
            scope = {k: source[k] for source in (member, label, record) for k in SCOPE if k in source}
            if (
                not agrees(label, record, SCOPE)
                or not all(key(value) for value in scope.values())
                or (arm.values and arm.scope != scope)
            ):
                return "conflict"
            arm.scope = scope
            arm.values[seed] = metrics(member["metrics"])
            arm.budgets[seed] = member.get("completed_steps", member.get("target_steps", member["steps"]))
        if not matches(row["metrics"], medians(arm.values, row["metrics"])):
            return "conflict"
        first = next(iter(members.values()))
        arm.commit = first["commit"]
        arm.fingerprint = first.get("condition_fingerprint", "")
        if "condition_fingerprint" in record and (
            not arm.fingerprint or record["condition_fingerprint"] != arm.fingerprint
        ):
            return "conflict"
        row["steps"] = first["steps"]
        row["seeds"] = row["seeds"] or sorted(members)
        if observations:
            cached = {m["seed"] for m in raw if m.get("cache_hit") is True}
            return _events(row, observations, expected, members, labels, cached)
        return "measured"
