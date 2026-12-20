"""Offline paired experiments. All generated inputs and CLI artifacts live in tmp_path."""

import json
from pathlib import Path

import numpy as np
import pytest
from openpyxl import Workbook
from sklearn import datasets

from bench.atlas_studies import (
    audit,
    benchmark,
    benchmark_replacement,
    cli,
    common,
    run_csv,
    run_lineage,
    run_synthetic,
    run_transfer,
    summarize,
)
from bench.atlas_studies.search import Fit, Proposal, SearchPolicy, Split, rank_papers, run_search


@pytest.mark.parametrize("task", ["curve", "forecast", "pimc"])
def test_holdout_shift_changes_only_the_evaluation(task):
    normal = run_synthetic(task, [11, 12], 3)
    shifted = run_synthetic(task, [11, 12], 3, challenge="shift")
    assert normal == run_synthetic(task, [11, 12], 3)
    assert normal["trials"] == shifted["trials"]
    assert normal["protocol"]["fits"] == {"baseline": 2, "guided": 6, "random": 6}
    assert normal["protocol"]["holdout_evaluations"] == 6
    assert normal["metric"] == ("NMSE" if task == "pimc" else "RMSE")
    for a, b in zip(normal["scores"], shifted["scores"], strict=True):
        assert a["train_hash"] == b["train_hash"] and a["validation_hash"] == b["validation_hash"]
        assert a["holdout_hash"] != b["holdout_hash"]
        for arm in ("guided", "random"):
            steps = [t for t in normal["trials"] if t["strategy"] == arm and t["seed"] == a["seed"]]
            assert len({t["feature"] for t in steps}) == 3
            assert [t["feature"] for t in steps if t["accepted"]] == a[f"{arm}_features"]
            assert all(t["best"] <= t["baseline"] for t in steps)
    assert sum(normal["summary"][k] for k in ("wins", "ties", "losses")) == 2
    json.dumps(shifted, allow_nan=False)


@pytest.mark.parametrize("seeds,budget", [([], 1), ([1, 1], 2), ([False], 2), ([-1], 1), ([1], 0), ([1], 9)])
def test_invalid_synthetic_plans(seeds, budget):
    with pytest.raises(ValueError):
        run_synthetic("curve", seeds, budget)


def test_public_protocol_accepts_custom_tasks_and_training_only_selectors():
    x = np.arange(-2.0, 3.0)
    samples = common.Samples(np.ones((len(x), 1)), {"zero": x * 0, "square": x**2}, x**2)
    task = common.Task(lambda *_: (samples, samples, lambda: samples), "RMSE", "", common.rmse)
    model = common.fit(samples, ())
    assert common.rmse(model.residual(samples), samples.target) == pytest.approx(np.std(x**2))
    importance = common.diagnostics(samples, model, ["zero", "square"])
    assert importance[0] == 0 < importance[1]

    def choose(step, incumbent, options, priorities):
        assert step == 1 and incumbent is model
        assert np.allclose(importance, priorities)
        return options.index("square"), {"source": "custom"}

    winner, trials = common.search(
        task, samples, samples, model, 1, 1, "custom", np.random.default_rng(1), select=choose
    )
    assert winner.features == ("square",) and trials[0]["source"] == "custom"
    assert common.compare("tiny", task, [1], 1)["guided"] < 1e-12
    with pytest.raises(ValueError):
        common.search(task, samples, samples, model, 1, 3, "guided", np.random.default_rng(1))


@pytest.fixture
def numeric_csv():
    return ("signal,output\n" + "".join(f"{x},{x**2 + x}\n" for x in range(120))).encode()


def test_csv_deduplicates_before_splitting_and_keeps_headers_private(numeric_csv):
    unique = run_csv(numeric_csv, "output", [7, 8], 3)
    result = run_csv(numeric_csv + b"1,2\n2,6\n", "output", [7, 8], 3)
    assert result["scores"] == unique["scores"]
    assert result["protocol"]["duplicate_rows"] == 2
    assert result["protocol"]["distinct_rows"] == 120
    assert result["protocol"]["samples"] == {"train": 72, "validation": 24, "holdout": 24}
    assert result["summary"]["sign_test_p"] is None
    assert result["guided"] < 1e-8
    assert "signal" not in json.dumps(result)


