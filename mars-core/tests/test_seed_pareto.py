"""Sampleable starting points in the measured Pareto archive."""

import random

import pytest
import yaml
from mars.archive import merge_pair, select
from mars.project import resolve
from mars.step2 import Evolver
from mars.workspace import git
from test_coder_recovery import agent_sequence, success
from test_context import memory_run as memory_run  # noqa: PLC0414
from test_research_kernel import research as research  # noqa: PLC0414


def test_optional_seeds(toy):
    manifest = toy / ".mars/project.yaml"
    spec = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    original = resolve(toy)
    assert original.config()["seeds"] == []
    spec["seeds"] = []
    manifest.write_text(yaml.safe_dump(spec), encoding="utf-8")
    assert resolve(toy).binding["id"] == original.binding["id"]

    seed = {"name": "alt-1_B", "file": "source/model.py"}
    spec["seeds"] = [seed]
    manifest.write_text(yaml.safe_dump(spec), encoding="utf-8")
    assert resolve(toy).config()["seeds"] == [
        {**seed, "target": "model.py", "summary": "Seed baseline: alt-1_B"}
    ]
    spec["repo"]["editable_files"] = ["*.py"]
    manifest.write_text(yaml.safe_dump(spec), encoding="utf-8")
    with pytest.raises(ValueError, match="target"):
        resolve(toy)
    seed.update(target="model.py", summary="alternate")
    manifest.write_text(yaml.safe_dump(spec), encoding="utf-8")
    assert resolve(toy).config()["seeds"] == [seed]


@pytest.mark.parametrize("override", [
    {"file": "missing.py"}, {"file": "../models.yaml"}, {"file": r"..\models.yaml"},
    {"name": "bad/name"}, {"target": "../model.py"}, {"target": "train.py"},
])
def test_invalid_seed(toy, override):
    manifest = toy / ".mars/project.yaml"
    with manifest.open("a", encoding="utf-8") as f:
        yaml.safe_dump({"seeds": [{"name": "alt", "file": "source/model.py", **override}]}, f)
    with pytest.raises(ValueError, match="seeds"):
        resolve(toy)


def test_seed_selection_and_merge():
    base = {"id": "baseline:abc", "family": "", "details": {"feasible": True, "vector": [3, 3]}}
    seed = {
        "id": "seed", "family": "SEED_alt", "parents": [base["id"]],
        "details": {"seed": True, "feasible": True, "vector": [1, 4]},
    }
    ai = {
        "id": "ai", "family": "P00", "parents": [base["id"]],
        "details": {"feasible": True, "vector": [4, 1]},
    }
    active = [{"id": "P00"}, {"id": "P01"}]
    selected = select([seed], base, active, 2, random.Random(0))
    assert {c["id"] for c in selected} == {base["id"], "seed"}
    assert merge_pair([base, seed, ai], [0, 0]) == [ai, seed]
    seed["details"]["feasible"] = False
    assert select([seed], base, active, 1, random.Random(0)) == [base]


def test_round_evolves_seed_once(research, monkeypatch):
    run, proposal, implementations = research
    root = run.kernel.scope.root
    source = root / "alt.py"
    source.write_text("def features(x):\n    return [1.0, x, x**3]\n", encoding="utf-8")
    run.kernel.cfg["seeds"] = [{"name": "alt", "file": "alt.py", "target": "model.py", "summary": "cubic"}]
    run.contract["strategy"].update(verify_only_frontier=True, pipeline=False)
    run.contract["budget"]["routes"] = 2
    run.contract["targets"]["gates"].append({"metric": "params", "max": 1})
    ev = Evolver(run)
    routes = [ev.new_route({"id": name, "proposal": {**proposal, "id": name}}) for name in ("P00", "P01")]
    result = ev.round(routes)
    seed = next(c for c in ev.archive.candidates() if c["details"].get("seed"))
    assert seed["family"] == "SEED_alt" and seed["stage"] == "screen"
    assert seed["details"]["feasible"] and seed["details"]["violation"] > 0
    assert ev.archive.parent_pool([seed, {**seed, "details": {"seed": True, "feasible": False}}]) == [seed]
    marker = run.load("step2/seeds/alt.json")
    assert marker["ok"] and marker["candidate"] == seed["id"] == "research-seed-alt"
    record = run.load("step2/SEED_alt/i1/record.json")
    assert record["evidence"]["screen_passed"]
    assert set(record["evidence"]["screen"]) == set(ev.stage_datasets["screen"])
    assert all(row["run_dir"] for row in record["evidence"]["screen"].values())
    assert record["parents"] == ["baseline:" + record["base_commit"]]
    assert git(run.kernel.base, "show", record["branch"] + ":model.py") == source.read_text().strip()
    assert git(run.kernel.base, "rev-parse", record["branch"] + "^") == record["base_commit"]
    assert len(implementations) == 2
    child = next(r for r in result if r["parent"] == record["branch"])
    assert child["id"] in {"P00", "P01"}
    assert child["history"][0]["parents"] == [seed["id"]]
    assert git(run.kernel.base, "rev-parse", child["history"][0]["branch"] + "^") == seed["commit_hash"]
    ai = next(c for c in ev.archive.candidates() if c["parents"] == record["parents"] and c["id"] != seed["id"])
    task = ev._task({**child, "merge": [ai, seed]})
    assert "x**3" in task["implementation_spec"]
    monkeypatch.setattr(ev.ledger, "evaluate_many", lambda jobs: pytest.fail("seed was evaluated twice"))
    ev._ensure_seeds(ev.baseline("screen"), record["parents"][0])


def test_implement_from_seed_and_unchanged_seed(memory_run, monkeypatch):
    run, _ = memory_run
    source = run.kernel.scope.root / "alt.py"
    source.write_text("def features(x):\n    return [1.0, x**3]\n", encoding="utf-8")
    run.kernel.cfg["seeds"] = [
        {"name": name, "file": file, "target": "model.py", "summary": name}
        for name, file in [("same", "source/model.py"), ("alt", "alt.py")]
    ]
    run.contract["budget"]["screen"].update(steps=5, seeds=[1], datasets=["clean"])
    ev = Evolver(run)
    base = git(run.kernel.base, "rev-parse", "mars/base")
    ev._ensure_seeds(ev.baseline("screen"), "baseline:" + base)
    assert run.load("step2/seeds/same.json")["commit"] == base
    parent = run.load("step2/SEED_alt/i1/record.json")
    seen, _ = agent_sequence(monkeypatch, [success])
    child = ev.implement_once("Use quadratic features", parent=parent["branch"])
    assert child["ok"] and seen[0][2] == source.read_text()
    assert git(run.kernel.base, "rev-parse", child["branch"] + "^") == parent["commit"]
