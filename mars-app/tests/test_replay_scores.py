"""Only verified measurements from the same evaluation conditions can yield deltas."""

import json

import pytest
from mars_app.replay.reader import Reader
from mars_app.replay.scores import ScoreBook, observation
from mars_app.replay.traceability import build_traceability


def _summary(values):
    return {
        "steps": 300,
        "seeds": [4, 5, 6],
        "metrics": {"loss": sorted(values)[1]},
        "seed_results": [{"seed": seed, "metrics": {"loss": loss}} for seed, loss in zip([4, 5, 6], values)],
    }


def _entry(name):
    return {"id": name, "family": "P00", "iteration": 1, "commit": "fixed"}


def _confirmation(ledger, name, baseline_values):
    """The native confirm baseline references budget.json, while the candidate also embeds results."""
    confirm = {"seeds": [6, 4, 5], "passed": True}
    for baseline, values in ((True, baseline_values), (False, [4, 8, 6])):
        cid = "baseline:original" if baseline else name
        route, iteration = ("baseline", None) if baseline else ("P00", 1)
        results = []
        for seed, loss in zip([4, 5, 6], values):
            eid = f"{name}-{cid}-{seed}"
            result = {
                "experiment_id": eid,
                "candidate_id": cid,
                "commit": "original" if baseline else "fixed",
                "baseline": baseline,
                "dataset": "clean",
                "stage": "confirm",
                "seed": seed,
                "steps": 300,
                "completed_steps": 300,
                "ok": True,
                "condition_fingerprint": "same-conditions",
                "metrics": {"loss": loss},
            }
            results.append(result)
            ledger[eid] = {
                "status": "completed",
                "label": {"route": route, "iteration": iteration, "stage": "confirm", "run_id": "run-a"},
                "result": dict(result, run_dir=f"C:/private/{eid}"),
            }
        summary = {
            "condition_fingerprint": "same-conditions",
            "metrics": {"loss": sorted(values)[1]},
            "evaluation_ids": [r["experiment_id"] for r in results],
        }
        confirm["baseline" if baseline else "median"] = {"clean": summary}
        if not baseline:
            confirm["results"] = results[::-1]
    return confirm


def _score(tmp_path, ledger, confirmations, samples=None):
    (tmp_path / "budget.json").write_text(json.dumps({"evaluations": ledger}), encoding="utf8")
    book = ScoreBook(Reader(tmp_path), samples or {})
    for name, confirm in confirmations.items():
        book.candidate(_entry(name), {"confirm": confirm}, {}, ["baseline:original"], "original")
    assert "private" not in json.dumps(book.rows)
    return {r["candidate"]: r for r in book.rows if r["candidate"] != "baseline"}


def test_each_confirmation_keeps_its_own_baseline_and_recomputes_medians(tmp_path):
    ledger = {}
    first = _confirmation(ledger, "first", [1, 4, 40])
    other = _confirmation(ledger, "other", [2, 5, 14])
    missing = _confirmation(ledger, "missing", [2, 5, 14])
    del missing["baseline"]
    rows = _score(tmp_path, ledger, {"first": first, "other": other, "missing": missing})
    assert rows["first"]["pairing"] == rows["other"]["pairing"] == "matched"
    assert rows["first"]["pairs"] == [
        {"seed": 6, "baseline": {"loss": 40}, "candidate": {"loss": 6}, "delta": {"loss": -34}},
        {"seed": 4, "baseline": {"loss": 1}, "candidate": {"loss": 4}, "delta": {"loss": 3}},
        {"seed": 5, "baseline": {"loss": 4}, "candidate": {"loss": 8}, "delta": {"loss": 4}},
    ]
    assert rows["first"]["medians"] == {"baseline": {"loss": 4}, "candidate": {"loss": 6}, "delta": {"loss": 2}}
    assert rows["other"]["medians"]["delta"] == {"loss": 1}
    assert rows["missing"]["pairing"] == "unknown" and "pairs" not in rows["missing"]


