"""Remove project-owned directories under the project and task locks."""

import json
import shutil
from contextlib import ExitStack
from pathlib import Path
from tempfile import mkdtemp

import yaml
from send2trash import send2trash

from mars import jobs
from mars.discussions import draft_records
from mars.project import Scope, resolve_path


def recycle(root: Path, run_id: str | None = None, *, permanent: bool = False) -> None:
    with jobs.folder_guard(root):
        _recycle(root, run_id, permanent)


def _recycle(root: Path, run_id: str | None, permanent: bool) -> None:
    from mars.api import _process

    scope = Scope(root)
    if (
        scope.root == Path.home()
        or scope.root in Path(__file__).resolve().parents
        or scope.root == Path(scope.root.anchor)
    ):
        raise ValueError("请选择独立的研究项目文件夹")
    manifest = scope.path(".mars/project.yaml")
    if root.is_symlink() or not manifest.is_file() or manifest.is_symlink():
        raise ValueError("请选择已登记的 MARS 项目文件夹")
    config = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    if not isinstance(config, dict) or config.get("demo"):
        raise ValueError("演示项目或无效项目不能移到回收站")
    if scope.runs.is_symlink() or scope.path("runs/jobs").is_symlink() or scope.path(".mars").is_symlink():
        raise ValueError("项目运行目录或元数据目录是符号链接，无法移到回收站")
    run = scope.run(run_id) if run_id else None
    if permanent and (
        not run or run.name.casefold() in {"jobs", "discussions", "drafts"} or run.resolve().name != run_id
    ):
        raise ValueError("只能删除指定的单条研究")
    draft_paths = {path for ident, path, _ in draft_records(scope) if ident == run_id} if run else set()
    has_run = run is not None and (run / 'contract.yaml').is_file()
    if run and (run.is_symlink() or not (has_run or (draft_paths and not permanent))):
        raise ValueError("没有找到该研究的本地文件夹")
    busy = "该研究正在运行中，请先暂停或中断后再删除"
    candidates = [run.name] if run else (path.parent.name for path in scope.runs.glob("*/run.lock"))
    for name in candidates:
        if _process(name, scope.root)[0]:
            raise ValueError(busy if permanent else "请先停止正在运行的研究，再移到回收站")

    link = run / "job_id" if run else None
    linked_id = link.read_text(encoding="utf-8").strip() if link and link.is_file() else None
    owned_paths = sorted(path for path in draft_paths if path.parent.name != "jobs")
    with ExitStack() as locks:
        for path in owned_paths:
            if path.parent.name == "discussions":
                try:
                    locks.enter_context(jobs.control(path, blocking=False))
                except BlockingIOError as error:
                    raise ValueError("讨论正在更新，请稍后重试") from error
        for record in sorted(scope.path("runs/jobs").glob("*/job.json")):
            directory = jobs.directory(record.parent.name, scope.root)
            if directory.is_symlink() or record.is_symlink():
                raise ValueError("任务记录是符号链接，无法移到回收站")
            params = json.loads(record.read_text(encoding="utf-8")).get("params", {})
            owner = params.get("run_id")
            owned = (
                run is None
                or directory in draft_paths
                or owner == run_id
                or (not owner and directory.name == linked_id)
            )
            if not owned and params.get("research_run") != run_id:
                continue
            try:
                locks.enter_context(jobs.control(directory, blocking=False))
            except BlockingIOError as error:
                raise ValueError("关联任务正在处理操作，请稍后重试") from error
            status = jobs.status(directory.name, project_root=scope.root)
            if status["running"] or (permanent and status.get("state") == "running"):
                raise ValueError(busy if permanent else "请先停止关联的运行中任务，再移到回收站")
            if owned:
                owned_paths.append(directory)
        if has_run:
            owned_paths.append(run)
        if permanent:
            _protect_inputs(scope, config, owned_paths)
        if run and (permanent or len(owned_paths) > 1):
            _recycle_together(scope, run, owned_paths, permanent)
        else:
            send2trash(str(owned_paths[0] if run else scope.root))


def _protect_inputs(scope: Scope, config: dict, directories: list[Path]) -> None:
    if scope.path(".mars").resolve() != scope.path(".mars") or any(path.resolve() != path for path in directories):
        raise ValueError("研究目录或元数据目录包含链接，无法删除")
    repo, datasets = config.get("repo") or {}, config.get("datasets") or []
    if not isinstance(repo, dict) or not isinstance(datasets, list) or any(not isinstance(d, dict) for d in datasets):
        raise ValueError("无法确认项目源码或数据集位置，无法删除")
    inputs = [repo.get("path"), repo.get("setup_patch")]
    for dataset in datasets:
        inputs.extend((dataset.get("data"), dataset.get("config")))
    for value in inputs:
        if not value:
            continue
        source = resolve_path(value, scope.root)
        if any(source.is_relative_to(path) for path in directories):
            raise ValueError("研究目录中包含项目源码或数据集，无法删除")


def _recycle_together(scope: Scope, run: Path, directories: list[Path], permanent: bool) -> None:
    # Stage the entire study before removing anything. A failed move is reversible.
    bundle = Path(mkdtemp(prefix=f"{run.name}-", dir=scope.path(".mars")))
    moved = []
    try:
        for source in directories:
            target = bundle / source.relative_to(scope.root)
            target.parent.mkdir(parents=True, exist_ok=True)
            source.rename(target)
            moved.append((source, target))
        if permanent:
            shutil.rmtree(bundle)
        else:
            send2trash(str(bundle))
    except Exception:
        # A locked file may interrupt permanent removal. Restore whatever still exists.
        for source, target in reversed(moved):
            if target.exists():
                target.rename(source)
        shutil.rmtree(bundle, ignore_errors=True)
        raise
