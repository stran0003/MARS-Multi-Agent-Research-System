"""Read training evidence only for the selected evolution node."""

import csv
import io
from pathlib import Path

from ..domain.evolution_model import architecture, inspect_model
from ..domain.models import NotFound
from .legacy_artifacts_evolution import candidate_id, evolution_records, parent_ids, route_snapshot
from .legacy_artifacts_git import python_sources
from .legacy_artifacts_io import Reader, finite_number, obj, rows, text


def _points(records):
    data = {}
    for row in records:
        try:
            epoch = finite_number(row.get("epoch", row.get("step")))
        except (TypeError, ValueError, OverflowError):
            continue
        for key, v in row.items():
            if not key or key in {"epoch", "step"}:
                continue
            try:
                value = finite_number(v)
            except (TypeError, ValueError, OverflowError):
                continue
            data.setdefault(key, []).append([epoch, value])
    return data


def read_curves(reader, location):
    if not location:
        return {}
    # Use only the selected run or the project's evaluation outputs.
    project = Reader(reader.root.parent.parent)
    path = Path(location)
    if not path.is_absolute():
        path = (project.root if path.parts[:1] == ("workspace",) else reader.root) / path
    elif not path.is_relative_to(reader.root) and not path.is_relative_to(project.root / "workspace" / "bindings"):
        # Relocate historical evaluation outputs copied from another machine/folder.
        parts = [p for p in location.replace("\\", "/").split("/") if p]
        for i in range(len(parts) - 3):
            if parts[i : i + 2] == ["workspace", "bindings"] and parts[i + 3] == "evals" and ".." not in parts[i:]:
                path = project.root.joinpath(*parts[i:])
                break
    if path.is_relative_to(reader.root):
        store = reader
    elif path.is_relative_to(project.root / "workspace" / "bindings") and path.relative_to(project.root).parts[3:4] == (
        "evals",
    ):
        store = project
    else:
        return {}
    try:
        data = _points(csv.DictReader(io.StringIO(store.read(path / "data/training.csv"))))
        if data:
            return data
    except csv.Error:
        reader.warnings.append("Invalid training CSV")
    curve = obj(store.load(path / "result.json")).get("curve")
    if not isinstance(curve, list):
        return {}
    return _points(dict(zip(("epoch", "loss"), item)) if isinstance(item, list) else obj(item) for item in curve)


def _source(reader, record, commit, config):
    sources = ((name, inspect_model(code, config)) for name, code in python_sources(reader, record, commit))
    return max(sources, key=lambda x: len(x[1]), default=("", []))


def _diagram(reader, record, reference, baseline_only):
    checks = obj(obj(record.get("evidence")).get("checks")) or obj(record.get("checks"))
    build = obj(checks.get("build"))
    graph = obj(checks.get("architecture_graph")) or obj(build.get("architecture_graph"))
    config = Reader(reader.root.parent.parent).config(".mars/pack/scenario.yaml")
    base_commit = text(record.get("base_commit"))
    base_name, base = _source(reader, record, base_commit, config) if base_commit or baseline_only else ("", [])
    if baseline_only:
        return architecture(base_name, [dict(s) for s in base], base, reference, reference)
    if graph and rows(graph.get("stages")):

        def normalize(items):
            return [
                {
                    **s,
                    "name": s.get("name", s["id"]),
                    "class_name": s.get("class_name", ""),
                    "details": obj(s.get("details")),
                    "visual_kind": s.get("visual_kind", "op"),
                }
                for s in rows(items)
                if text(s.get("id"))
            ]

        candidate = normalize(graph["stages"])
        original = normalize(graph.get("baseline_stages")) or base
        result = architecture(
            graph.get("source_file", ""),
            [dict(s) for s in candidate],
            [dict(s) for s in original],
            build,
            reference,
        )
        # Explicit profiler labels, attributes and shares take priority over inference.
        for key, items in (("stages", candidate), ("baseline_stages", original)):
            for stage, supplied in zip(result[key], items):
                stage.update({k: v for k, v in supplied.items() if k != "signature"})
        return {**result, **{k: v for k, v in graph.items() if k not in ("stages", "baseline_stages")}}
    name, layers = _source(reader, record, text(record.get("commit")), config)

    def ports(suffix):
        values = config.get(suffix)
        return [v for v in values if isinstance(v, str)] if isinstance(values, list) else []

    return architecture(
        name, layers, base, build, reference, ports("inputs") or ports("tx_keys"), ports("outputs") or ports("rx_keys")
    )


