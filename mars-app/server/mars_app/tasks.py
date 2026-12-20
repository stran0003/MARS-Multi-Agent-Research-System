"""Shared task lookup and legacy storage for verification and hyperparameter searches."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

LEGACY_ID = re.compile(r"^[0-9]{8}-[0-9]{6}-[0-9a-f]{4}$")


class TaskManager:
    kind: str
    legacy_file: str

    def __init__(self, root: Path, api: Callable[[str | None], Any], project_root: str | None = None) -> None:
        self.root, self._api, self.project_root = root, api, project_root

    def _jobs(self) -> Iterator[dict[str, Any]]:
        for job in self._api(self.project_root).list():
            if job["kind"] == self.kind and not (self.kind == "verify" and job["params"].get("implementation_only")):
                yield job

    def _job(self, identity: str) -> dict[str, Any] | None:
        return next((j for j in self._jobs() if identity in (j["id"], j["params"].get("legacy_id"))), None)

    def _legacy(self, identity: str) -> dict[str, Any]:
        path = self.root / identity / self.legacy_file
        if (
            not LEGACY_ID.fullmatch(identity)
            or not path.is_file()
            or not path.resolve().is_relative_to(self.root.resolve())
        ):
            raise KeyError(identity)
        return json.loads(path.read_text(encoding="utf-8"))

    def _details(self, detail: Callable[[str, dict[str, Any] | None], dict[str, Any]]) -> Iterator[dict[str, Any]]:
        # Snapshot once per refresh. A resumed job takes precedence over its legacy file.
        jobs = {}
        for job in self._jobs():
            jobs.setdefault(job["params"].get("legacy_id", job["id"]), job)
        for path in sorted(self.root.glob("*/" + self.legacy_file), reverse=True):
            jobs.setdefault(path.parent.name, None)
        for identity, job in jobs.items():
            try:
                yield detail(identity, job)
            except (KeyError, ValueError, OSError):
                continue