@pytest.mark.parametrize("row", [b"NaN,1", b"3,1e999", b"4", b"=1+2,5", b"2,1e-9999"])
def test_csv_rejects_invalid_observations(numeric_csv, row):
    with pytest.raises(ValueError):
        run_csv(numeric_csv + row, "output", [3], 2)


def test_csv_rejects_duplicated_target_or_too_few_distinct_rows():
    with pytest.raises(ValueError, match="同值列"):
        run_csv(b"x,y\n" + b"1,1\n" * 120, "y", [1], 1)
    with pytest.raises(ValueError, match="不重复"):
        run_csv(b"x,y\n" + b"1,2\n" * 120, "y", [1], 1)


def test_transfer_freezes_all_seeds_and_pairs_scenes_with_equal_budget():
    frozen = []
    report = run_transfer([5, 3], on_freeze=frozen.append)
    assert report["protocol"]["fits"] == {"shared_baseline": 1, "per_arm": 2, "total": 22}
    assert [r["seed"] for r in frozen[0]] == [3, 5]
    assert all("scores" not in arm for row in frozen[0] for arm in row["arms"].values())
    for scene in ("standard", "shift"):
        reference = run_synthetic("curve", [3, 5], 2, challenge=scene)
        for row, score in zip(report["rows"], reference["scores"], strict=True):
            arms = row["arms"]
            assert arms["guided"]["scores"][scene] == score["guided"]
            assert row["baseline"]["scores"][scene] == score["baseline"]
            assert [t["rule"] for t in arms["partial"]["steps"]] == ["projected"] * 2
            assert [t["rule"] for t in arms["first"]["steps"]] == ["history", "residual"]
            assert {t["feature"] for t in arms["locked"]["steps"]} == {"x²", "x³"}
            assert all(len(a["steps"]) == 2 for a in arms.values())
        stats = report["scenes"][scene]["comparisons"]["diagnosis"]
        assert stats["method"] == "partial" and stats["control"] == "guided"
        assert stats["wins"] + stats["ties"] + stats["losses"] == 2


def test_projected_diagnostic_matches_exhaustive_training_error():
    row = run_transfer([501], prior=["x⁴", "x³"])["rows"][0]
    train = common.split(common.TASKS["curve"], 501, False)[0]
    features = ()
    remaining = list(train.candidates)
    for step in row["arms"]["partial"]["steps"]:

        def loss(key, current=features):
            model = common.fit(train, (*current, key))
            return common.rmse(model.residual(train), train.target)

        assert step["feature"] == min(remaining, key=loss)
        remaining.remove(step["feature"])
        if step["accepted"]:
            features = (*features, step["feature"])
    with pytest.raises(ValueError):
        run_transfer([1], prior=["x³", "unknown"])


def test_engine_injects_all_three_strategies_and_reuses_prefix():
    fitted = []

    def fit(features):
        fitted.append(features)
        return Fit(1 / len(features), 0.5, np.ones(1), np.zeros(1))

    def propose(parent, seen):
        return [Proposal((*parent.features, key)) for key in "abcd" if frozenset((*parent.features, key)) not in seen]

    policy = SearchPolicy(propose, select_parents=lambda pool: pool[-1:], promote=lambda pool: pool[:2])
    first = run_search(fit, policy, generations=1)
    branch = run_search(fit, policy, generations=2, prefix=first)
    assert len(first.nodes) == 5 and len(fitted) == len(branch.nodes) == 8
    assert branch.rounds[1].parents == (first.nodes[2],)
    assert branch.winner.features == ("linear", "b", "a")
    direct = run_search(fit, policy, generations=2)
    assert [n.trace() for n in branch.nodes] == [n.trace() for n in direct.nodes]
    bad = SearchPolicy(lambda parent, _: [Proposal(parent.features)])
    with pytest.raises(ValueError, match="候选"):
        run_search(fit, bad)
    with pytest.raises(ValueError, match="子集"):
        run_search(fit, SearchPolicy(propose, promote=lambda pool: pool * 2))

    early = run_search(fit, SearchPolicy(propose, promote=lambda _: ()), generations=3)
    assert len(early.rounds) == 1 and len(early.nodes) == 5
    with pytest.raises(ValueError, match="前缀"):
        run_search(fit, policy, generations=1, prefix=branch)
    with pytest.raises(ValueError, match="正整数"):
        run_search(fit, SearchPolicy(propose, children_per_parent=0))