@pytest.mark.parametrize(
    "damage",
    [
        "incomplete",
        "wrong_seed",
        "duplicate_seed",
        "wrong_run",
        "wrong_candidate",
        "wrong_baseline",
        "failed",
        "budget",
        "unfinished",
        "fingerprint",
        "dataset",
        "median",
        "missing_metric",
        "duplicate_receipt",
        "embedded_metric",
    ],
)
def test_inconsistent_or_missing_proof_never_yields_differences(tmp_path, damage):
    ledger = {}
    confirm = _confirmation(ledger, "a", [1, 4, 40])
    receipt = ledger["a-baseline:original-4"]
    result = receipt["result"]
    if damage == "incomplete":
        del ledger["a-baseline:original-4"]
    elif damage == "duplicate_receipt":
        ledger["alias"] = receipt
    elif damage == "wrong_run":
        for item in ledger.values():
            if item["result"]["baseline"]:
                item["label"]["run_id"] = "other"
    elif damage == "wrong_baseline":
        for item in ledger.values():
            if item["result"]["baseline"]:
                item["result"].update(commit="stale", candidate_id="baseline:stale")
    elif damage == "budget":
        for item in ledger.values():
            if item["result"]["baseline"]:
                item["result"].update(steps=301, completed_steps=301)
    elif damage == "median":
        confirm["median"]["clean"]["metrics"]["loss"] = 8
    elif damage == "embedded_metric":
        confirm["results"][0]["metrics"] = {"loss": 7}
    else:
        result.update(
            {
                "wrong_seed": {"seed": 13},
                "duplicate_seed": {"seed": 5},
                "wrong_candidate": {"candidate_id": "another"},
                "failed": {"ok": False},
                "unfinished": {"completed_steps": 299},
                "fingerprint": {"condition_fingerprint": "different"},
                "dataset": {"dataset": "noisy"},
                "missing_metric": {"metrics": {}},
            }[damage]
        )
    row = _score(tmp_path, ledger, {"a": confirm})["a"]
    assert row["pairing"] != "matched"
    assert "pairs" not in row and "medians" not in row


def test_completed_evaluations_link_by_seed_and_directory_not_event_order(tmp_path):
    ledger = {}
    confirm = _confirmation(ledger, "a", [1, 4, 40])
    observations = []
    for i, result in enumerate(confirm["results"]):
        sample = {k: result[k] for k in ("dataset", "seed", "steps", "metrics")}
        data = dict(
            sample,
            route="P00",
            iteration=1,
            stage="confirm",
            output=ledger[result["experiment_id"]]["result"]["run_dir"],
        )
        activity = {"inputs": data, "output": {"stdout": json.dumps(result)}}
        observations.append(observation(i, {}, activity, sample))
    samples = {("P00", 1, "confirm", "clean"): observations}
    linked = _score(tmp_path, ledger, {"a": confirm}, samples)["a"]
    assert linked["sample_indices"] == [0, 2, 1] and linked["pairing"] == "matched"
    observations.append(observations[1])
    ambiguous = _score(tmp_path, ledger, {"a": confirm}, samples)["a"]
    assert ambiguous["trace"] == "ambiguous" and "pairs" not in ambiguous


@pytest.mark.parametrize("damage", ["", "missing", "changed", "bool", "aggregate_only", "not_same_budget"])
def test_inline_seeds_require_the_full_same_set_and_same_steps(tmp_path, damage):
    baseline = _summary([1, 4, 40])
    candidate = _summary([4, 8, 6])
    if damage == "missing":
        candidate["seed_results"].pop()
    elif damage == "changed":
        candidate["seeds"][0] = candidate["seed_results"][0]["seed"] = 7
    elif damage == "bool":
        candidate["seeds"][0] = candidate["seed_results"][0]["seed"] = True
    elif damage == "aggregate_only":
        del candidate["seed_results"]
    elif damage == "not_same_budget":
        baseline["steps"] = 150
    book = ScoreBook(Reader(tmp_path), {})
    book.baseline("verify", {"clean": baseline})
    book.candidate(_entry("a"), {}, {"clean": candidate}, [], None)
    row = book.rows[-1]
    if damage:
        assert row["pairing"] != "matched" and "medians" not in row and "pairs" not in row
    else:
        assert row["pairing"] == "matched" and row["medians"]["delta"] == {"loss": 2}


