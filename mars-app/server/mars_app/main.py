"""HTTP API and frontend hosting for the MARS workbench."""

from __future__ import annotations

import asyncio
import inspect
import os
import re
from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

import yaml
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from mars_workbench.bootstrap import create_v1_router
from pydantic import BaseModel, Field, StrictInt

from mars_app import (
    artifacts,
    chart_routes,
    command_routes,
    core,
    export,
    gpu,
    job_routes,
    library,
    models_config,
    onboarding_routes,
    presentation,
    projects,
    report_routes,
    sysview,
    workspace_routes,
)
from mars_app.launcher import Launcher
from mars_app.settings import APP_ROOT, Settings

settings = Settings.from_env()
launcher = Launcher(settings)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await asyncio.to_thread(
        job_routes.scan,
        project_store,
        _api_for,
        job_routes.preferences(settings.data_dir / "job-settings.json")["auto_resume"],
    )
    yield


app = FastAPI(title="MARS App", version="1.0.0", lifespan=lifespan)
project_store = projects.ProjectStore(settings.data_dir, settings.core_root)


LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]"}
DEV_PORTS = {"5180"}  # the Vite dev server proxies /api here
READ_POSTS = {
    '/api/projects/remote-directory',
    '/api/projects/remote-check',
    '/api/figures/prepare',
    '/api/figures/axes',
    '/api/reports/prepare',
    '/v1/projects/{pid}/memory/screen',
}


def same_origin(origin: str | None, host: str | None) -> bool:
    """A state change may come from this app's own page (same host:port, or the local Vite dev server) or from a
    non-browser client (no Origin). Any other web page open on this machine is refused: the app listens on
    127.0.0.1 without auth, so without this a form on some site could stop or resume runs."""
    if not origin:
        return True
    if origin == "null":
        return False
    authority = origin.split("://", 1)[-1].rstrip("/")
    if authority == host:
        return True
    name, _, port = authority.rpartition(":")
    return name in LOCAL_HOSTS and port in DEV_PORTS


def local_host(host: str | None) -> bool:
    """Requests must address this machine by a loopback name. A DNS-rebinding page reaches 127.0.0.1 under its own
    domain name, with matching Origin and Host, so only the Host name tells it apart. MARS_APP_ALLOWED_HOSTS adds
    names for a future LAN deployment (which needs authentication first)."""
    if not host:
        return False
    name = host.rsplit(":", 1)[0] if not host.endswith("]") else host
    extra = {h.strip() for h in os.environ.get("MARS_APP_ALLOWED_HOSTS", "").split(",") if h.strip()}
    return name in LOCAL_HOSTS or name in extra


@app.middleware("http")
async def reject_cross_origin_writes(request: Request, call_next):
    if not local_host(request.headers.get("host")):
        return JSONResponse({"detail": "只接受通过 127.0.0.1 或 localhost 访问"}, status_code=403)
    if request.method not in ("GET", "HEAD", "OPTIONS") and not same_origin(
        request.headers.get("origin"), request.headers.get("host")
    ):
        return JSONResponse({"detail": "拒绝来自其他网页的修改请求"}, status_code=403)
    return await call_next(request)


@app.middleware("http")
async def project_scope(request: Request, call_next):
    if request.method in ('GET', 'HEAD') and (
        not request.url.path.startswith('/api/') or request.url.path in {'/api/health', '/api/projects'}
    ):
        return await call_next(request)
    pid = request.headers.get("x-mars-project") or request.query_params.get("project") or "current"
    if v1 := re.fullmatch(r"/v1/projects/([^/]+)/(.+)", request.url.path):
        if request.method == "POST" and "/v1/projects/{pid}/" + v1[2].rstrip("/") in READ_POSTS:
            return await call_next(request)
        pid = v1[1]
    try:
        project = await asyncio.to_thread(project_store.get, pid, include_activity=False)
    except (OSError, ValueError, yaml.YAMLError) as error:
        if v1:  # Let the v1 boundary report the registry error in its own envelope.
            return await call_next(request)
        return JSONResponse({"detail": str(error)}, status_code=400)
    token = projects.selected.set(project)
    try:
        read_only = request.method in ('GET', 'HEAD') or (request.method == 'POST' and request.url.path in READ_POSTS)
        if project.get("demo") and not read_only and request.url.path.startswith("/api/"):
            return JSONResponse({"detail": "演示项目只读：可以查看结果，不能启动或修改。"}, status_code=403)
        if (
            not project["connected"]
            and request.url.path.startswith(("/api/runs", "/api/study-drafts", "/api/jobs/"))
            and request.method not in ("GET", "HEAD")
        ):
            return JSONResponse(
                {
                    "detail": "此项目尚未连接可执行的内核工作区，可以保存设置和浏览产物；当前内核尚未提供独立项目运行接口。"
                },
                status_code=409,
            )
        return await call_next(request)
    finally:
        projects.selected.reset(token)