@pytest.fixture
def digits(monkeypatch):
    # Real 8x8 images, with a smaller Gram matrix for the fast suite.
    x, y = datasets.load_digits(return_X_y=True)
    x, y = x[:300], y[:300]
    monkeypatch.setattr(datasets, "load_digits", lambda **_: (x, y))
    return x, y


def test_digits_literature_and_equal_budget_search(digits):
    papers = rank_papers()
    assert sum(p["selected"] for p in papers) == 4
    assert rank_papers("deep residual learning")[0]["id"] == "resnet"
    frozen = []
    ref = run_lineage(seed=313, on_freeze=frozen.append)
    assert frozen[0]["holdout"] is None and frozen[0]["winner"] == ref["winner"]
    assert {source for node in ref["nodes"] for source in node["sources"]} == {p["id"] for p in papers if p["selected"]}
    report = benchmark([313], on_freeze=frozen.append)
    assert all("score" not in arm for arm in frozen[1]["rows"][0]["arms"].values())
    row = report["rows"][0]
    assert row["fits"] == 47
    assert row["split_sha256"] == ref["dataset"]["split_sha256"]
    guided, random = row["paths"]["evolved"], row["paths"]["random"]
    assert guided[:10] == random[:10]
    assert [n["parent"] for n in guided[10:]] != [n["parent"] for n in random[10:]]
    assert [n["features"] for n in guided] == [n["features"] for n in ref["nodes"]]
    for arm, path in row["paths"].items():
        assert len(path) == len({frozenset(n["features"]) for n in path}) == 28
        assert row["arms"][arm]["validation"] == min(n["validation"] for n in path)
    assert row["arms"]["evolved"]["score"] == pytest.approx(ref["holdout"]["winner"]["score"])
    assert row["arms"]["first"]["validation"] == min(n["validation"] for n in guided[:10])
    assert row["arms"]["fixed"]["features"] == ["linear", "rbf2"]
    assert row["arms"]["rbf"]["features"] == ["rbf2"]
    assert report["summary"]["comparisons"]["first"]["extra_fits"] == 18
    assert report["summary"]["comparisons"]["random"]["extra_fits"] == 0


def test_one_slot_replacement_and_global_freeze(digits):
    _, y = digits
    seeds = [313, 7]
    reference = benchmark_replacement(seeds)
    row = reference["rows"][0]
    standard = row["paths"]["standard"]
    variant = row["paths"]["replace"]
    assert len(standard) == len(variant) == 28
    assert row["fits"] == 56 and reference["summary"]["fixed"]["fits"] == 1
    assert row["fixed"]["features"] == ["rbf2"]
    assert reference["summary"]["comparisons"]["standard"]["extra_fits"] == 0
    changes = [(a["features"], b["features"]) for a, b in zip(standard[:10], variant[:10], strict=True) if a != b]
    assert changes == [(["linear", "rff128"], ["rbf2"])]
    lineage = run_lineage(seed=313, strategy="replace")
    assert row["arms"]["replace"]["winner"] == lineage["winner"]
    assert row["arms"]["replace"]["score"] == pytest.approx(lineage["holdout"]["winner"]["score"])

    def change_labels(plan):
        assert len(plan["rows"]) == 2
        assert all("score" not in r["fixed"] for r in plan["rows"])
        assert plan["decision_sha256"] == reference["decision_sha256"]
        plan["rows"].clear()
        test = Split.create(y, seeds[0]).test
        y[test] = (y[test] + 1) % 10

    changed = benchmark_replacement(seeds, on_freeze=change_labels)
    assert changed["decision_sha256"] == reference["decision_sha256"]
    assert changed["rows"][0]["fixed"]["accuracy"] != row["fixed"]["accuracy"]


