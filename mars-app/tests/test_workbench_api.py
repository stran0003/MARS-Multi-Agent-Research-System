"""Pause and resume diagnostics in the public V2 API."""

import pytest
from mars import api
from mars_app import main
from test_workbench_v1 import body, mount, snapshot, write


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / "lab"
    run = root / "runs/forest"
    write(root / ".mars/project.yaml", {"schema_version": 2, "name": "Canopy"})
    write(run / "contract.yaml", {"title": "Canopy classification", "metric": "accuracy"})
    client, prefix = mount(root, tmp_path, monkeypatch)
    return client, prefix, run


def test_resume_invalidated_run_returns_conflict_with_reason(project):
    client, prefix, run = project
    reason = "受保护文件已改变，本次运行读数作废"
    write(run / "invalidation.json", {"reason": reason})
    response = client.post(prefix + "/runs/forest/resume")
    assert body(response, 409)["data"] == {"detail": reason + "；请使用新的 run-id"}


def test_model_error_is_consistent_and_read_only(project):
    client, prefix, run = project
    detail = "模型配置错误（角色 coder，模型 internal）：HTTP 400 reasoning_content is required"
    write(
        run / "model_configuration_error.json",
        {"state": "interrupted", "reason": detail, "error_type": "ModelConfigurationError", "api_key": "private"},
    )
    write(run / "state.json", {"stop_reason": "old", "last_error": "old error"})
    before = snapshot(run)
    url = prefix + "/runs/forest"
    summary = body(client.get(url))["data"]
    assert summary in body(client.get(prefix + "/runs"))["data"]
    for record in (summary, body(client.get(url + "/system"))["data"]["nodes"][0]):
        assert record["state"] == "interrupted"
        assert record["pause_reason"] == "model_configuration_error"
        assert record["error_detail"] == detail
        assert "private" not in str(record)
    assert snapshot(run) == before


@pytest.mark.parametrize(
    "file, contents, state, reason, detail",
    [
        (
            "model_configuration_error.json",
            {"message": "invalid model"},
            "interrupted",
            "model_configuration_error",
            "invalid model",
        ),
        (
            "model_configuration_error.json",
            {"error": {"message": "HTTP 401 Bearer private"}},
            "interrupted",
            "model_configuration_error",
            "HTTP 401 Bearer [redacted]",
        ),
        (
            "state.json",
            {"state": "paused", "stop_reason": "timeout", "last_error": "HTTP 504"},
            "paused",
            "timeout",
            "HTTP 504",
        ),
        ("state.json", {"stop_reason": "用户暂停"}, "interrupted", "用户暂停", None),
        ("state.json", {"last_error": {"message": "服务不可用"}}, "interrupted", None, "服务不可用"),
    ],
)
def test_offline_legacy_pause(project, monkeypatch, file, contents, state, reason, detail):
    client, prefix, run = project
    monkeypatch.setattr(main, "_api_for", lambda root: None)
    write(run / file, contents)
    record = body(client.get(prefix + "/runs/forest"))["data"]
    assert (record["state"], record["pause_reason"], record["error_detail"]) == (state, reason, detail)


@pytest.mark.parametrize("state", ["paused", "stopped", "interrupted"])
def test_active_pause_uses_saved_detail_or_kernel_error(project, monkeypatch, state):
    client, prefix, run = project
    status = {"task_state": state, "task_error": "invalid api_key=private"}
    monkeypatch.setattr(api, "status", lambda *args, **kwargs: status)
    write(run / "state.json", {"stop_reason": "connection_error"})
    record = body(client.get(prefix + "/runs/forest"))["data"]
    assert record["state"] == state
    assert record["pause_reason"] == "connection_error"
    assert record["error_detail"] == "invalid api_key=[redacted]"


@pytest.mark.parametrize("state", ["running", "completed", "awaiting_approval"])
def test_old_errors_do_not_override_current_state(project, monkeypatch, state):
    client, prefix, run = project
    monkeypatch.setattr(api, "status", lambda *args, **kwargs: {"task_state": state})
    write(run / "state.json", {"state": "paused", "last_error": "old error"})
    write(run / "model_configuration_error.json", {"reason": "old config error"})
    record = body(client.get(prefix + "/runs/forest"))["data"]
    assert record["state"] == state
    assert record["pause_reason"] is record["error_detail"] is None


def test_completed_offline_run_ignores_old_error_files(project, monkeypatch):
    client, prefix, run = project
    monkeypatch.setattr(main, "_api_for", lambda root: None)
    write(run / "result.json", {"stop_reason": "budget:rounds"})
    write(run / "state.json", {"stop_reason": "invalid credentials"})
    write(run / "model_configuration_error.json", {"reason": "old config error"})
    record = body(client.get(prefix + "/runs/forest"))["data"]
    assert record["state"] == "finished"
    assert record["pause_reason"] is record["error_detail"] is None
