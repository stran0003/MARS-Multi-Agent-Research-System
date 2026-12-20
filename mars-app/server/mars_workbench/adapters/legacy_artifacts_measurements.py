"""Join completed evaluation receipts by identity. Never infer samples from a median."""

from __future__ import annotations

import math
from collections import defaultdict
from statistics import median

from .legacy_artifacts_io import Reader, obj, rows, text


def _metrics(row: dict) -> dict:
    return {
        name: value
        for name, value in obj(row.get("metrics")).items()
        if type(value) in (float, int) and -1e308 <= value <= 1e308
    }


def _agrees(row: dict, expected: dict) -> bool:
    return all(row[key] == expected[key] for key in row.keys() & expected.keys())


class Measurements:
    """Screening and verification can share controls. Confirmation belongs to one submission."""

    def __init__(self, reader: Reader):
        self.controls = {stage: obj(reader.load(f"step2/baseline_{stage}.json")) for stage in ("screen", "verify")}
        budget = obj(reader.load("budget.json"))
        self.has_ledger = "evaluations" in budget
        self.by_id = defaultdict(list)
        self.by_folder = defaultdict(list)
        for receipt in obj(budget.get("evaluations")).values():
            result = obj(obj(receipt).get("result"))
            if ident := text(result.get("experiment_id")):
                self.by_id[ident].append(receipt)
            if directory := text(result.get("run_dir")):
                self.by_folder[directory, text(result.get("stage"))].append(receipt)

    def receipts(self, summary: dict, stage: str) -> list[dict]:
        if not self.has_ledger:
            return []
        ids = summary.get("evaluation_ids")
        if ids is not None:
            if not isinstance(ids, list) or not ids or not all(map(text, ids)) or len(set(ids)) != len(ids):
                raise ValueError
            buckets = [self.by_id[ident] for ident in ids]
        elif directory := text(summary.get("run_dir")):
            buckets = [self.by_folder[directory, stage]]
        else:
            raise LookupError
        if any(not bucket for bucket in buckets):
            raise LookupError
        if any(len(bucket) != 1 for bucket in buckets):
            raise ValueError
        return [bucket[0] for bucket in buckets]

    def samples(self, summary: dict, node: dict, stage: str, dataset: str, baseline: bool) -> dict:
        if not summary:
            raise LookupError
        identity = {"stage": stage, "dataset": dataset, "baseline": baseline}
        place = {
            "route": "baseline" if baseline else node["route_id"],
            "iteration": None if baseline else node["iteration"],
        }
        if not _agrees(summary, identity) or summary.get("ok", True) is not True:
            raise ValueError
        receipts = self.receipts(summary, stage)
        inline = summary.get("seed_results", [summary] if "seed" in summary else [])
        if not isinstance(inline, list) or len(rows(inline)) != len(inline):
            raise ValueError
        if receipts:
            members = []
            for receipt in receipts:
                result = obj(receipt.get("result"))
                label = obj(receipt.get("label"))
                if (
                    receipt.get("status") != "completed"
                    or result.get("ok") is not True
                    or result.get("baseline") is not baseline
                    or result.get("dataset") != dataset
                    or result.get("stage") != stage
                    or not _agrees(label, {**identity, **place})
                    or not _agrees(label, result)
                ):
                    raise ValueError
                members.append(result)
        else:
            members = inline
        if not members:
            raise LookupError
        expected = summary.get("seeds")
        seeds = [row.get("seed") for row in members]
        if not all(type(seed) is int for seed in seeds) or len(seeds) != len(set(seeds)):
            raise ValueError
        if expected is not None and (
            not isinstance(expected, list)
            or not all(type(seed) is int for seed in expected)
            or len(expected) != len(seeds)
            or set(expected) != set(seeds)
        ):
            raise ValueError
        if summary.get("seed_count", len(seeds)) != len(seeds):
            raise ValueError
        if receipts and inline:
            saved = {member.get("seed"): member for member in inline if type(member.get("seed")) is int}
            if len(inline) != len(members) or set(saved) != set(seeds):
                raise ValueError
            if any(not _agrees(saved[member["seed"]], member) for member in members):
                raise ValueError
        if "run_dir" in summary and not any(member.get("run_dir") == summary["run_dir"] for member in members):
            raise ValueError
        result = {}
        conditions = None
        for member in members:
            merged = {**summary, **member}
            steps = merged.get("steps")
            target = merged.get("target_steps", steps)
            done = merged.get("completed_steps", target)
            fingerprint = text(merged.get("condition_fingerprint"))
            if not fingerprint or steps is None:
                raise LookupError
            if (
                not _agrees(member, {**identity, **place})
                or not _agrees(summary, {"condition_fingerprint": fingerprint, "steps": steps, "completed_steps": done})
                or merged.get("ok", True) is not True
                or not all(type(count) is int and count >= 0 for count in [steps, target, done])
                or (steps and target != steps)
                or (target and done != target)
                or not _metrics(member)
            ):
                raise ValueError
            commit = text(merged.get("commit"))
            candidate = text(merged.get("candidate_id"))
            if baseline:
                if candidate and candidate not in {"baseline", f"baseline:{commit}"}:
                    raise ValueError
                versions = {
                    parent.removeprefix("baseline:") for parent in node["parents"] if parent.startswith("baseline:")
                }
                if versions and len(node["parents"]) == 1 and node["base_commit"]:
                    versions.add(node["base_commit"])
                if versions and commit and versions != {commit}:
                    raise ValueError
            elif (candidate and candidate != node["id"]) or (commit and node["commit"] and commit != node["commit"]):
                raise ValueError
            scope = tuple(merged.get(key) for key in ("project_id", "binding_id", "task_id", "source", "run_id"))
            if conditions is not None and conditions != (scope, steps, fingerprint):
                raise ValueError
            conditions = scope, steps, fingerprint
            result[member["seed"]] = {
                "scope": (conditions, done),
                "commit": commit,
                "metrics": _metrics(member),
            }
        self.validate_medians(result, _metrics(summary))
        return result

    @staticmethod
    def validate_medians(samples: dict, metrics: dict) -> None:
        for name, declared in metrics.items():
            if not all(name in item["metrics"] for item in samples.values()):
                raise ValueError
            measured = median(item["metrics"][name] for item in samples.values())
            if not math.isclose(measured, declared, abs_tol=1e-12):
                raise ValueError

    def comparison(self, node, stage, dataset, control, trial) -> dict:
        row = {
            "stage": stage,
            "dataset": dataset,
            "metrics": _metrics(trial),
            "baseline_metrics": _metrics(control),
            "pairs": [],
        }
        try:
            left = self.samples(control, node, stage, dataset, True)
            right = self.samples(trial, node, stage, dataset, False)
            if left.keys() != right.keys() or len({sample["commit"] for sample in left.values()}) != 1:
                raise ValueError
            if len({sample["commit"] for sample in right.values()}) != 1:
                raise ValueError
            self.validate_medians(left, _metrics({"metrics": trial.get("baseline_metrics")}))
            pairs = []
            for seed in sorted(left):
                if left[seed]["scope"] != right[seed]["scope"]:
                    raise ValueError
                baseline = left[seed]["metrics"]
                candidate = right[seed]["metrics"]
                delta = {key: candidate[key] - baseline[key] for key in sorted(candidate.keys() & baseline.keys())}
                if not delta or not all(math.isfinite(v) for v in delta.values()):
                    raise ValueError
                pairs.append({"seed": seed, "baseline": baseline, "candidate": candidate, "delta": delta})
            return {**row, "status": "matched", "pairs": pairs}
        except LookupError:
            return {**row, "status": "missing"}
        except ValueError:
            return {**row, "status": "conflict"}

    def for_candidate(self, node: dict, evidence: dict) -> list[dict]:
        result = []
        for stage, controls in self.controls.items():
            for dataset, trial in obj(evidence.get(stage)).items():
                if isinstance(trial, dict) and ("metrics" in trial or "seed_results" in trial):
                    result.append(self.comparison(node, stage, dataset, obj(controls.get(dataset)), trial))
        confirm = obj(evidence.get("confirm"))
        for dataset, saved in obj(confirm.get("median")).items():
            control = obj(obj(confirm.get("baseline")).get(dataset))
            members = [item for item in rows(confirm.get("results")) if item.get("dataset") == dataset]
            seeds = confirm.get("seeds")
            trial = {**obj(saved), "seeds": seeds, "seed_results": members}
            result.append(self.comparison(node, "confirm", dataset, {**control, "seeds": seeds}, trial))
        return result
