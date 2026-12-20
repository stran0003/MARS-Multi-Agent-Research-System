"""The trace endpoint works on an offline, immutable directory of run artifacts."""

import json

import pytest
from fastapi.testclient import TestClient
from mars_app import main

URL = "/api/runs/demo/trace-audit"


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


@pytest.fixture
def archive(tmp_path, monkeypatch):
    root = tmp_path / "demo"
    save(root / "contract.yaml", {})
    project = {"runs_dir": tmp_path, "connected": False}
    monkeypatch.setattr(main.project_store, "get", lambda *_args, **_kwargs: project)
    monkeypatch.setattr(main, "_api", lambda: pytest.fail("must not connect to a running project"))
    monkeypatch.setattr(main.core, "load", lambda *_: pytest.fail("must not load mars.api"))
    return root, TestClient(main.app, base_url="http://localhost")


def snapshot(root):
    return {
        p.relative_to(root): (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None) for p in root.rglob("*")
    }


def test_offline_read_only_trace_with_round_and_proposal_filtering(archive):
    root, client = archive
    draft = {"id": "P00", "title": "Draft", "changes": [{"change": "window"}]}
    save(root / "step1/r0/proposals.json", [draft])
    messages = [{"role": "user", "content": "private prompt"}]
    ref = "context/c1.json"
    tag = "step1.propose"
    save(root / ref, {"tag": tag, "role": "strong", "messages": messages, "entries": [], "budget": 2048})
    meta = {
        "tag": tag,
        "model": "m1",
        "role": "strong",
        "input_tokens": 53,
        "output_tokens": 7,
        "output": json.dumps(draft),
    }
    save(root / "llm_calls.jsonl", dict(**meta, ok=True, call_id="c1", context_manifest=ref, prompt=messages))
    save(root / "activity/activity-plan.json", dict(**meta, inputs={"context_manifest": ref, "messages": messages}))
    events = [
        {"stage": "activity", "activity_id": "activity-plan", "status": "completed", "round": "r0", "tag": tag},
        {"stage": "activity", "activity_id": "activity-other", "status": "failed", "round": "r1", "tag": "tool.Edit"},
    ]
    (root / "events.jsonl").write_text("\n".join(map(json.dumps, events)), encoding="utf-8")
    before = snapshot(root)
    response = client.get(URL)
    assert response.status_code == 200 and "private prompt" not in response.text
    audit = response.json()
    assert audit["run"] == "demo" and audit["summary"]["tool_failures"] == 1
    assert audit["items"][0]["packing"]["messages"][0]["chars"] == len("private prompt")
    data = client.get(URL, params={"round": 0, "proposal": "P00"}).json()
    assert data["summary"]["total_tokens"] == 60 and data["summary"]["tools"] == 0
    assert data["items"] == [audit["items"][0]]
    assert client.get(URL + "?round=1").json()["items"] == [audit["items"][1]]
    assert client.get(URL + "?proposal=P99").json()["items"] == []
    assert snapshot(root) == before


@pytest.mark.parametrize(
    "query",
    [
        "round=-1",
        "round=r0",
        "round=0.2",
        "round=0&round=1",
        "proposal=",
        "proposal=../P00",
        "proposal=P00&proposal=P01",
        "proposal=" + "a" * 111,
    ],
)
def test_invalid_scope_is_rejected(archive, query):
    _, client = archive
    assert client.get(URL + "?" + query).status_code == 422


def test_missing_and_incomplete_runs(archive):
    root, client = archive
    assert client.get(URL.replace("/demo/", "/absent/")).status_code == 404
    assert client.get(URL.replace("/demo/", "/..%5Coutside/")).status_code == 404
    assert client.get(URL).json()["items"] == []
    (root / "events.jsonl").write_text('{"stage":', encoding="utf-8")
    data = client.get(URL).json()
    assert not data["items"] and data["warnings"]


def test_hard_linked_logs_and_cross_run_manifests_are_skipped(archive):
    root, client = archive
    target = root.parent / "other/context/stolen.json"
    save(target, {"tokens": 324, "budget": 829, "entries": []})
    save(
        root / "events.jsonl",
        {
            "stage": "activity",
            "activity_id": "activity-bad",
            "model": "demo",
            "status": "completed",
            "tag": "step1.predict",
            "input_tokens": 123,
            "inputs": {"context_manifest": "runs/other/context/stolen.json"},
        },
    )
    (root / "llm_calls.jsonl").hardlink_to(target)
    result = client.get(URL)
    assert result.status_code == 200 and "stolen" not in result.text
    data = result.json()
    assert data["warnings"] and data["items"][0]["context_tokens"] is None
