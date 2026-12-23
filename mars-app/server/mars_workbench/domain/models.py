"""Immutable read models. Extensions from research projects stay in the evidence rows."""

from dataclasses import dataclass, field
from typing import Generic, Literal, TypeVar

from .identity import JobId, ProjectId, RunRef

T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class ProjectSummary:
    project_id: ProjectId
    name: str
    connected: bool
    read_only: bool


@dataclass(frozen=True, slots=True)
class RunSummary:
    ref: RunRef
    title: str
    state: str
    rounds: list[str]
    metric: str
    direction: str
    approval: dict | None = None
    job_id: JobId | None = None
    pause_reason: str | None = None
    error_detail: str | None = None
    stop_reason: str | None = None
    result_level: str | None = None
    running: bool = False
    stop_detail: str | None = None


@dataclass(frozen=True, slots=True)
class SystemGraphDTO:
    ref: RunRef
    nodes: list[dict]
    edges: list[dict]


@dataclass(frozen=True, slots=True)
class LiteratureView:
    ref: RunRef
    sources: list[dict]


@dataclass(frozen=True, slots=True)
class ProposalView:
    ref: RunRef
    proposals: list[dict]


@dataclass(frozen=True, slots=True)
class EvolutionGraph:
    """Edges preserve each parent, including parents from another route."""

    ref: RunRef
    nodes: list[dict]
    edges: list[dict]
    metric_labels: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class TracePage:
    ref: RunRef
    calls: list[dict]
    tools: list[dict]
    total: int


@dataclass(frozen=True, slots=True)
class MemoryView:
    project_id: ProjectId
    entries: list[dict]
    summary: dict
    screening: dict | None = None


@dataclass(frozen=True, slots=True)
class MemorySnapshot:
    ref: RunRef
    snapshots: list[dict]


@dataclass(frozen=True, slots=True)
class Projection(Generic[T]):
    data: T
    warnings: list[str] = field(default_factory=list)
    next_cursor: int | None = None


@dataclass(frozen=True, slots=True)
class ApiEnvelope(Generic[T]):
    revision: str
    data: T
    completeness: Literal["complete", "partial", "error"] = "complete"
    next_cursor: int | None = None
    warnings: list[str] = field(default_factory=list)
    schema_version: int = 1


@dataclass(frozen=True, slots=True)
class StartRun:
    ref: RunRef
    contract_yaml: str
    human_approval: bool


@dataclass(frozen=True, slots=True)
class ApproveProposals:
    ref: RunRef
    approval_id: str
    revision: str
    approve: list[str] | bool


class Conflict(Exception):
    """The command no longer applies to the current run state."""


class NotFound(Exception):
    """The requested project or run is unavailable."""


class ReadOnly(Exception):
    """The selected project does not allow commands."""
