"""HTTP research drafts and confirmation across real project folders."""
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from mars import api
from mars_app.projects import ProjectStore

CORE_ROOT = Path(__file__).parents[2] / "mars-core"


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    from mars_app import main
    registry = ProjectStore(tmp_path / "registry", CORE_ROOT)
    registry.supports_projects = lambda: True
    roots = [tmp_path / "first", tmp_path / "second"]
    for root in roots:
        (root / ".mars").mkdir(parents=True)
        (root / ".mars/project.yaml").write_text(yaml.safe_dump({"schema_version": 2, "name": root.name,
            "metrics": {"fields": {"score": {"better": "higher"}}}}))
        registry.register(root)
    monkeypatch.setattr(main, "project_store", registry)
    headers = [
        {"x-mars-project": next(p["id"] for p in registry.list() if p["path"] == str(root))} for root in roots]
    yield TestClient(main.app, base_url="http://127.0.0.1"), roots, headers


def test_sentence_to_editable_draft_then_explicit_confirm_is_the_only_start(workspace, monkeypatch):
    client, roots, headers = workspace
    def ask(project_root=None, text="", context=None):
        assert str(project_root) == str(roots[0])
        if not text.strip(): raise ValueError("指令不能为空")
        assert context["page"] == "new-research"
        return {"action": "research", "args": {"title": "Draft", "objective": text, "constraints": [],
            "targets": {"gates": [{"metric": "score", "max_worse": -2, "acceptable": -1.6}]},
            "budget": {"hours": 24}, "approval_mode": "key_nodes"}}
    monkeypatch.setattr(api, "ask", ask)
    started = []
    def start(task_path, run_id="", environment=None, **kwargs):
        started.append({"contract": yaml.safe_load(Path(task_path).read_text()), "id": run_id, "environment": environment, **kwargs})
        return run_id
    monkeypatch.setattr(api, "start_run", start)
    result = client.post("/api/ask", headers=headers[0], json={"text": "Improve score", "context": {"page": "new-research"}})
    assert result.status_code == 200
    draft = result.json()["args"]
    assert draft["targets"]["gates"][0]["acceptable"] == -1.6 and draft["budget"]["hours"] == 24
    assert not started and not (roots[0] / "tasks").exists() and not (roots[1] / "runs/director.jsonl").exists()
    draft.update(title="Edited", approval_mode="stepwise")
    draft["budget"]["hours"] = 3
    confirmed = client.post("/api/director/confirm", headers=headers[0], json={"name": "confirmed", "contract": draft, "start": True, "environment": "local"})
    assert confirmed.status_code == 200 and confirmed.json()["run_id"] == "confirmed"
    assert started[0]["contract"]["title"] == "Edited" and started[0]["contract"]["approval_mode"] == "stepwise"
    assert started[0]["contract"]["budget"]["hours"] == 3 and started[0]["environment"] == "local"
    assert (roots[0] / "tasks/confirmed.yaml").is_file() and not (roots[1] / "tasks").exists()
    assert client.post("/api/ask", headers=headers[0], json={"text": " "}).status_code == 400
