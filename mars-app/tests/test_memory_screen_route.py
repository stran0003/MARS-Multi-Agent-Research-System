"""Exercise real project selection, read-only demo policy and the kernel's saved memory."""

import json
import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient
from mars_app import main

URL = "/api/memory/screen"


def snapshot(root):
    return {
        p.relative_to(root): (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None) for p in root.rglob("*")
    }


@pytest.fixture
def project(tmp_path, monkeypatch):
    selected = {
        "path": str(tmp_path),
        "runs_dir": str(tmp_path / "runs"),
        "connected": False,
        "builtin": False,
        "demo": True,
    }
    monkeypatch.setattr(main.project_store, "get", lambda *_args, **_kwargs: selected)
    monkeypatch.setenv("MARS_DEFAULT_PROJECT", str(tmp_path / "different"))
    return selected, TestClient(main.app, base_url="http://localhost")


def test_empty_offline_preview_creates_no_files_or_database(tmp_path, project):
    _, client = project
    before = snapshot(tmp_path)
    response = client.post(URL, json={"query": "空项目"})
    assert response.status_code == 200
    data = response.json()
    assert data["text"] == "" and not data["selected"] and not data["alternatives"]
    assert data["package"]["model_calls"] == 0
    assert client.post("/api/memory/import", json={"manifest": {}}).status_code == 403
    assert snapshot(tmp_path) == before


def test_offline_journal_uses_in_memory_projection_only(tmp_path, project):
    _, client = project
    runs = tmp_path / "runs"
    runs.mkdir()
    journal = {"run": "history", "route": "encoder", "change": "regularization", "metrics": {"MSE": 0.5}}
    (runs / "history.jsonl").write_text(json.dumps(journal), encoding="utf-8")
    before = snapshot(tmp_path)
    result = client.post(URL, json={"query": "regularization", "stage": "coding"}).json()
    assert result["selected"][0]["kind"] == "record"
    assert result["package"]["stage"] == "coding"
    assert snapshot(tmp_path) == before


def test_project_cards_and_insights_are_scoped_and_read_only(tmp_path, project):
    selected, client = project
    selected["connected"] = True
    (tmp_path / ".mars").mkdir()
    (tmp_path / ".mars/project.yaml").write_text("memory_library:\n  path: library/export\n", encoding="utf-8")
    library = tmp_path / "library"
    export = library / "export"
    export.mkdir(parents=True)
    card = {
        "id": "test-rule",
        "card": "正则化强度影响验证误差",
        "scope": "test",
        "path": "rule.md",
        "tier": "stage",
        "status": "有效",
        "confidence": "实测",
        "stages": ["proposal"],
    }
    (export / "cards.jsonl").write_text(json.dumps(card) + "\n", encoding="utf-8")
    (library / "rule.md").write_text("---\nid: test-rule\ntitle: 正则化实验\n---\n", encoding="utf-8")
    api = main.core.load(main.settings.core_root)
    api.write_memory_object(
        "insight",
        {"source": "manual", "content": "正则化和学习率联合调节"},
        actor="test",
        reason="test fixture",
        project_root=tmp_path,
    )
    before = snapshot(tmp_path)
    data = client.post(URL, json={"query": "正则化", "budget": 400}).json()
    assert {row["kind"] for row in data["selected"]} == {"card", "insight"}
    assert data["used"] == len(data["text"]) <= 400
    assert data["text"] == data["package"]["text"] and len(data["package"]["references"]) == 2
    preview = client.post(URL, json={"query": "regularization", "stage": "validation"}).json()
    assert preview["text"] == "" and len(preview["alternatives"]) == 1
    choice = preview["alternatives"][0]["id"]
    reviewed = client.post(URL, json={"query": "regularization", "include_ids": [choice]}).json()
    assert reviewed["selected"][0]["id"] == choice
    assert reviewed["selected"][0]["reason"] == "manual"
    assert snapshot(tmp_path) == before


def test_live_archive_and_legacy_insights_are_read_without_store_initialization(tmp_path, project, monkeypatch):
    _, client = project
    main.core.load(main.settings.core_root)
    from mars.store import Store

    store = Store(tmp_path)
    eid = store.record_experiment(
        {"dataset": "clean", "seed": 5, "steps": 300, "ok": True, "metrics": {"MSE": 0.041}},
        candidate_id="P00",
        task_id="validation",
    )
    store.record_insight("saved", body="P00 正则化复查", evidence=[eid])
    store.record_insight("disabled", body="P00 已禁用", disabled=1, evidence=[eid])
    monkeypatch.setattr(Store, "__init__", lambda *_: pytest.fail("preview must not initialize Store"))
    before = snapshot(tmp_path)
    result = client.post(URL, json={"query": "P00"}).json()
    assert {row["kind"] for row in result["selected"]} == {"record", "insight"}
    assert "已禁用" not in str(result)
    actual = client.post(URL, json={"query": "P00 clean seed 5 MSE", "stage": "validation"}).json()
    assert [row["kind"] for row in actual["selected"]] == ["record"]
    assert "0.041" in actual["text"]
    assert snapshot(tmp_path) == before


def test_preview_reads_committed_wal_without_rebuilding_memory(tmp_path, project):
    _, client = project
    main.core.load(main.settings.core_root)
    from mars.store import Store

    store = Store(tmp_path)
    eid = store.record_experiment({"ok": True}, candidate_id="A10")
    with closing(sqlite3.connect(store.path)) as writer:
        writer.execute("SELECT count(*) FROM insights").fetchone()
        store.record_insight("wal", body="刚刚记录的正则化实验", evidence=[eid])
        assert (tmp_path / "runs/mars.db-wal").stat().st_size > 0
        before = snapshot(tmp_path)
        preview = client.post(URL, json={"query": "正则化"}).json()
        assert "刚刚记录" in preview["text"]
        assert snapshot(tmp_path) == before


@pytest.mark.parametrize(
    "invalid",
    [
        {"query": ""},
        {"query": "  "},
        {"query": "..."},
        {"query": 3},
        {"query": "x" * 4001},
        {"stage": "other"},
        {"stage": "../proposal"},
        {"budget": True},
        {"budget": "800"},
        {"budget": 1.5},
        {"budget": 0},
        {"budget": 100001},
        {"include_ids": [""]},
        {"include_ids": ["a", "a"]},
        {"include_ids": ["a"], "exclude_ids": ["a"]},
        {"exclude_ids": [1]},
        {"include_ids": "x"},
        {"exclude_ids": [str(i) for i in range(101)]},
        {"project_root": "../other"},
    ],
)
def test_invalid_inputs_are_rejected_before_reading_memory(project, monkeypatch, invalid):
    _, client = project
    monkeypatch.setattr(main.core, "load", lambda *_: pytest.fail("invalid request reached the kernel"))
    response = client.post(URL, json={"query": "test", **invalid})
    assert response.status_code == 422