def visuals(reader: Reader, node_id: str):
    _, routes = route_snapshot(reader)
    records = {}
    for family, number, record, folder in evolution_records(reader, routes):
        cid = candidate_id(record) or f"{family}-i{number}"
        if folder and not record.get("evidence"):
            record["evidence"] = obj(reader.load(folder / "measurement.json"))
        if folder and "verify" not in obj(record.get("evidence")) and reader.permitted(folder / "acceptance.json"):
            record["evidence"] = {**obj(record.get("evidence")), "verify": obj(reader.load(folder / "acceptance.json"))}
        records.setdefault(cid, (family, number, record))
    route = node_id.removeprefix("proposal:")
    short_ids = {f"{family}-i{number}": cid for cid, (family, number, _) in records.items()}
    if node_id in records or node_id in short_ids:
        kind = "candidate"
        selected = [node_id if node_id in records else short_ids[node_id]]
    elif node_id == "baseline" or (
        node_id.startswith("baseline:") and any(node_id in parent_ids(r) for _, _, r in records.values())
    ):
        kind = "baseline"
        selected = []
    else:
        kind = "proposal"
        selected = [cid for cid, (family, _, _) in records.items() if family == route]
        if not selected:
            raise NotFound("进化节点不存在")

    baselines = {stage: obj(reader.load(f"step2/baseline_{stage}.json")) for stage in ("verify", "screen")}
    # Keep different evaluation conditions separate, including screen-only generations.
    groups = {}
    focus = ""
    preferred = None
    for cid in selected:
        family, number, record = records[cid]
        evidence = obj(record.get("evidence"))
        chosen = None
        for stage in baselines:
            for dataset, item in obj(evidence.get(stage)).items():
                columns = read_curves(reader, text(obj(item).get("run_dir")))
                if not columns:
                    continue
                key = (stage, dataset)
                chosen = chosen or key
                group = groups.setdefault(key, {})
                for metric, points in columns.items():
                    group.setdefault(metric, []).append(
                        {"id": cid, "label": f"{family} · 第 {number} 代", "points": points}
                    )
        if chosen:
            focus, preferred = cid, chosen
    focus = focus or (selected[-1] if selected else "")
    if not preferred:
        attempts = obj(records[focus][2].get("evidence")) if focus else {}
        preferred = next(
            ((stage, d) for stage in baselines for d in obj(attempts.get(stage))),
            next(((stage, d) for stage, items in baselines.items() for d in items), ("screen", "")),
        )
    series = []
    for stage, dataset in dict.fromkeys([preferred, *groups]):
        reference = obj(baselines[stage].get(dataset))
        columns = read_curves(reader, text(reference.get("run_dir")))
        group = groups.get((stage, dataset), {})
        for metric in group or columns:
            runs = group.get(metric, [])
            for run in runs:
                run["active"] = run["id"] == focus
            label = {"loss": "Training Loss", "val_res_db": "Validation Residual (dB)"}.get(metric, metric)
            series.append(
                {
                    "key": metric,
                    "label": label,
                    "unit": "dB" if metric.endswith("_db") else "",
                    "stage": stage,
                    "dataset": dataset,
                    "baseline": columns.get(metric, []),
                    "runs": runs,
                }
            )
    stage, dataset = preferred
    reference = obj(obj(baselines[stage].get(dataset)).get("metrics"))
    record = (
        records[focus][2]
        if focus
        else next(
            (r for _, _, r in records.values() if node_id in parent_ids(r)), next((r for _, _, r in records.values()), {})
        )
    )
    return {
        "node_id": node_id,
        "kind": kind,
        "focus_candidate_id": focus,
        "architecture": _diagram(reader, record, reference, kind == "baseline"),
        "curves": {"stage": stage, "dataset": dataset, "series": series},
    }
