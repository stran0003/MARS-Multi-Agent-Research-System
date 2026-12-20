"""Pair the measured seeds for each candidate with its own recorded baseline."""

from __future__ import annotations

from .fields import key, metrics, number, obj
from .receipts import MAX_SEEDS, Ledger, Measurement, matches, medians, observation, unique

__all__ = ["ScoreBook", "observation"]

MAX_DATASETS = 40


def _comparison(left, right, names):
    return {
        "baseline": {k: left[k] for k in names},
        "candidate": {k: right[k] for k in names},
        "delta": {k: right[k] - left[k] for k in names},
    }


def _pair(ref, arm, versions):
    if not ref:
        return "unknown"
    left, right = ref.row, arm.row
    traces = {left["trace"], right["trace"]}
    if "conflict" in traces or "ambiguous" in traces:
        return "conflict"
    if "missing" in traces:
        return "unknown"
    if (
        left["steps"] != right["steps"]
        or ref.budgets != arm.budgets
        or ref.fingerprint != arm.fingerprint
        or ref.scope != arm.scope
        or (versions and versions != {ref.commit})
        or ("baseline_metrics" in arm.record and not matches(left["metrics"], metrics(arm.record["baseline_metrics"])))
    ):
        return "conflict"
    names = [k for k in right["metrics"] if k in left["metrics"]]
    if not names:
        return "unknown"
    right["pairs"] = [
        dict(seed=seed, **_comparison(ref.values[seed], arm.values[seed], names)) for seed in right["seeds"]
    ]
    # This is the difference of the two medians. Median per-seed differences need not agree.
    right["medians"] = _comparison(medians(ref.values, names), medians(arm.values, names), names)
    return "matched"


def _seed_data(record, confirm, dataset, baseline):
    seeds = record.get("seeds", [])
    embedded = record.get("seed_results", [])
    if "seeds" in record and not unique(seeds, int):
        return None, []
    if confirm is not None:
        declared = confirm.get("seeds")
        if not unique(declared, int) or (seeds and set(declared) != set(seeds)):
            return None, []
        seeds = declared
        if not baseline and "results" in confirm:
            raw = confirm["results"]
            if (
                not isinstance(raw, list)
                or len(raw) > MAX_DATASETS * MAX_SEEDS
                or not all(isinstance(item, dict) for item in raw)
            ):
                return None, []
            results = [item for item in raw if item.get("dataset") == dataset]
            if not results or ("seed_results" in record and embedded != results):
                return None, []
            embedded = results
    if (
        not isinstance(embedded, list)
        or len(embedded) > MAX_SEEDS
        or any(not isinstance(item, dict) for item in embedded)
    ):
        return None, []
    if "seed_results" in record and not embedded:
        return None, []
    if not embedded and "seed" in record:
        embedded = [record]
    return seeds, embedded


class ScoreBook:
    """Only screen and verify share run-wide baselines. Confirmation belongs to one candidate."""

    def __init__(self, reader, samples):
        self.reader = reader
        self.samples = samples
        self.ledger = Ledger(reader)
        self.rows = []
        self.controls = {}

    def _read(self, entry, stage, values, confirm=None, owner=None):
        results = {}
        for name, data in list(obj(values).items())[:MAX_DATASETS]:
            dataset = key(name)
            record = obj(data)
            scores = metrics(record.get("metrics"))
            if not dataset or not scores:
                continue
            if len(self.rows) >= 1000:
                self.reader.warnings.add("评测条目达到上限")
                break
            seeds, embedded = _seed_data(record, confirm, dataset, entry["id"] == "baseline")
            row = {
                "candidate": entry["id"],
                "stage": stage,
                "dataset": dataset,
                "metrics": scores,
                "steps": number(record.get("steps")),
                "seeds": seeds,
                "passed": record.get("passed") if type(record.get("passed")) is bool else None,
                "index": None,
                "sample_indices": [],
            }
            arm = Measurement(row, record)
            observations = self.samples.get((entry["family"], entry["iteration"], stage, dataset), [])
            row["trace"] = self.ledger.resolve(arm, entry, embedded, observations)
            if row["trace"] == "conflict":
                self.reader.warnings.add("评测明细与汇总不一致")
            elif row["trace"] == "ambiguous":
                self.reader.warnings.add("评测记录无法唯一定位")
            row["seeds"] = row["seeds"] or []
            if owner:
                row["baseline_for"] = [owner]
            results[dataset] = arm
            self.rows.append(row)
        return results

    def baseline(self, stage, values, confirm=None, owner=None):
        entry = {"id": "baseline", "family": "baseline", "iteration": None, "commit": ""}
        controls = self._read(entry, stage, values, confirm, owner)
        if not owner:
            self.controls[stage] = controls
        return controls

    def candidate(self, entry, evidence, verify, parents, base_commit):
        versions = {p.removeprefix("baseline:") for p in parents if isinstance(p, str) and p.startswith("baseline:")}
        if versions and len(parents) == 1 and base_commit is not None:
            versions.add(key(base_commit))
        confirm = obj(evidence.get("confirm"))
        controls = self.baseline("confirm", confirm.get("baseline"), confirm, entry["id"])
        entry["confirmation"] = confirm.get("passed") if type(confirm.get("passed")) is bool else None
        if entry["confirmation"] and (
            obj(confirm.get("assessment")).get("feasible", True) is not True
            or any(obj(r).get("passed", True) is not True for r in obj(confirm.get("median")).values())
        ):
            entry["confirmation"] = None
            self.reader.warnings.add("多种子确认的通过状态不一致")
        for stage, values in (
            ("screen", evidence.get("screen")),
            ("verify", verify),
            ("confirm", confirm.get("median")),
        ):
            baselines = controls if stage == "confirm" else self.controls.get(stage, {})
            measured = self._read(entry, stage, values, confirm if stage == "confirm" else None)
            for name, arm in measured.items():
                arm.row["pairing"] = _pair(baselines.get(name), arm, versions)
                if arm.row["pairing"] == "conflict":
                    self.reader.warnings.add("候选与基线的评测条件不一致")
