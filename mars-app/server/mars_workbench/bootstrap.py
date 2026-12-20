"""One application instance owns its adapters. Registry resolution is late-bound."""

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, HTTPException

from .adapters.mars_api import ExecutionAdapter, Projects, ResearchAdapter
from .adapters.memory_adapter import MemoryAdapter
from .application import Commands, Queries
from .http import routes


def create_v1_router(registry: Callable[[], Any], api_for: Callable[[str], Any], launcher: Any) -> APIRouter:
    def load_api(root: str):
        try:
            return api_for(root)
        except HTTPException as exc:
            if exc.status_code not in (409, 503):
                raise
            return None
        except ImportError:
            return None

    projects = Projects(registry, load_api)
    research = ResearchAdapter(projects)
    memory = MemoryAdapter(projects.run_path, projects.api_for)
    return routes(Queries(research, memory), Commands(ExecutionAdapter(projects, launcher), research))
