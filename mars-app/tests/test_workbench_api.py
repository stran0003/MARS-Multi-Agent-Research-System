"""Run controls and diagnostics in the public V2 API."""

import pytest
from mars import api, jobs, osutil, recycle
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


@pytest.mark.parametrize("state", ["stopped", "completed", "failed", "awaiting_approval"])
def test_delete_one_study_keeps_project_and_other_runs(project, state):
    client, prefix, run = project
    root = run.parents[1]
    pid = prefix.rsplit("/", 1)[1]
    store = main.project_store
    write(run / "state.json", {"state": state})
    write(run / "step1/r1/sources.json", [])
    write(root / "source/main.py", "pass")
    write(root / "data/sample.csv", "sample")
    write(root / "runs/second/contract.yaml", {"title": "Keep"})
    own = jobs.submit("research", {"run_id": "forest"}, project_root=root, launch=False)
    other = jobs.submit("verify", {"research_run": "forest"}, project_root=root, launch=False)
    store.rename(pid, str(root), "My study", "forest")
    store.artifact_cache[pid] = (0, [{"run_id": "forest"}])
    url = prefix + "/runs/forest"
    assert body(client.get(url))["data"]["state"] == state
    response = body(client.delete(url, headers={"x-mars-project": "invalid"}))
    assert response["data"] == {"project_id": pid, "run_id": "forest", "deleted": True}
    assert [row["ref"]["run_id"] for row in body(client.get(prefix + "/runs"))["data"]] == ["second"]
    body(client.get(url), 404)
    body(client.delete(url), 404)
    assert not run.exists() and not jobs.directory(own, root).exists()
    assert jobs.directory(other, root).is_dir()
    assert store.get(pid)["name"] == "Canopy" and store.get(pid)["run_names"] == {}
    assert pid not in store.artifact_cache
    assert (root / "source/main.py").read_text() == "pass"
    assert (root / "data/sample.csv").read_text() == "sample"


@pytest.mark.parametrize("active", ["lock", "worker", "state", "saved", "related"])
def test_delete_running_study_is_a_conflict(project, monkeypatch, active):
    client, prefix, run = project
    if active == "worker":
        monkeypatch.setattr(api, "status", lambda *a, **kw: {"running": True, "task_state": "awaiting_approval"})
    elif active == "state":
        monkeypatch.setattr(api, "status", lambda *a, **kw: {"task_state": "running"})
    elif active == "saved":
        write(run / "state.json", {"state": "running"})
    elif active == "related":
        jobs.submit("verify", {"research_run": "forest"}, project_root=run.parents[1], launch=False)
        monkeypatch.setattr(jobs, "status", lambda *a, **kw: {"running": True})
    with (run / "run.lock").open("w+") as lease:
        if active == "lock":
            osutil.lock(lease)
        before = snapshot(run)
        result = body(client.delete(prefix + "/runs/forest"), 409)
        assert result["data"]["detail"] == "该研究正在运行中，请先暂停或中断后再删除"
        assert snapshot(run) == before


@pytest.mark.parametrize(("demo", "connected", "status"), [(True, True, 403), (False, False, 409)])
def test_delete_read_only_study_is_refused(project, demo, connected, status):
    client, prefix, run = project
    write(run.parents[1] / ".mars/project.yaml", {"name": "Replay", "demo": demo})
    main.project_store.supports_projects = lambda: connected
    before = snapshot(run)
    body(client.delete(prefix + "/runs/forest"), status)
    assert snapshot(run) == before


@pytest.mark.parametrize("kind", ["repo", "patch", "datasets", "nested"])
def test_delete_refuses_to_remove_project_inputs(project, kind):
    client, prefix, run = project
    root = run.parents[1]
    write(run / "inputs/source", "keep")
    path = "runs/forest/inputs"
    if kind == "nested":
        write(root / path / ".mars/project.yaml", {"name": "Nested"})
        main.project_store.register(root / path)
    else:
        config = {
            "repo": {"repo": {"path": path}},
            "patch": {"repo": {"setup_patch": path + "/source"}},
            "datasets": {"datasets": [{"data": path}]},
        }
        write(root / ".mars/project.yaml", config[kind])
    before = snapshot(root)
    body(client.delete(prefix + "/runs/forest"), 409)
    assert snapshot(root) == before


def test_delete_guards_builtin_project_shared_directories_and_empty_id(project):
    client, prefix, run = project
    root = run.parents[1]
    write(root / "runs/jobs/contract.yaml", {"title": "Not a study"})
    before = snapshot(root)
    body(client.delete("/v1/projects/none/runs/forest"), 403)
    body(client.delete(prefix + "/runs/jobs"), 409)
    with pytest.raises(ValueError, match="单条研究"):
        api.delete_research("", project_root=root)
    assert snapshot(root) == before


def test_failed_delete_restores_staged_study_and_display_name(project, monkeypatch):
    client, prefix, run = project
    pid = prefix.rsplit("/", 1)[1]
    root = run.parents[1]
    main.project_store.rename(pid, str(root), "Original", "forest")
    job = jobs.submit("research", {"run_id": "forest"}, project_root=root, launch=False)
    original = recycle.shutil.rmtree

    def locked(path, **kwargs):
        if (path / "runs/forest").is_dir():
            raise OSError("locked")
        return original(path, **kwargs)

    monkeypatch.setattr(recycle.shutil, "rmtree", locked)
    body(client.delete(prefix + "/runs/forest"), 503)
    assert (run / "contract.yaml").is_file() and jobs.directory(job, root).is_dir()
    assert main.project_store.get(pid)["run_names"] == {"forest": "Original"}
    assert not list((root / ".mars").glob("forest-*"))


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
    assert record["stop_reason"] == "budget:rounds"
    assert record["pause_reason"] is record["error_detail"] is None


def test_completed_summary_exposes_outcome_only_for_finished_studies(project, monkeypatch):
    client, prefix, run = project
    status = {"task_state": "completed"}
    monkeypatch.setattr(api, "status", lambda *args, **kwargs: status)
    write(run / "result.json", {"stop_reason": "budget:families", "result_level": "not_reached"})
    url = prefix + "/runs/forest"
    record = body(client.get(url))["data"]
    assert (record["stop_reason"], record["result_level"]) == ("budget:families", "not_reached")
    status.update(stop_reason="expected_confirmed", result_level="expected")
    record = body(client.get(url))["data"]
    assert (record["stop_reason"], record["result_level"]) == ("expected_confirmed", "expected")
    status.update(task_state="awaiting_approval", running=True, pending_node={"id": "n"})
    record = body(client.get(url))["data"]
    assert record["running"] and record["state"] == "awaiting_approval"
    assert record["stop_reason"] is record["result_level"] is None
