"""Exercise the actual application mount, including project resolution and read-only replay."""

import hashlib
import json
import logging
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mars import api
from mars_app import main
from mars_app.projects import ProjectStore
from mars_workbench.domain.identity import JobId, ProjectId, RoundId, RunId, RunRef

REPO = Path(__file__).resolve().parents[2]
VIEWS = ("system", "literature", "proposals", "evolution", "trace", "memory-snapshot")


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")


def measured(score, condition="trial"):
    return {
        "condition_fingerprint": condition,
        "steps": 8,
        "seed_results": [{"seed": seed, "metrics": {"accuracy": score + seed / 100}} for seed in (1, 2)],
    }


def create_run(root):
    write(root / ".mars/project.yaml", {"schema_version": 2, "name": "Canopy"})
    run = root / "runs/forest"
    write(run / "contract.yaml", {"title": "Canopy classification", "metric": "accuracy", "direction": "higher"})
    for number in (1, 10, 9, 0):
        folder = run / f"step1/r{number}"
        source = {"id": "S000", "title": f"Survey {number}"}
        write(folder / "sources.json", [{"id": "S000", "title": "obsolete"}])
        write(folder / "screening.json", {"selected": [source], "kept": ["S000"]})
        proposal = {"id": "P", "title": f"Draft {number}", "evidence": [{"id": "S000"}]}
        write(folder / "proposals.json", [proposal])
        write(folder / "judged_proposals.json", [{"proposal": {**proposal, "title": "Revised"}}])
        if number == 1:
            handoff = {**proposal, "title": "Final"}
            write(folder / "handoff.json", [{"proposal": handoff, "round": 1}])
            write(run / "step2/routes_final.json", [{"id": "A", "proposal": handoff}])

    write(run / "step2/A/i1/record.json", {"branch": "cand/alpha", "iteration": 1, "task": {"summary": "Leaves"}})
    write(run / "step2/B/i1/record.json", {"branch": "cand/beta", "iteration": 1, "task": {"summary": "Stems"}})
    write(run / "step2/baseline_verify.json", {"test": measured(0.5), "drift": measured(0.25, "previous")})
    write(
        run / "step2/A/i2/record.json",
        {
            "branch": "cand/merge-repair1",
            "iteration": 2,
            "task": {"summary": "Combine"},
            "base_commit": "previous",
            "commit": "accepted",
            "parents": ["alpha", "beta"],
            "pretrain": {"passed": True, "repairs": 1, "attempts": [{"candidate": "merge", "repair_from": "rejected"}]},
            "evidence": {"verify": {"test": measured(0.75), "drift": measured(0.8)}},
        },
    )
    write(run / "events.jsonl", '{"ts":"2026-12-16 09:00:00","stage":"graph","message":"start"}\n')
    write(run / "llm_calls.jsonl", '{"call_id":"m1","model":"m","prompt":[{"role":"user","content":"Q"}]}\n{"ca')
    write(run / "memory_library/snapshot.json", {"configured": True, "manifest": {"name": "archived"}})
    write(root / "runs/history.jsonl", '{"run":"forest","route":"A","iteration":1,"screen":{"test":0.8}}\n')
    return run


def snapshot(root):
    def entry(path):
        digest = None
        if path.is_file():
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
        return path.stat().st_mtime_ns, digest

    return {str(p.relative_to(root)): entry(p) for p in [root, *root.rglob("*")]}


def mount(root, tmp_path, monkeypatch, connected=True):
    store = ProjectStore(tmp_path / "registry", REPO / "mars-core")
    store.supports_projects = lambda: connected
    store.register(root)
    monkeypatch.setattr(main, "project_store", store)
    pid = store.list()[0]["id"]
    client = TestClient(main.app, base_url="http://127.0.0.1")
    return client, f"/v1/projects/{pid}"


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / "lab"
    run = create_run(root)
    client, prefix = mount(root, tmp_path, monkeypatch)
    return client, prefix, run