@app.exception_handler(ValueError)
async def invalid_input(_request: Request, error: ValueError):
    return JSONResponse({"detail": str(error)}, status_code=400)


@app.exception_handler(RuntimeError)
async def execution_error(_request: Request, error: RuntimeError):
    return JSONResponse({"detail": str(error)}, status_code=400)


@app.exception_handler(OSError)
async def file_error(_request: Request, error: OSError):
    return JSONResponse({"detail": f"无法访问文件或文件夹：{error}"}, status_code=400)


def _connected() -> bool:
    project = projects.selected.get()
    return project is None or bool(project["connected"])


def _runs_root() -> Path:
    project = projects.selected.get()
    return Path(project["runs_dir"]) if project else settings.runs_dir


def _hidden_runs() -> set[str]:
    return set((projects.selected.get() or {}).get("hidden_runs", []))


def _run_names() -> dict[str, str]:
    return (projects.selected.get() or {}).get("run_names", {})


def _tasks_dir() -> Path:
    """Contracts the app writes: the project's tasks/ folder, or the app's own data/tasks for the default workspace."""
    root = _project_root()
    return Path(root) / "tasks" if root else launcher.tasks_dir


def _events(run_id: str, since: int = 0) -> list[dict[str, Any]]:
    return core.events(_api(), run_id, since) if _connected() else projects.saved_events(_runs_root() / run_id, since)


def _project_root() -> str | None:
    """The selected project's folder, or None for the core's own default workspace."""
    project = projects.selected.get()
    return None if project is None or project["builtin"] else project["path"]


def _api_for(project_root: str | None) -> core.Scoped:
    """mars.api scoped to a project; background jobs keep the project they were started in."""
    try:
        module = core.load(settings.core_root)
    except core.CoreUnavailable as error:
        raise HTTPException(503, str(error)) from error
    if project_root is not None and not core.supports_projects(module):
        raise HTTPException(409, "当前内核不支持在独立项目中执行，只能浏览已保存的产物。")
    return core.Scoped(module, project_root)


def _api() -> core.Scoped:
    if not _connected():
        raise HTTPException(409, "此项目尚未连接可执行的内核工作区，当前只能浏览已保存的产物。")
    return _api_for(_project_root())


def _core_supports_projects() -> bool:
    try:
        return core.supports_projects(core.load(settings.core_root))
    except (core.CoreUnavailable, ImportError):
        return False


app.include_router(job_routes.routes(_api, settings.data_dir / "job-settings.json"))


def named_project_evidence(text):
    selected = projects.selected.get() or {}
    if '项目' not in text and 'project' not in text.lower():
        return []
    matches = []
    for project in project_store.list():
        if project.get('missing'):
            continue
        for label in (project['name'], project['id']):
            name = re.escape(label)
            if re.search(rf'(?:项目|project)\s*[「“"]?{name}(?![a-zA-Z0-9])|{name}[」”"]?\s*(?:项目|project)', text, re.IGNORECASE):
                matches.append(project)
                break
    references = []
    for project in matches:
        if project['id'] == selected.get('id'):
            continue
        source = {'project': project['name'], 'project_id': project['id']}
        if sum(p['name'] == project['name'] for p in matches) > 1 and project['id'] not in text:
            references.append({**source, 'clarification': '项目同名，请指定项目编号'})
            continue
        scoped = _api_for(project['path'])
        folder = Path(project['runs_dir'])
        runs = sorted((p for p in folder.glob('*/contract.yaml') if p.parent.name not in project.get('hidden_runs', [])),
                      key=lambda p: p.stat().st_mtime, reverse=True)
        titles = {p: artifacts.contract(p.parent).get('title', '') for p in runs}
        named = [p for p in runs if p.parent.name in text or titles[p] and titles[p] in text]
        references.append({**source, 'research': [{'id': p.parent.name, 'title': titles[p]} for p in runs]})
        for path in named or runs[:3]:
            references.append({**source, 'run': path.parent.name, 'source': str(path.parent),
                               'summary': scoped.read_information('research', object_id=path.parent.name, section='summary')})
    return references


