"""Join research artifacts within a single run, without a live kernel or a project database."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .fields import key, number, obj, text
from .origins import Origins
from .proposals import proposals
from .reader import Reader
from .scores import ScoreBook, observation


def _samples(reader: Reader) -> dict:
    """Read only completed evaluation activities. Event order is never a join key."""
    samples = defaultdict(list)
    for index, event in reader.events():
        tag = key(event.get("tag")) or key(event.get("node_id"))
        if event.get("status") != "completed" or tag not in ("step2.screen", "step2.verify", "step2.confirm"):
            continue
        aid = key(event.get("activity_id"))
        if not re.fullmatch(r"activity-[\w-]{1,80}", aid):
            continue
        activity = obj(reader.load(f"activity/{aid}.json"))
        inputs = obj(activity.get("inputs"))
        dataset = key(inputs.get("dataset"))
        if inputs.get("kind") != "evaluate" or not dataset:
            continue
        family = key(event.get("family")) or key(event.get("route"))
        iteration = event.get("iteration")
        if not family or (iteration is not None and type(iteration) is not int):
            continue
        sample = {
            "dataset": dataset,
            "seed": number(inputs.get("seed")),
            "steps": number(inputs.get("steps")),
        }
        scope = family, iteration, tag.removeprefix("step2."), dataset
        samples[scope].append(observation(index, event, activity, sample))
    return samples


def _records(reader: Reader):
    for route in reader.dirs("step2", r"[\w.-]{1,64}"):
        family = key(route.name)
        if not family or family in ("rounds", "baseline"):
            continue
        for folder in reader.dirs(route, r"i\d{1,6}"):
            record = obj(reader.load(folder / "record.json"))
            if not record:
                continue
            iteration = int(folder.name[1:])
            branch = record.get("branch")
            cid = key(branch.removeprefix("cand/")) if isinstance(branch, str) else ""
            declared = record.get("iteration", iteration)
            conflict = (
                type(declared) is not int
                or declared != iteration
                or record.get("family", family) != family
                or ("branch" in record and (not cid or branch != f"cand/{cid}"))
                or cid == "baseline"
            )
            pretrain = obj(record.get("pretrain"))
            entry = {
                "id": cid or f"{family}-i{iteration}",
                "family": family,
                "iteration": iteration,
                "commit": key(record.get("commit")),
                "summary": text(obj(record.get("task")).get("summary")),
                "repairs": number(pretrain.get("repairs")) or 0,
                "precheck": pretrain.get("passed") is True and record.get("finalized") is True,
                "identity_conflict": conflict,
            }
            yield entry, record, folder


def build_traceability(run_dir: Path) -> dict[str, Any]:
    """Keep the submitted record distinct from rejected attempts and from other routes' baselines."""
    reader = Reader(run_dir)
    origins = Origins()
    plans, papers, materials = proposals(reader, origins)
    records = list(_records(reader))
    ids = Counter(entry["id"] for entry, _, _ in records)
    rounds = Counter((entry["family"], entry["iteration"]) for entry, _, _ in records)
    candidates = []
    for entry, record, folder in records:
        if ids[entry["id"]] > 1 or rounds[entry["family"], entry["iteration"]] > 1:
            origins.duplicates.add(entry["id"])
            reader.warnings.add("候选编号或轮次重复，已跳过关联")
            continue
        if entry["identity_conflict"]:
            reader.warnings.add("候选记录与路线目录不一致")
        candidates.append(entry)
        origins.record(entry, record, folder)
    origins.connect(reader, plans, candidates)

    book = ScoreBook(reader, _samples(reader) if candidates else {})
    for stage in ("screen", "verify"):
        book.baseline(stage, reader.load(f"step2/baseline_{stage}.json"))
    for entry, record, folder in records:
        if entry["id"] in origins.duplicates or entry["identity_conflict"] or entry.get("reused"):
            continue
        evidence = obj(record.get("evidence")) or obj(reader.load(folder / "measurement.json"))
        verify = evidence["verify"] if "verify" in evidence else reader.load(folder / "acceptance.json")
        parents = record.get("parents", [])
        if not isinstance(parents, list) or not all(key(parent) for parent in parents):
            reader.warnings.add("候选父版本无法核实")
            continue
        book.candidate(entry, evidence, verify, parents, record.get("base_commit"))
    return {
        "run_id": reader.root.name,
        "proposals": plans,
        "papers": papers,
        "materials": materials,
        "candidates": candidates,
        "scores": book.rows,
        "warnings": sorted(reader.warnings),
    }
