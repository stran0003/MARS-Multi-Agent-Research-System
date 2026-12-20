"""Integration checks for the read-only replay endpoint and the original animated lineage."""

import json
from pathlib import Path

from fastapi.testclient import TestClient
from mars_app import evolution, main, replay
from mars_app.replay.traceability import build_traceability


def _save(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _run(root: Path) -> Path:
    run = root / "run-1"
    _save(run / "contract.yaml", {})
    return run


def _measured(loss: int) -> dict:
    return {
        "steps": 120,
        "seeds": [0],
        "metrics": {"loss": loss},
        "seed_results": [{"seed": 0, "metrics": {"loss": loss}}],
    }


def test_http_read_only_offline_run_and_scoped_measurements(tmp_path, monkeypatch):
    run = _run(tmp_path)
    _save(run / "step2/baseline_verify.json", {"clean": _measured(9)})
    record = {
        "iteration": 1,
        "commit": "abcd1234",
        "branch": "cand/run-1-P00-i1",
        "task": {"summary": "secret: raw credentials"},
        "evidence": {"verify": {"clean": _measured(7)}},
    }
    _save(run / "step2/P00/i1/record.json", record)
    events = []
    for family, iteration, loss in [("baseline", None, 9), ("P00", 1, 7)]:
        aid = f"activity-{family}"
        events.append(
            {"tag": "step2.verify", "family": family, "iteration": iteration, "status": "completed", "activity_id": aid}
        )
        _save(
            run / f"activity/{aid}.json",
            {
                "inputs": {"kind": "evaluate", "dataset": "clean", "seed": 0, "steps": 120},
                "output": {"stdout": "private log\n" + json.dumps({"metrics": {"loss": loss}})},
            },
        )
    (run / "events.jsonl").write_text("\n".join(map(json.dumps, events)), encoding="utf-8")
    project = {"runs_dir": tmp_path, "connected": False}
    monkeypatch.setattr(main.project_store, "get", lambda *_args, **_kwargs: project)
    monkeypatch.setattr(main, "_api", None)
    client = TestClient(main.app, base_url="http://localhost")
    before = {p: p.read_bytes() for p in run.rglob("*") if p.is_file()}
    response = client.get("/api/runs/run-1/traceability")
    assert response.status_code == 200
    assert "private log" not in response.text and "credentials" not in response.text
    body = response.json()
    assert body["run_id"] == run.name and not body["warnings"]
    candidate = body["candidates"][0]
    assert candidate["commit"] == record["commit"] and candidate["origin"] is None
    measured = next(row for row in body["scores"] if row["candidate"] == candidate["id"])
    assert measured["pairing"] == "matched" and measured["trace"] == "linked"
    assert measured["pairs"] == [{"seed": 0, "baseline": {"loss": 9}, "candidate": {"loss": 7}, "delta": {"loss": -2}}]
    assert client.get("/api/runs/missing/traceability").status_code == 404
    assert client.post("/api/runs/run-1/traceability").status_code == 409
    project["connected"] = True
    assert client.post("/api/runs/run-1/traceability").status_code == 405
    assert before == {p: p.read_bytes() for p in run.rglob("*") if p.is_file()}


def test_partial_files_links_and_duplicate_branches_do_not_create_matches(tmp_path):
    run = _run(tmp_path)
    outside = tmp_path / "other.json"
    _save(outside, [{"id": "outside"}])
    drafts = run / "step1/r0/proposals.json"
    drafts.parent.mkdir(parents=True)
    drafts.hardlink_to(outside)
    (drafts.parent / "judged_proposals.json").write_text("[", encoding="utf-8")
    for family in ["P00", "P01"]:
        _save(run / f"step2/{family}/i1/record.json", {"branch": "cand/duplicate", "commit": "aa123456"})
    _save(
        run / "step2/P02/i1/record.json",
        {"iteration": True, "branch": "cand/wrong", "commit": "bb123456", "evidence": {"verify": {"x": _measured(3)}}},
    )
    payload = build_traceability(run)
    assert len(payload["warnings"]) >= 3
    assert not payload["proposals"] and not payload["scores"]
    assert len(payload["candidates"]) == 1
    assert payload["candidates"][0]["identity_conflict"] and payload["candidates"][0]["origin"] is None


def test_original_api_replays_only_the_selected_lineage_and_powers_evolution(tmp_path):
    assert set(replay.__all__) == {
        "DEFAULT_MODULE",
        "build_replay",
        "build_traceability",
        "code_files",
        "code_symbols",
        "config_changes",
    }
    assert Path(replay.__file__).name == "__init__.py"
    assert not Path(replay.__file__).parent.with_suffix(".py").exists()
    run = _run(tmp_path)
    _save(run / "step2/P00/i3/record.json", {"task": {"modules": ["encoder"], "summary": "Third change"}})

    class Api:
        def route_summaries(self, run_id, *, project_root):
            assert (run_id, project_root) == (run.name, tmp_path)
            return [
                {
                    "route": "P00",
                    "iterations": [{"iteration": 1}, {"iteration": 2}, {"iteration": 3, "parent_iteration": 1}],
                }
            ]

        def iteration_diff(self, run_id, route, iteration, *, project_root):
            assert (run_id, route, project_root) == (run.name, "P00", tmp_path)
            if iteration == 1:
                raise RuntimeError("No diff cache")
            return {"files": [{"path": "model.py", "patch": "@@ -1 +1 @@ class Encoder:\n-old\n+new"}]}

    options = {"route": "P00", "iteration": 3, "project_root": tmp_path}
    original = replay.build_replay(Api(), run, run.name, **options)
    story = evolution.build_evolution(Api(), run, run.name, **options)
    assert [item["iteration"] for item in original["steps"]] == [1, 3]
    assert original["steps"][0]["files"] == []
    assert original["steps"][1]["modules"] == {"encoder": ["class Encoder"]}
    assert story["routes"] == original["routes"] and story["rounds"][-1]["summary"] == "Third change"
    for step, animated in zip(original["steps"], story["rounds"], strict=True):
        assert all(animated[key] == value for key, value in step.items())
    assert replay.build_replay(Api(), run, run.name, iteration=42, project_root=tmp_path) is None