app.include_router(command_routes.routes(_api, named_project_evidence))
app.include_router(sysview.routes(
    _runs_root,
    lambda: Path(_project_root() or settings.core_root),
    settings.core_root,
    lambda: models_config.config_path() or settings.core_root / "configs/models.yaml", _api, _hidden_runs,
))
app.include_router(report_routes.routes(_api))
app.include_router(create_v1_router(lambda: project_store, lambda root: _api_for(root), launcher))


project_store.supports_projects = _core_supports_projects
if os.environ.get("MARS_DEMO_PROJECT"):  # the installer's read-only demo project (real results, no repo or data needed)
    project_store.register(os.environ["MARS_DEMO_PROJECT"])
if os.environ.get("MARS_DEFAULT_PROJECT"):
    project_store.register(os.environ["MARS_DEFAULT_PROJECT"])


def _run_dir(run_id: str) -> Path:
    root = _runs_root()
    path = root / run_id
    if (
        not artifacts.RUN_ID.match(run_id)
        or not path.resolve().is_relative_to(root.resolve())
        or not artifacts.is_run_dir(path)
    ):
        raise HTTPException(404, f"运行 {run_id} 不存在")
    return path


def _status(api: Any, run_id: str, *, summary_only: bool = False, include_efficiency: bool = True) -> dict[str, Any]:
    """api.status(); a record caught mid-write reads as invalid JSON, which the next poll sees whole."""
    try:
        if not _connected():
            return projects.saved_status(_runs_root() / run_id)
        if summary_only and "summary_only" in inspect.signature(api.status).parameters:
            return dict(api.status(run_id, summary_only=True))
        if not include_efficiency and "include_efficiency" in inspect.signature(api.status).parameters:
            return dict(api.status(run_id, include_efficiency=False))
        return dict(api.status(run_id))
    except (OSError, ValueError, KeyError) as error:
        return {"phase": f"unknown: {type(error).__name__}", "running": False, "pid": None}


class StartRequest(BaseModel):
    run_id: str
    contract_yaml: str
    human_approval: bool = True


@app.get("/api/health")
def health() -> dict[str, Any]:
    try:
        api = core.load(settings.core_root)
        return {
            "core_root": str(settings.core_root),
            "core_found": True,
            "api_version": api.API_VERSION,
            "version": api.version() if hasattr(api, 'version') else 'unknown',
            "error": None,
        }
    except (core.CoreUnavailable, ImportError) as error:
        return {"core_root": str(settings.core_root), "core_found": False, "api_version": None, "error": str(error)}


def _draft_summary(ident: str, created: float) -> dict:
    return {
        'id': ident, 'draft': True, 'title': '', 'state': 'new', 'kind': 'research',
        'task_id': '', 'phase': '', 'pid': None, 'step1_round': None, 'events': 0,
        'started': datetime.fromtimestamp(created).strftime('%Y-%m-%d %H:%M:%S'),
        'has_report': False, 'last_event': None, 'routes': [], 'alerts': [],
    }


@app.put('/api/study-drafts/{ident}')
def save_study_draft(ident: str):
    return _draft_summary(ident, _api().save_study_draft(ident))


class StudyStart(BaseModel):
    discussion_id: str = ''
    minutes: dict | None = None
    transcript_digest: str | None = None
    text: str = ''
    external_papers: Literal['model'] | StrictInt | None = None
    datasets: list[str] = Field(default_factory=list)
    environment: Literal['local', 'remote'] | None = None
    contract: dict | None = None


@app.post('/api/study-drafts/{ident}/start')
def start_study_draft(ident: str, body: StudyStart):
    return {'run_id': _api().start_study_draft(ident, **body.model_dump())}