def body(response, expected=200):
    assert response.status_code == expected, response.text[:320]
    value = response.json()
    assert set(value) == {"schema_version", "revision", "completeness", "next_cursor", "data", "warnings"}
    assert value["schema_version"] == 1
    if expected < 300:
        assert value["revision"]
        assert value["completeness"] == ("partial" if value["warnings"] else "complete")
    return value


@pytest.mark.parametrize(
    ("error", "status", "detail"),
    [
        (OSError, 503, "项目暂时不可访问"),
        (TypeError, 500, "内部服务异常，请查看后端日志"),
        (RuntimeError, 500, "内部服务异常，请查看后端日志"),
    ],
)
def test_request_failure_logs_traceback_and_returns_safe_id(project, monkeypatch, caplog, error, status, detail):
    client, _, _ = project

    def fail_list():
        raise error("private/project/path")

    monkeypatch.setattr(main.project_store, "list", fail_list)
    with caplog.at_level(logging.ERROR, logger="mars_workbench.http"):
        response = client.get("/v1/projects?token=private")
    envelope = body(response, status)
    request_id = envelope["data"]["request_id"]
    assert isinstance(request_id, str) and request_id
    assert envelope["completeness"] == "error"
    assert envelope["data"] == {"detail": detail, "request_id": request_id}
    assert "private" not in response.text
    (record,) = [r for r in caplog.records if r.name == "mars_workbench.http"]
    assert record.getMessage() == f"workbench request {request_id} failed (GET /v1/projects)"
    assert record.exc_info and record.exc_info[0] is error and record.exc_info[2] is not None
    assert "in fail_list" in caplog.text


def test_already_running_is_a_conflict_on_resume_and_approval(project, monkeypatch):
    client, prefix, run = project
    url = prefix + "/runs/forest"

    def running(*args, **kwargs):
        raise RuntimeError("run forest is already running")

    monkeypatch.setattr(api, "resume", running)
    monkeypatch.setattr(api, "approve_research", running)
    conflict = {"detail": "run forest is already running"}
    assert body(client.post(url + "/resume"), 409)["data"] == conflict
    write(run / "pending.json", {"id": "node", "kind": "contract", "payload": {}})
    approval = {"approval_id": "node", "revision": body(client.get(url))["revision"], "approve": True}
    assert body(client.post(url + "/approvals", json=approval), 409)["data"] == conflict


def replay(client, prefix, rid):
    run = f"{prefix}/runs/{rid}"
    pid = prefix.rsplit("/", 1)[1]
    projects = body(client.get("/v1/projects"))["data"]
    assert projects[0]["project_id"] == pid and "path" not in projects[0]
    runs = body(client.get(prefix + "/runs"))["data"]
    summary = body(client.get(run))["data"]
    assert summary in runs and summary["ref"] == {"project_id": pid, "run_id": rid}
    views = {view: body(client.get(f"{run}/{view}")) for view in VIEWS}
    for result in views.values():
        assert result["data"]["ref"] == summary["ref"]
    memory = body(client.get(prefix + "/memory"))["data"]
    screen = body(client.post(prefix + "/memory/screen", json={"query": "accuracy", "budget": 50}))["data"]
    assert memory["project_id"] == screen["project_id"] == pid
    assert screen["screening"]["used"] <= 50
    return summary, views


@pytest.mark.parametrize("connected", [True, False])
def test_repeated_queries_never_write_to_an_unfamiliar_project(tmp_path, monkeypatch, connected):
    root = tmp_path / "other"
    create_run(root)
    if not connected:
        write(root / ".mars/project.yaml", {"name": "Canopy", "demo": True})
    client, prefix = mount(root, tmp_path, monkeypatch, connected)
    before = snapshot(root)
    for _ in range(2):
        summary, views = replay(client, prefix, "forest")
        assert summary["rounds"] == ["r0", "r1", "r9", "r10"]
        assert (summary["metric"], summary["direction"]) == ("accuracy", "higher")
        system = views["system"]["data"]["nodes"][0]
        assert system["state"] == summary["state"] and system["metric"] == "accuracy"
        assert views["literature"]["data"]["sources"] and views["proposals"]["data"]["proposals"]
        assert len(views["evolution"]["data"]["edges"]) == 2
        assert views["trace"]["data"]["calls"][0]["call_id"] == "m1"
        assert views["memory-snapshot"]["data"]["snapshots"][0]["manifest"]["name"] == "archived"
        if connected:
            for path in (
                "runs",
                "runs/forest",
                "runs/forest/events",
                "runs/forest/evolution",
                "memory/index",
                "memory/settings",
                "memory/objects",
                "insights",
                "jobs",
                "dashboard",
                "experiments",
                "archive/candidates",
                "archive/calls",
                "archive/insights",
                "memory/experiments",
            ):
                result = client.get("/api/" + path)
                assert result.status_code == 200, result.text[:200]
        else:
            body(client.post(prefix + "/runs/forest/interrupt"), 403)
        assert snapshot(root) == before


