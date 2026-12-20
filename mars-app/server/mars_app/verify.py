"""Verification views and legacy artifact readers. Execution belongs to mars.api tasks."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable

import yaml

from mars_app.tasks import LEGACY_ID, TaskManager

JOB_ID = LEGACY_ID
RESULT_KEYS = (
    "ok",
    "metrics",
    "missing_metrics",
    "curve",
    "info",
    "plots",
    "checks",
    "elapsed_seconds",
    "executed_on",
    "run_dir",
    "error",
)
IMPLEMENTATION_KEYS = (
    "ok",
    "candidate_dir",
    "branch",
    "commit",
    "changed_files",
    "violations",
    "checks",
    "measure_checks",
    "gates",
)


def compact_result(result: dict[str, Any]) -> dict[str, Any]:
    return {k: result.get(k) for k in RESULT_KEYS}


def compact_implementation(impl: dict[str, Any]) -> dict[str, Any]:
    out = {k: impl.get(k) for k in IMPLEMENTATION_KEYS}
    out["turns"] = [
        {k: t.get(k) for k in ("turn", "status", "seconds", "violations", "reverted", "error")}
        for t in impl.get("turns") or []
    ]
    out["summary"] = str(impl.get("summary") or "")[-4000:]
    return out


def compare(job: dict[str, Any], contract: dict[str, Any]) -> dict[str, Any]:
    """Compatibility entry point for callers of the old view helper."""
    from mars_app.core import load
    from mars_app.settings import Settings

    return load(Settings.from_env().core_root).compare_verification(job, contract)


class VerifyManager(TaskManager):
    kind = "verify"
    legacy_file = "job.json"

    def __init__(
        self, root: Path, runs_dir: Path, api: Callable[[str | None], Any], project_root: str | None = None
    ) -> None:
        super().__init__(root, api, project_root)
        self.runs_dir = runs_dir

    def load(self, vid: str) -> dict[str, Any]:
        return self._legacy(vid)

    def create(
        self,
        title: str,
        task_path: Path,
        spec: str,
        datasets: list[str],
        steps: int,
        seed: int,
        parent: str,
        environment: str | None = None,
        project_root: str | None = None,
    ) -> str:
        return self._api(self.project_root).submit(
            "verify",
            {
                "title": title or spec.strip().splitlines()[0][:80],
                "task": str(task_path),
                "spec": spec,
                "parent": parent,
                "datasets": datasets,
                "steps": steps,
                "seed": seed,
                "environment": environment,
            },
        )

    def resume(self, vid: str) -> None:
        found = self._job(vid)
        if found:
            self._api(self.project_root).resume(found["id"])
        else:
            old = self.load(vid)
            self._api(self.project_root).submit(
                "verify",
                {
                    **old,
                    "legacy_id": vid,
                    "legacy_implementation": old.get("implementation"),
                    "legacy_results": old.get("results", {}),
                },
            )

    def stop(self, vid: str) -> None:
        found = self._job(vid)
        if found is None:
            raise RuntimeError("这个验证没有在进行")
        self._api(self.project_root).stop(found["id"])

    def detail(self, vid: str) -> dict[str, Any]:
        return self._detail(vid, self._job(vid))

    def _detail(self, vid: str, task: dict[str, Any] | None) -> dict[str, Any]:
        if task:
            result = task.get("result", {})
            job = {
                **task["params"],
                **result,
                "id": vid,
                "state": task["state"],
                "job_id": task["id"],
                "running": task["running"],
                "error": task.get("error"),
                "result_level": task.get("result_level"),
                "created": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(task["created_at"])),
                "implementation": compact_implementation(result["implementation"])
                if result.get("implementation")
                else None,
                "results": {
                    d: {role: compact_result(value) for role, value in pair.items()}
                    for d, pair in result.get("results", {}).items()
                },
            }
            job["stage"] = (
                ("failed" if task.get("error") else "done")
                if task["state"] == "completed"
                else "interrupted"
                if task["state"] == "interrupted"
                else "evaluating"
                if job["implementation"]
                else "implementing"
            )
        else:
            job = self.load(vid)
            job.update(state="completed" if job["stage"] == "done" else "interrupted", running=False)
        runs = Path(job["project_root"]) / "runs" if job.get("project_root") else self.runs_dir
        try:
            contract = yaml.safe_load((runs / job["run_id"] / "contract.yaml").read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError):
            contract = {}
        comparison = self._api(self.project_root).compare_verification(
            job, contract, historical=job.get("stage") == "done" and not job.get("comparison")
        )
        return {**job, "targets": contract.get("targets") or {}, "comparison": comparison}

    def list(self) -> list[dict[str, Any]]:
        items = []
        for detail in self._details(self._detail):
            items.append(
                {
                    key: detail.get(key)
                    for key in (
                        "id",
                        "title",
                        "run_id",
                        "stage",
                        "state",
                        "running",
                        "datasets",
                        "steps",
                        "created",
                        "error",
                        "result_level",
                    )
                }
                | {"all_ok": detail["comparison"]["all_ok"] if detail["stage"] == "done" else None}
            )
        return items