@app.get("/api/runs")
def list_runs(include_drafts: bool = False) -> list[dict[str, Any]]:
    api = _api() if _connected() else None
    root = _runs_root()
    if not root.exists():
        return []
    hidden = _hidden_runs()
    runs = [
        artifacts.summary(path, _status(api, path.name, summary_only=True), _events(path.name))
        for path in root.iterdir()
        if path.name not in hidden and artifacts.is_run_dir(path) and path.resolve().is_relative_to(root.resolve())
    ]
    if include_drafts and api:
        known = hidden | {run['id'] for run in runs}
        runs.extend(_draft_summary(ident, created) for ident, created in api.study_drafts().items() if ident not in known)
    names = _run_names()
    for run in runs:
        if run["id"] in names:
            run["title"] = names[run["id"]]
    return sorted(runs, key=lambda r: (r["last_event"] or {}).get("ts") or r.get("started") or "", reverse=True)


@app.get("/api/runs/{run_id}")
def run_detail(run_id: str, include_efficiency: bool = True) -> dict[str, Any]:
    run_dir, api = _run_dir(run_id), _api() if _connected() else None
    status = _status(api, run_id, include_efficiency=include_efficiency)
    found = artifacts.detail(run_dir, status, _events(run_id))
    if run_id in _run_names():
        found["title"] = _run_names()[run_id]
    project = projects.selected.get()
    reports = Path(project["reports_dir"]) if project else settings.data_dir / "exports"
    found["followups"] = artifacts.followups(reports, run_id)
    try:
        if api:
            # status already returns the public route summaries, including lineage. Avoid doing every Git
            # lookup twice on each workbench refresh; retain the explicit API fallback for older cores.
            summaries = status.get("routes")
            artifacts.add_lineage(
                found["routes"], summaries if isinstance(summaries, list) else api.route_summaries(run_id)
            )
    except (OSError, ValueError, KeyError):
        pass  # a record caught mid-write; the next reload has it
    return found


@app.get('/api/experiments')
def experiments(
    limit: int = 500,
    offset: int = 0,
    source: str | None = None,
    task_id: str | None = None,
    candidate_id: str | None = None,
    dataset: str | None = None,
    status: str | None = None,
):
    filters = {k: v for k, v in locals().items() if k not in {'limit', 'offset'} and v is not None}
    rows = _api_for(_project_root()).experiments(limit=limit, offset=offset, **filters)
    declared = declaration()
    return [presentation.experiment(row, declared['metrics'], declared.get('dataset_specs', [])) for row in rows]


@app.get("/api/jobs")
def jobs(remote_progress: bool = False) -> dict[str, Any]:
    """List active jobs and project tasks. Fetch remote training progress over SSH only on request."""
    if not _connected():
        return {
            "tasks": [],
            "core": [],
            "app": [],
            "core_error": None,
            "max_parallel": gpu.MAX_PARALLEL,
            **library.compute_summary(_runs_root()),
        }
    api = _api()
    try:
        core_jobs = list(api.active_jobs(remote_progress=remote_progress))
    except (OSError, ValueError, KeyError) as error:
        core_jobs, core_error = [], str(error)
    else:
        core_error = None
    hidden = _hidden_runs()
    tasks = presentation.task_groups([
        presentation.task_view(api, row) for row in api.list() if row.get("params", {}).get("run_id") not in hidden
    ])
    titles = {
        path.name: artifacts.contract(path).get('title') or '研究'
        for path in _runs_root().glob('*')
        if artifacts.is_run_dir(path)
    }
    names = _run_names()
    titles.update(names)
    for task in tasks:
        rid = task.get("params", {}).get("run_id")
        if rid in names:
            task["title"] = names[rid]
    core_jobs = [{**job, 'title': titles.get(job.get('run_id'), '研究')} for job in core_jobs if job.get('run_id') not in hidden]
    app_jobs = [
        {
            "kind": task["kind"],
            "id": task["id"],
            "title": task['title'],
            "state": task["state"],
            "run_id": task["params"].get("run_id"),
        }
        for task in tasks
        if task["state"] in ("running", "waiting_model")
    ]
    usage = library.compute_summary(_runs_root())
    usage['recent'] = [{**row, 'title': titles.get(row['run_id'], '研究')} for row in usage.get('recent', []) if row['run_id'] not in hidden]
    return {
        "tasks": tasks,
        "core": core_jobs,
        "app": app_jobs,
        "core_error": core_error,
        "max_parallel": gpu.MAX_PARALLEL,
        **usage,
    }