def test_literature_and_citations_are_round_local(project):
    client, prefix, _ = project
    url = prefix + "/runs/forest/"
    sources = body(client.get(url + "literature"))["data"]["sources"]
    proposals = body(client.get(url + "proposals"))["data"]["proposals"]
    assert [item["title"] for item in sources] == ["Survey 0", "Survey 1", "Survey 9", "Survey 10"]
    for source, proposal in zip(sources, proposals, strict=True):
        assert source["source_id"] == "S000" and source["kept"]
        assert proposal["round_id"] == source["round_id"]
        assert proposal["citations"][0]["source"] == {
            key: source[key] for key in ("project_id", "run_id", "round_id", "source_id")
        }


def test_local_materials_expose_only_safe_filenames_and_normalized_kinds(project):
    client, prefix, run = project
    write(
        run / "step1/r0/kb_cited.json",
        [
            {"id": "K1", "source": r"C:\private\src\model.py", "kind": " Baseline_Code ", "title": "module"},
            {"id": "K2", "source": "/private/src/train.py", "kind": "baseline_code", "text": "def load(): ..."},
            {"id": "K3", "source": "private/..", "kind": "/private/src"},
            {"id": "K4", "source": "private/"},
            {"id": "K5"},
        ],
    )
    before = snapshot(run)
    sources = body(client.get(prefix + "/runs/forest/literature"))["data"]["sources"]
    local = [item for item in sources if item["kind"] == "local"]
    assert [item["source_name"] for item in local] == ["model.py", "train.py", "", "", ""]
    assert [item["material_kind"] for item in local] == ["baseline_code", "baseline_code", "", "", ""]
    assert local[0]["title"] == "module" and local[1]["text"] == "def load(): ..."
    assert "private" not in json.dumps(sources)
    assert snapshot(run) == before


def test_dag_keeps_cross_route_parents_and_only_pairs_matching_seeds(project):
    client, prefix, _ = project
    graph = body(client.get(prefix + "/runs/forest/evolution"))["data"]
    assert {(edge["source"], edge["target"]) for edge in graph["edges"]} == {
        ("alpha", "merge-repair1"),
        ("beta", "merge-repair1"),
    }
    merge = next(row for row in graph["nodes"] if row["id"] == "merge-repair1")
    assert merge["parents"] == ["alpha", "beta"]
    plan = merge["origin"]
    assert [plan[key]["title"] for key in ("original", "revised", "handoff")] == ["Draft 1", "Revised", "Final"]
    assert merge["attempts"][0]["repair_from"] == "rejected"
    results = {row["dataset"]: row for row in merge["measurements"]}
    assert results["drift"]["status"] == "conflict" and not results["drift"]["pairs"]
    assert [p["seed"] for p in results["test"]["pairs"]] == [1, 2]
    assert [p["delta"]["accuracy"] for p in results["test"]["pairs"]] == pytest.approx([0.25, 0.25])


def evolution_node(project, candidate):
    client, prefix, _ = project
    graph = body(client.get(prefix + "/runs/forest/evolution"))["data"]
    return next(row for row in graph["nodes"] if row["id"] == candidate)