@pytest.mark.parametrize("seeds", [[], [True], [1, 1], [65536]])
def test_invalid_search_budget(seeds):
    for call in (benchmark, benchmark_replacement):
        with pytest.raises(ValueError):
            call(seeds)


def test_longer_lineages_extend_only_promoted_nodes(digits):
    result = run_lineage(seed=42, generations=5)
    assert len(result["rounds"]) == 5
    parents = ["N00"]
    for step in result["rounds"]:
        assert step["parents"] == parents
        parents = step["advanced"]
    assert not parents and result["protocol"]["fits"] == len(result["nodes"])
    with pytest.raises(ValueError):
        run_lineage(generations=6)
    with pytest.raises(ValueError):
        run_lineage(strategy="holdout")


def _cli(out: Path, study: str, *args):
    assert cli.main([study, *map(str, args), "--out", str(out)]) == 0
    return json.loads((out / f"{study}.json").read_text(encoding="utf-8"))


def test_cli_defaults_and_explicit_directories(tmp_path, monkeypatch, numeric_csv):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["synthetic", "--task", "forecast"]) == 0
    default = tmp_path / "runs/atlas_studies/synthetic.json"
    assert json.loads(default.read_text(encoding="utf-8")) == run_synthetic("forecast", [1], 2)
    source = tmp_path / "input.csv"
    source.write_bytes(numeric_csv)
    out = tmp_path / "results"
    assert cli.main(["--out", str(out), "csv", "--input", str(source), "--target", "output"]) == 0
    assert json.loads((out / "csv.json").read_text(encoding="utf-8")) == run_csv(numeric_csv, "output", [1], 2)
    transfer = _cli(out, "transfer", "--seeds", 7, "--prior", "x²", "x⁴")
    assert transfer["source"]["features"] == ["x²", "x⁴"]
    with pytest.raises(SystemExit):
        _cli(out, "synthetic", "--budget", 0)
    assert not (out / "synthetic.json").exists()


def test_cli_digits_arms(tmp_path, digits):
    lineage = _cli(tmp_path, "lineage", "--seed", 1)
    search = _cli(tmp_path, "search", "--seeds", 1)
    replace = _cli(tmp_path, "replace", "--seeds", 1)
    assert search["rows"][0]["arms"]["evolved"]["winner"] == lineage["winner"]
    assert replace["rows"][0]["paths"]["standard"] == search["rows"][0]["paths"]["evolved"]


def test_promotion_cli_and_offline_replay(tmp_path):
    report = _cli(tmp_path, "promotion", "--seeds", 201, "--datasets", "iris", "--checkpoints", 2, 4)
    result = _cli(
        tmp_path, "replay", "--input", tmp_path / "promotion.json", "--dataset", "iris", "--step", 2, "--k", 1
    )
    assert result == summarize(report, "iris", 2, 1)
    assert result["updates"] == 26 and result["full_updates"] == 48
    assert summarize(report, "iris", 2, 12)["saved_fraction"] == 0


def test_replay_cannot_overwrite_its_input(tmp_path):
    source = tmp_path / "replay.json"
    source.write_text("{}", encoding="utf-8")
    with pytest.raises(SystemExit):
        _cli(tmp_path, "replay", "--input", source, "--dataset", "iris", "--step", 2, "--k", 1)
    assert source.read_text(encoding="utf-8") == "{}"


def test_pimc_cli_uses_only_explicit_csv_and_workbook(tmp_path):
    baseline = tmp_path / "baseline.csv"
    columns = ["case", "rx", "window", "RES mean", "updates"]
    baseline.write_text(",".join(columns) + "\nsample,rxa,focus,1,8\n", encoding="utf-8")
    workbook = tmp_path / "metrics.xlsx"
    book = Workbook()
    sheet = book.create_sheet("Summary")
    sheet.append(columns)
    sheet.append(["sample", "rxa", "focus", 1.3, 8])
    book.save(workbook)
    book.close()
    result = _cli(tmp_path, "pimc-audit", "--baseline-csv", baseline, "--workbook", workbook)
    assert result == audit(baseline, workbook)
    assert result["summary"]["status"] == "fail" and result["rows"][0]["delta"] == 0.3
    assert str(tmp_path) not in json.dumps(result)