@app.get('/api/dashboard')
def dashboard():
    runs = list_runs()
    tasks = jobs()['tasks']
    represented = set()
    objects = {}
    for task in tasks:
        run_id = task.get('params', {}).get('run_id') or task.get('params', {}).get('research_run')
        run = next((r for r in runs if r['id'] == run_id), None)
        if run:
            represented.add(run_id)
            task = {
                **task,
                'title': run['title'],
                'rounds': sum(r['iterations'] for r in run['routes']),
                'current_step': task.get('current_step') or run.get('phase'),
                'current_activity': (run.get('last_event') or {}).get('label'),
            }
        key = run_id if run else task['id']
        previous = objects.get(key)
        link = _runs_root() / run_id / 'job_id' if run else None
        canonical = link.read_text().strip() if link and link.is_file() else ''
        if previous and previous['id'] == canonical:
            continue
        if previous and task['id'] != canonical and previous.get('created_at', 0) > task.get('created_at', 0):
            continue
        objects[key] = task
    combined = list(objects.values())
    for run in runs:
        if run['id'] not in represented and run['state'] == 'running':
            combined.append(
                {
                    'id': run['id'],
                    'kind': 'research',
                    'title': run['title'],
                    'state': 'running',
                    'params': {'run_id': run['id']},
                    'completed_steps': [],
                    'current_step': run.get('phase'),
                    'rounds': sum(r['iterations'] for r in run['routes']),
                }
            )
    recent = [
        task
        for task in combined
        if task['state'] == 'completed' and task['kind'] in {'research', 'refine', 'verify', 'batch', 'hpo'}
    ]
    baseline_progress = []
    if _connected():
        ready = _api().project_readiness()
        decl = declaration()
        latest = artifacts.contract(_runs_root() / runs[0]['id']) if runs else {}
        gates = latest.get('targets', {}).get('gates') or []
        for item in ready['baseline']:
            for name, value in item['metrics'].items():
                field = decl['metrics']['fields'].get(name, {})
                gate = next((g for g in gates if g.get('metric') == name), {})
                change = gate.get('max_worse')
                scale = abs(value) if gate.get('relative') else 1
                direction = 1 if field.get('better') == 'lower' else -1
                expected = (
                    value + direction * change * scale if change is not None else gate.get('max', gate.get('min'))
                )
                baseline_progress.append(
                    {
                        'key': name,
                        'label': field.get('label', name),
                        'dataset': item['dataset'],
                        'baseline': value,
                        'value': None,
                        'expected': expected,
                        'acceptable': None,
                        'better': field.get('better', 'lower'),
                        'baseline_only': change == 0,
                    }
                )
    if _connected() and baseline_progress:
        datasets = {d['name']: d for d in decl.get('dataset_specs', [])}
        # The kernel supplies the same label/tag aggregation used by saved research reports.
        baseline_progress = _api().summarize_datasets(baseline_progress, datasets)
    return {
        'active': [task for task in combined if task['state'] in {'running', 'waiting_model'}],
        'recent': recent[:8],
        'baseline_progress': baseline_progress,
    }


@app.get("/api/execution-environments")
def execution_environments() -> dict[str, Any]:
    api = _api()
    if not hasattr(api, "execution_environments"):
        raise HTTPException(503, "当前内核尚未提供执行环境选择接口，请更新 mars-core。")
    return api.execution_environments()


@app.get("/api/runs/{run_id}/report", response_class=PlainTextResponse)
def report(run_id: str) -> str:
    path = _run_dir(run_id) / "report.md"
    if not path.exists():
        raise HTTPException(404, "报告尚未生成（运行结束时由内核写出）")
    return path.read_text(encoding="utf-8")


@app.get("/api/runs/{run_id}/log", response_class=PlainTextResponse)
def run_log(run_id: str) -> str:
    _run_dir(run_id)
    return launcher.log_tail(run_id, runs_dir=_runs_root())


@app.get("/api/runs/{run_id}/export/{fmt}")
def export_run(run_id: str, fmt: str) -> FileResponse:
    """Word full report / PowerPoint summary / Excel per-iteration data, built from the run's artifacts."""
    run_dir = _run_dir(run_id)
    try:
        project = projects.selected.get()
        working = project is not None and not project.get("demo")
        out = Path(project["reports_dir"]) if working else settings.data_dir / "exports"
        owner = Path(project["path"]) if working and not project.get("builtin") else settings.data_dir
        if not out.resolve().is_relative_to(owner.resolve()):
            raise ValueError("报告目录链接到项目以外")
        path = export.export(fmt, run_dir, _api(), out)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    return FileResponse(path, media_type=export.MEDIA_TYPES[fmt], filename=path.name)