def test_evolution_binding_diff(project):
    _, _, run = project
    repo = run.parent.parent / "workspace/bindings/abcd1234/base"
    repo.mkdir(parents=True)

    def git(*args, data=None):
        return subprocess.check_output(["git", "-C", str(repo), *args], input=data).decode().strip()

    def snapshot(content):
        write(repo / "src/leaf.py", content)
        git("add", ".")
        identity = "Test <test@example.org> 1700000000 +0000"
        data = f"tree {git('write-tree')}\nauthor {identity}\ncommitter {identity}\n\nfixture\n"
        return git("hash-object", "-w", "-t", "commit", "--stdin", data=data.encode())

    git("init", "-q")
    base = snapshot("old\n")
    write(repo / ".env", "hidden\n")
    commit = snapshot("new\nAPI_KEY=hidden\n")
    write(repo / "src/leaf.py", "unsubmitted\n")
    folder = run / "step2/A/i1"
    write(folder / "record.json", {"branch": "cand/alpha", "base_commit": base, "commit": commit})
    expected = [{"path": "src/leaf.py", "patch": "-old\n+new\n+ […]"}]
    write(run / "execution.json", {"binding_id": "abcd1234"})
    assert evolution_node(project, "alpha")["diff"] == expected
    write(run / "execution.json", {"binding_id": "../abcd1234"})
    assert evolution_node(project, "alpha")["diff"] == []
    write(run / "contract.yaml", {"execution": {"binding_id": "abcd1234"}})
    assert evolution_node(project, "alpha")["diff"] == expected
    write(folder / "diff.json", {"commit": "wrong"})
    assert evolution_node(project, "alpha")["diff"] == []


def test_evolution_route_origins(project):
    _, _, run = project
    (run / "step2/routes_final.json").unlink()
    routes = [
        {"id": "A", "proposal": {"id": "P", "title": "Final", "runtime": 2}, "proposal_round": 1},
        {"id": "B", "proposal_ref": {"id": "G0_1", "title": "New", "reference": "generated"}},
    ]
    write(run / "step2/families.json", routes)
    assert evolution_node(project, "alpha")["origin"]["round_id"] == "r1"
    assert evolution_node(project, "beta")["origin"] == {"round_id": "r0", "proposal_id": "G0_1", "title": "New"}
    routes[0]["proposal_round"] = 9
    routes[1]["history"] = [{"iteration": 1, "branch": "cand/other"}]
    write(run / "step2/families.json", routes)
    assert evolution_node(project, "alpha")["origin"]["round_id"] == "r9"
    assert evolution_node(project, "beta")["origin"] is None


def test_spa_refresh_loads_current_index(project):
    client, _, _ = project
    for path in ("/", "/workbench"):
        response = client.get(path)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"


def test_completed_run_explains_stop_and_candidate_decision(project):
    client, prefix, run = project
    write(run.parent.parent / ".mars/project.yaml", {"metrics": {"fields": {"accuracy": {"label": "准确率"}}}})
    write(run / "result.json", {"stop_reason": "gate:stop", "result_level": "not_reached"})
    events = [
        {"gate": "conclusion", "comment": "旧结论"},
        {"gate": "conclusion", "comment": "重复失败" + "。" * 1600},
        {"gate": "other", "comment": "x" * 65000},
    ]
    write(run / "events.jsonl", "\n".join(map(json.dumps, events)) + '\n{"gate":"conclusion"')
    summary = body(client.get(prefix + "/runs/forest"))["data"]
    assert summary["stop_detail"] == "重复失败" + "。" * 1496
    decision = {"conclusion": {"text": "未达标"}, "reason": "退回", "mechanism_assessment": "弱" * 1300}
    record = {"branch": "cand/alpha", "decision": decision}
    write(run / "step2/A/i1/record.json", record)
    graph = body(client.get(prefix + "/runs/forest/evolution"))["data"]
    assert graph["metric_labels"] == {"accuracy": "准确率"}
    node = next(n for n in graph["nodes"] if n["id"] == "alpha")
    assert node["decision_summary"] == "未达标"
    assert node["decision_detail"] == "弱" * 1200
    del decision["conclusion"]
    write(run / "step2/A/i1/record.json", record)
    assert evolution_node(project, "alpha")["decision_summary"] == "退回"


