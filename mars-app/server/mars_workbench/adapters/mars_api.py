"""Resolve registered identities, read kernel state and submit explicitly authorized commands."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from ..domain.identity import ProjectId, RunId, RunRef
from ..domain.models import ApproveProposals, Conflict, NotFound, Projection, ProjectSummary, ReadOnly, StartRun
from .legacy_artifacts import LegacyArtifacts, run_dirs


@dataclass(frozen=True, slots=True)
class RegisteredProject:
    root: Path
    hidden: frozenset[str]
    demo: bool
    connected: bool

    def run_path(self, ref: RunRef) -> Path:
        path = self.root / "runs" / ref.run_id
        if ref.run_id in self.hidden or path.resolve() != path or not LegacyArtifacts(path, ref).exists():
            raise NotFound("运行不存在")
        return path

    def has_job(self, rid: RunId) -> bool:
        return (self.root / "runs/jobs" / rid / "job.json").is_file()


@dataclass(frozen=True, slots=True)
class Projects:
    registry: Callable[[], Any]
    load_api: Callable[[str], Any]

    def get(self, pid: ProjectId, *, for_write: bool = False) -> RegisteredProject:
        try:
            project = self.registry().get(pid, include_activity=False)
        except ValueError as exc:
            raise NotFound("项目不存在") from exc
        if for_write and project.get("builtin"):
            raise ReadOnly("内置项目只读")
        if project["id"] != pid or project.get("builtin"):
            raise NotFound("请选择已登记的项目")
        root = Path(project["path"]).resolve()
        if not root.is_dir() or not (root / "runs").resolve().is_relative_to(root):
            raise NotFound("项目不可访问")
        return RegisteredProject(root, frozenset(project.get("hidden_runs", ())), project["demo"], project["connected"])

    def api_for(self, pid: ProjectId):
        return self.load_api(str(self.get(pid).root))

    def run_path(self, ref: RunRef) -> Path:
        return self.get(ref.project_id).run_path(ref)

    def writable(self, ref: RunRef, *, starting: bool = False):
        project = self.get(ref.project_id, for_write=True)
        if project.demo:
            raise ReadOnly("演示项目只读")
        if not starting:
            project.run_path(ref)
        if project.has_job(ref.run_id):
            raise Conflict("运行与独立任务重名，不能执行控制命令")
        api = self.load_api(str(project.root)) if project.connected else None
        if api is None:
            raise Conflict("项目尚未连接可执行的内核")
        return api, project.root


@dataclass(frozen=True, slots=True)
class ResearchAdapter:
    projects_store: Projects

    def projects(self):
        return Projection(
            [
                ProjectSummary(ProjectId(p["id"]), p["name"], p["connected"], bool(p.get("demo") or not p["connected"]))
                for p in self.projects_store.registry().list()
            ]
        )

    def runs(self, pid: ProjectId):
        project = self.projects_store.get(pid)
        runs = []
        warnings = []
        for path in run_dirs(project.root):
            if path.name in project.hidden:
                continue
            try:
                ref = RunRef(pid, RunId(path.name))
            except ValueError:
                continue
            artifacts = LegacyArtifacts(path, ref)
            runs.append(artifacts.summary(self.status(project, ref, artifacts.warnings)))
            warnings.extend(artifacts.warnings)
        return Projection(runs, warnings)

    def artifacts(self, ref: RunRef):
        return LegacyArtifacts(self.projects_store.run_path(ref), ref)

    def status(self, project: RegisteredProject, ref: RunRef, warnings: list[str]) -> dict:
        api = self.projects_store.load_api(str(project.root))
        if api is None or project.has_job(ref.run_id):
            return {}
        try:
            return api.status(ref.run_id, summary_only=True, include_efficiency=False)
        except (OSError, ValueError, LookupError, TypeError, yaml.YAMLError):
            # Old copies can lack their worker or execution binding. The saved
            # run still has useful evidence and remains available for replay.
            warnings.append(f"{ref.run_id}: kernel status unavailable")
            return {}

    def summary(self, ref: RunRef):
        project = self.projects_store.get(ref.project_id)
        artifacts = LegacyArtifacts(project.run_path(ref), ref)
        return Projection(artifacts.summary(self.status(project, ref, artifacts.warnings)), artifacts.warnings)

    def system(self, ref: RunRef):
        project = self.projects_store.get(ref.project_id)
        artifacts = LegacyArtifacts(project.run_path(ref), ref)
        return Projection(artifacts.system(self.status(project, ref, artifacts.warnings)), artifacts.warnings)

    def literature(self, ref: RunRef):
        artifacts = self.artifacts(ref)
        return Projection(artifacts.literature(), artifacts.warnings)

    def proposals(self, ref: RunRef):
        artifacts = self.artifacts(ref)
        return Projection(artifacts.proposals(), artifacts.warnings)

    def visuals(self, ref: RunRef, node_id: str):
        artifacts = self.artifacts(ref)
        return Projection(artifacts.visuals(node_id), artifacts.warnings)

    def evolution(self, ref: RunRef):
        artifacts = self.artifacts(ref)
        return Projection(artifacts.evolution(), artifacts.warnings)

    def trace(self, ref: RunRef, cursor: int, limit: int):
        return self.artifacts(ref).trace(cursor, limit)

    def trace_call(self, ref: RunRef, call_id: str):
        return self.artifacts(ref).trace_call(call_id)


@dataclass(frozen=True, slots=True)
class ExecutionAdapter:
    projects: Projects
    launcher: Any

    def start_run(self, command: StartRun):
        ref = command.ref
        api, root = self.projects.writable(ref, starting=True)
        try:
            spec = yaml.safe_load(command.contract_yaml)
        except yaml.YAMLError as exc:
            raise ValueError("研究约定不是合法的 YAML") from exc
        if (root / "runs" / ref.run_id).exists():
            raise Conflict("运行 ID 已存在")
        task = root / "tasks" / f"{ref.run_id}.yaml"
        if task.resolve() != task:
            raise ValueError("研究约定路径无效")
        self.launcher.start(api, ref.run_id, spec, command.human_approval, root / "runs", task.parent)

    def delete_run(self, ref: RunRef):
        api, root = self.projects.writable(ref)
        artifacts = LegacyArtifacts(root / "runs" / ref.run_id, ref)
        try:
            status = api.status(ref.run_id, summary_only=True, include_efficiency=False)
        except (ValueError, LookupError, yaml.YAMLError) as exc:
            raise Conflict("无法确认研究运行状态，请刷新后重试") from exc
        if artifacts.running(status):
            raise Conflict("该研究正在运行中，请先暂停或中断后再删除")
        try:
            self.projects.registry().remove(ref.project_id, str(root), "delete", ref.run_id)
        except ValueError as exc:
            # The registry and kernel recheck ownership and activity under their locks.
            raise Conflict(str(exc)) from exc

    def approve_proposals(self, command: ApproveProposals, expected: dict):
        api, _ = self.projects.writable(command.ref)
        answer = command.approve
        try:
            api.approve_research(
                command.ref.run_id,
                {"approve": answer} if isinstance(answer, bool) else answer,
                approval_id=command.approval_id,
                expected_pending=expected,
            )
        except api.ApprovalConflict as exc:
            raise Conflict(str(exc)) from exc

    def interrupt_run(self, ref: RunRef):
        api, _ = self.projects.writable(ref)
        api.interrupt_research(ref.run_id)

    def resume_run(self, ref: RunRef):
        api, _ = self.projects.writable(ref)
        from mars.integrity import RunInvalidated

        try:
            api.resume(ref.run_id)
        except RunInvalidated as exc:
            raise Conflict(str(exc)) from exc