@pytest.mark.parametrize("damage", ["", "output", "base_commit", "route", "stage", "scope"])
def test_native_screen_links_by_output_without_opening_or_disclosing_it(tmp_path, damage):
    ledger, events = {}, []

    def write(name, value):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf8")

    for eid, location, score in [("base", r"D:\private\baseline", 9), ("a", "/private/candidate", 5)]:
        baseline = eid == "base"
        label = {
            "source": "research",
            "task_id": "job",
            "run_id": "archive",
            "route": "baseline" if baseline else "P00",
            "iteration": None if baseline else 1,
            "stage": "screen",
        }
        summary = {"condition_fingerprint": "fp", "metrics": {"loss": score}, "run_dir": location}
        settings = {"dataset": "clean", "steps": 300, "seed": 5, "baseline": baseline}
        result = {
            **summary,
            **settings,
            "ok": True,
            "task_id": "job",
            "stage": "screen",
            "experiment_id": eid,
            "commit": "original" if baseline else "fixed",
            "candidate_id": "baseline:original" if baseline else "a",
        }
        ledger[eid] = {"label": label, "status": "completed", "result": result}
        aid = "activity-" + eid
        events.append(
            {
                "tag": "step2.screen",
                "status": "completed",
                "activity_id": aid,
                "family": label["route"],
                "iteration": label["iteration"],
            }
        )
        inputs = {**label, **settings, "kind": "evaluate", "output": location}
        if not baseline and damage == "output":
            inputs["output"] = "/private/other"
        write(
            f"activity/{aid}.json",
            {"inputs": inputs, "output": {"stdout": json.dumps({"ok": True, "metrics": summary["metrics"]})}},
        )
        if baseline:
            write("step2/baseline_screen.json", {"clean": {**summary, "evaluation_ids": ["base"]}})
        else:
            write(
                "step2/P00/i1/record.json",
                {
                    "branch": "cand/a",
                    "commit": "fixed",
                    "parents": ["baseline:original"],
                    "base_commit": "different" if damage == "base_commit" else "original",
                    "evidence": {"screen": {"clean": {**summary, "baseline_metrics": {"loss": 9}}}},
                },
            )
    if damage in ("route", "stage", "scope"):
        field = "run_id" if damage == "scope" else damage
        ledger["a"]["label"][field] = "different"
    write("budget.json", {"evaluations": ledger})
    (tmp_path / "events.jsonl").write_text("\n".join(map(json.dumps, events)), encoding="utf8")
    trace = build_traceability(tmp_path)
    assert "private" not in json.dumps(trace)
    candidate = next(row for row in trace["scores"] if row["candidate"] == "a")
    if damage:
        assert candidate["pairing"] == "conflict" and "pairs" not in candidate
    else:
        assert candidate["pairing"] == "matched" and candidate["trace"] == "linked"
        assert candidate["pairs"][0]["delta"] == {"loss": -4}


@pytest.mark.parametrize(
    ("baseline_steps", "candidate_steps", "completed", "matched"),
    [(0, 0, 200, True), (0, 0, 199, False), (0, 200, 200, False), (-1, -1, 200, False)],
)
def test_full_budget_is_a_distinct_request_and_checks_actual_steps_per_seed(
    tmp_path, baseline_steps, candidate_steps, completed, matched
):
    baseline, candidate = _summary([1, 4, 40]), _summary([4, 8, 6])
    baseline["steps"], candidate["steps"] = baseline_steps, candidate_steps
    for arm in (baseline, candidate):
        for row in arm["seed_results"]:
            row["completed_steps"] = 200
    candidate["seed_results"][0]["completed_steps"] = completed
    book = ScoreBook(Reader(tmp_path), {})
    book.baseline("verify", {"clean": baseline})
    book.candidate(_entry("a"), {}, {"clean": candidate}, [], None)
    assert (book.rows[-1]["pairing"] == "matched") is matched
    assert ("pairs" in book.rows[-1]) is matched


@pytest.mark.parametrize("cached", [True, False])
def test_confirm_can_share_a_verify_cache_but_only_a_cache_hit_can_skip_an_activity(tmp_path, cached):
    ledger = {}
    confirm = _confirmation(ledger, "a", [1, 4, 40])
    hit = ledger["a-a-4"]
    ledger["verify"] = {
        **hit,
        "label": {**hit["label"], "stage": "verify"},
        "result": {**hit["result"], "stage": "verify", "experiment_id": "verify"},
    }
    hit["result"]["cache_hit"] = cached
    samples = []
    for seed in (5, 6):
        result = ledger[f"a-a-{seed}"]["result"]
        sample = {k: result[k] for k in ("dataset", "seed", "steps")}
        activity = {"inputs": {**sample, "output": result["run_dir"]}, "output": {"stdout": json.dumps(result)}}
        samples.append(observation(seed, {}, activity, sample))
    row = _score(tmp_path, ledger, {"a": confirm}, {("P00", 1, "confirm", "clean"): samples})["a"]
    if cached:
        assert row["trace"] == "measured" and row["pairing"] == "matched" and len(row["pairs"]) == 3
    else:
        assert row["pairing"] == "conflict" and "pairs" not in row
    ledger["verify"]["result"]["stage"] = "confirm"
    row = _score(tmp_path, ledger, {"a": confirm})["a"]
    assert row["trace"] == "ambiguous" and "pairs" not in row