def test_evolution_failed_screen(project):
    _, _, run = project
    fields = {"params": 19378, "peak_kib": 87.2, "ok": True, "mode": "fast", "delay": 0}
    evidence = {
        "checks": {"build": {**fields, "raw": [1], "detail": {}}},
        "screen_passed": False,
        "screen": {"trial": {"ok": False, "error": "Guard failed"}, "other": {"ok": True, "error": "ignore"}},
        "verify": {"test": {"ok": False, "error": "Timed out"}},
    }
    path = run / "step2/A/i1/record.json"
    record = {"branch": "cand/alpha", "result_level": "partial", "evidence": evidence}
    write(path, record)
    node = evolution_node(project, "alpha")
    assert node["status"] == "screen_failed" and node["measurements"] == []
    assert node["checks"] == {"build": fields}
    assert node["stage_errors"] == [
        {"stage": "screen", "dataset": "trial", "error": "Guard failed"},
        {"stage": "verify", "dataset": "test", "error": "Timed out"},
    ]
    evidence.pop("screen_passed")
    write(path, record)
    assert evolution_node(project, "alpha")["status"] == "partial"


def test_evolution_diff_is_bounded_redacted_and_commit_specific(project):
    client, prefix, run = project
    folder = run / "step2/A/i2"

    def preview():
        graph = body(client.get(prefix + "/runs/forest/evolution"))["data"]
        return next(row["diff"] for row in graph["nodes"] if row["id"] == "merge-repair1")

    saved = {
        "base_commit": "previous",
        "commit": "accepted",
        "files": [
            {"path": "../unsafe.py", "patch": "+unsafe"},
            {"path": ".env", "patch": "+unsafe"},
            {"path": "src/leaf.py", "patch": "--- old\n+++ new\n-x\n+y\n+API_KEY='private'\n-'/home/name'\n+C:\\lab"},
            {"path": "long.py", "patch": ("+" + "x" * 255 + "\n") * 1000},
        ],
    }
    write(folder / "diff.json", saved)
    changes = preview()
    assert [change["path"] for change in changes] == ["src/leaf.py", "long.py"]
    assert changes[0]["patch"] == "-x\n+y\n+ […]\n- […]\n+ […]"
    assert sum(len(change["patch"]) for change in changes) <= 16384
    for key in ("commit", "base_commit"):
        write(folder / "diff.json", {**saved, key: "rejected"})
        assert not preview()
    write(folder / "diff.json", saved)
    record = json.loads((folder / "record.json").read_text(encoding="utf-8"))
    write(folder / "record.json", {**record, "status": "duplicate"})
    assert not preview()


def test_partial_trace_is_a_warning_and_recovers_on_next_read(project):
    client, prefix, run = project
    url = prefix + "/runs/forest/trace"
    page = body(client.get(url))
    assert any("incomplete_tail" in warning for warning in page["warnings"])
    first = page["data"]["calls"][0]["call_id"]
    with (run / "llm_calls.jsonl").open("a", encoding="utf-8") as stream:
        stream.write('ll_id":"m2","model":"m"}\n')
    page = body(client.get(url + "?limit=1"))
    assert page["next_cursor"] == 1 and page["data"]["calls"][0]["call_id"] == first
    assert body(client.get(url + "?cursor=1"))["data"]["calls"][0]["call_id"] == "m2"


def test_approval_locks_identity_and_payload_at_submission(project, monkeypatch):
    client, prefix, run = project
    url = prefix + "/runs/forest"
    file = run / "pending.json"
    pending = {"id": "node", "kind": "proposals", "payload": {"choices": [{"id": "P"}]}}
    write(file, pending)
    version = body(client.get(url))["revision"]
    submitted = []
    monkeypatch.setattr(api, "approve_research", lambda *args, **kwargs: submitted.append((args, kwargs)))
    approval = {"approval_id": "node", "revision": version, "approve": ["P"]}
    endpoint = url + "/approvals"
    body(client.post(endpoint, json={"approve": ["P"]}), 422)
    body(client.post(endpoint, json={**approval, "approval_id": "old"}), 409)
    write(run.parent / "another/contract.yaml", {"title": "Other run"})
    write(run.parent / "another/pending.json", pending)
    body(client.post(prefix + "/runs/another/approvals", json=approval), 409)
    body(client.post(endpoint, json={"approve": ["P"], "approval_id": "node"}), 409)
    body(client.post(url + "/resume"), 409)
    write(file, {**pending, "created": 1})
    body(client.post(endpoint, json=approval), 409)
    assert not submitted
    write(file, pending)
    body(client.post(endpoint, json=approval), 202)
    args, kwargs = submitted.pop()
    assert args == ("forest", ["P"])
    assert kwargs["approval_id"] == "node" and kwargs["expected_pending"] == pending