def _pending(run_id: str) -> dict[str, Any] | None:
    """The approval the run is parked at, per api.status() (phase awaiting_approval + pending_approval)."""
    run_dir = _run_dir(run_id)
    status = _status(_api() if _connected() else None, run_id)
    node = status.get("pending_node")
    if node:
        if node["kind"] != "proposals":
            return {"node": node, "kind": node["kind"]}
        return {
            **artifacts.approval(
                run_dir, status["step1_round"], node["payload"]["choices"], artifacts.contract(run_dir)
            ),
            "node": node,
            "kind": "proposals",
        }
    if status.get("phase") != "awaiting_approval" or not status.get("step1_round"):
        return None
    return artifacts.approval(
        run_dir, status["step1_round"], status.get("pending_approval") or [], artifacts.contract(run_dir)
    )


def _control(action: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    """Run a mars.api control call; its refusals (unknown run, already running, id taken) become 4xx."""
    try:
        return action()
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    except RuntimeError as error:
        raise HTTPException(409, str(error)) from error
    except OSError as error:
        raise HTTPException(500, f"无法启动内核命令行：{error}") from error


class ResearchControlRequest(BaseModel):
    action: str
    text: str = ""
    family: str = ""
    paused: bool = True
    candidate: str = ""
    budget: dict[str, float | int | None] = Field(default_factory=dict)
    mode: str = "key"
    timeout_hours: float | None = None


@app.post("/api/runs/{run_id}/control")
def research_control(run_id: str, body: ResearchControlRequest) -> dict[str, Any]:
    _run_dir(run_id)
    api = _api()
    actions = {
        "note": lambda: api.research_note(run_id, body.text, body.family),
        "pause": lambda: api.pause_family(run_id, body.family, body.paused),
        "continue": lambda: api.continue_candidate(run_id, body.candidate),
        "proposal": lambda: api.add_proposal(run_id, body.text),
        "budget": lambda: api.set_budget(run_id, body.budget),
        "mode": lambda: api.set_approval(run_id, body.mode, body.timeout_hours),
        "stop": lambda: api.stop_research(run_id),
    }
    if body.action not in actions:
        raise HTTPException(400, "未知研究操作")
    return _control(lambda: actions[body.action]() or {"run_id": run_id, "saved": True})


# ----- model connection settings (the file MARS_MODELS_CONFIG points at; keys only in its env file) -----
model_checks = models_config.CheckRunner(settings.core_root, settings.deploy_root, settings.data_dir / "model-checks")


class ModelsRequest(BaseModel):
    providers: dict[str, dict[str, Any]]
    roles: dict[str, dict[str, Any]]
    fallbacks: dict[str, str] = {}
    retries: int | None = None
    retry_window_minutes: float | None = Field(default=None, strict=True)


class KeyRequest(BaseModel):
    name: str
    value: str


class CheckRequest(BaseModel):
    role: str
    skip_thinking: bool = False
    full: bool = False


def _editable_models() -> tuple[Path, dict[str, Any]]:
    path = models_config.config_path()
    if path is None:
        raise HTTPException(
            409,
            "没有设置 MARS_MODELS_CONFIG：内核正在用自带的 configs/models.yaml，应用不修改内核目录。"
            "请用 MARS_MODELS_CONFIG 指定一个配置文件后再编辑（内网部署包会自动设置）。",
        )
    try:
        return path, models_config.load(path)
    except (OSError, ValueError, yaml.YAMLError) as error:
        raise HTTPException(500, f"读取 {path} 失败：{error}") from error


@app.get("/api/models")
def models_view() -> dict[str, Any]:
    return {
        **models_config.view(settings.core_root),
        "roles_required": list(models_config.ROLES),
        "check_available": model_checks.available(),
        "check_script": str(model_checks.script),
        "checks": model_checks.latest(),
    }


@app.put("/api/models")
def models_save(body: ModelsRequest) -> dict[str, Any]:
    path, original = _editable_models()
    merged = models_config.merge(original, body.model_dump())
    try:
        models_config.save(path, merged)
        core.load(settings.core_root).model_profiles(path, save_tiers=True)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    return models_view()


@app.put("/api/models/keys")
def models_key(body: KeyRequest) -> dict[str, Any]:
    """Stores a key in the env file; the response says where and whether it is set, never the value."""
    path, cfg = _editable_models()
    try:
        written = models_config.set_key(path, cfg, body.name.strip(), body.value)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    return {**written, "keys": models_config.key_status(cfg, path)}


@app.post("/api/models/check")
def models_check(body: CheckRequest) -> dict[str, Any]:
    try:
        return {"id": model_checks.start(body.role, body.skip_thinking, full=body.full)}
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    except RuntimeError as error:
        raise HTTPException(409, str(error)) from error


@app.get("/api/models/check/{cid}")
def models_check_status(cid: str) -> dict[str, Any]:
    try:
        return model_checks.get(cid)
    except KeyError as error:
        raise HTTPException(404, f"检查 {cid} 不存在") from error


# ----- run control -----
app.include_router(onboarding_routes.routes(_api))


@app.get("/api/declaration")
def declaration() -> dict[str, Any]:
    """What the selected project declares (metrics, checks, datasets) and whether it can execute, read-only."""
    root = _project_root()
    if root is None:
        return {
            "ready": False,
            "metrics": {"primary": None, "fields": {}},
            "checks": [],
            "datasets": [],
            "problems": ["请先新建或打开一个项目文件夹"],
        }
    found = _api_for(root).inspect_project(metadata_only=True)  # UI reads metadata; execution binds full fingerprints.
    binding = found.get("binding") or {}
    metrics = binding.get("metrics") or {"primary": None, "fields": {}}
    dataset_specs = _api_for(root).datasets()
    return {
        "ready": bool(found["ready"].get("local")),
        "metrics": metrics,
        'columns': presentation.columns(metrics),
        'external_research': _api_for(root).review_contract({})['project_external_research'],
        "checks": binding.get("checks") or [],
        "datasets": [d["name"] for d in dataset_specs],
        "default_datasets": _api_for(root).datasets('page', limit=1)['default_datasets'],
        "dataset_specs": dataset_specs,
        "problems": [c["message"] for c in found["checks"] if c["status"] == "fail" and "local" in c["required_for"]],
    }


@app.get("/api/templates")
def templates() -> list[dict[str, Any]]:
    return launcher.templates(_tasks_dir())


@app.post("/api/runs")
def start_run(body: StartRequest) -> dict[str, Any]:
    try:
        spec = yaml.safe_load(body.contract_yaml)
    except yaml.YAMLError as error:
        raise HTTPException(400, f"研究约定不是合法的 YAML：{error}") from error
    api = _api()
    return _control(
        lambda: launcher.start(api, body.run_id.strip(), spec, body.human_approval, _runs_root(), _tasks_dir())
    )


@app.post("/api/runs/{run_id}/resume")
def resume_run(run_id: str) -> dict[str, Any]:
    pending = _pending(run_id)
    if pending is not None and pending.get('kind') != 'conclusion':
        raise HTTPException(409, "这个运行停在人工确认点，请先选择进入 Step2 的方案")
    api = _api()

    def resume() -> dict[str, Any]:
        api.resume(run_id)
        return {"run_id": run_id}

    return _control(resume)


@app.post("/api/runs/{run_id}/stop")
def stop_run(run_id: str) -> dict[str, Any]:
    """api.stop freezes the CLI, ends its whole process tree (training, gateway, CodingAgent) and keeps the checkpoint."""
    _run_dir(run_id)
    api = _api()
    if not api.stop(run_id) and api.status(run_id).get('task_state') != 'interrupted':
        raise HTTPException(409, f"运行 {run_id} 没有在进行")
    return {"run_id": run_id, "stopped": True}


app.include_router(chart_routes.routes(lambda: _api_for(_project_root())))
app.include_router(workspace_routes.routes(project_store, _api))


# ----- built frontend (web/dist) -----
DIST = APP_ROOT / "web/dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        return FileResponse(
            DIST / "index.html", headers={"Cache-Control": "no-cache"}
        )  # an upgrade loads its new hashed assets