def test_kernel_rechecks_if_pending_changes_after_validation(project, monkeypatch):
    client, prefix, run = project
    url = prefix + "/runs/forest"
    path = run / "pending.json"
    pending = {"id": "confirm", "kind": "contract", "payload": {}}
    write(path, pending)
    original = api.approve_research

    def race(*args, project_root, **kwargs):
        write(path, {**pending, "created": 2})
        return original(*args, project_root=project_root, **kwargs)

    monkeypatch.setattr(api, "approve_research", race)
    version = body(client.get(url))["revision"]
    response = client.post(url + "/approvals", json={"approval_id": "confirm", "approve": True, "revision": version})
    body(response, 409)
    assert not (run / "control.json").exists()


def test_command_scope_and_run_identity(project, monkeypatch):
    client, prefix, run = project
    actions = []

    def record(*args, project_root, **kwargs):
        actions.append((args, {"project_root": project_root, **kwargs}))

    for method in ("start_run", "interrupt_research", "resume"):
        monkeypatch.setattr(api, method, record)
    spec = "title: Study\nobjective: Explore\ntargets: {metric: accuracy}\nbudget: {rounds: 1}"
    request = {"run_id": "new-run", "contract_yaml": spec}
    body(client.post(prefix + "/runs", json=request, headers={"x-mars-project": "invalid"}), 202)
    body(client.post(prefix + "/runs/forest/interrupt"), 202)
    body(client.post(prefix + "/runs/forest/resume"), 202)
    assert all(kwargs["project_root"] == str(run.parents[1]) for _, kwargs in actions)
    assert actions[0][1]["run_id"] == "new-run" and len(actions) == 3
    assert (run.parents[1] / "tasks/new-run.yaml").is_file()
    body(client.get(prefix + "/runs/unknown"), 404)
    old_name = "job-20260101-000000-000000000000"
    body(client.get(prefix + "/runs/" + old_name), 404)
    write(run.parent / old_name / "contract.yaml", {"title": "Old research"})
    assert body(client.get(prefix + "/runs/" + old_name))["data"]["title"] == "Old research"
    write(run.parent / "jobs" / old_name / "job.json", {"id": old_name})
    assert body(client.get(prefix + "/runs/" + old_name))["data"]["title"] == "Old research"
    body(client.post(prefix + "/runs/" + old_name + "/resume"), 409)
    assert len(actions) == 3
    with pytest.raises(TypeError):
        RunRef(ProjectId("research"), JobId("worker"))
    with pytest.raises(TypeError):
        RunId(JobId("worker"))
    with pytest.raises(ValueError):
        RunId("../escape")
    with pytest.raises(ValueError):
        RoundId("r1.2")
    assert RoundId("r9") < RoundId("r10")


def test_read_only_demo_replay_or_equivalent(tmp_path, monkeypatch):
    root = REPO / "runs/demo1216b/toy"
    if not (root / "runs/curve-demo/contract.yaml").is_file():
        root = tmp_path / "demo"
        create_run(root)
        rid = "forest"
    else:
        rid = "curve-demo"
    client, prefix = mount(root, tmp_path, monkeypatch)
    before = snapshot(root / "runs")
    summary, views = replay(client, prefix, rid)
    assert summary["metric"]
    assert views["literature"]["data"]["sources"] and views["trace"]["data"]["calls"]
    graph = views["evolution"]["data"]
    assert graph["edges"]
    assert any(
        node.get("origin") and node["attempts"] and any(item["pairs"] for item in node["measurements"])
        for node in graph["nodes"]
    )
    assert snapshot(root / "runs") == before
