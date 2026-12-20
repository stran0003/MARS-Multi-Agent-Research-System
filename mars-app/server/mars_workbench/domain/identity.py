"""Public identities are stable across moves and scoped to the owning run."""

import re
from dataclasses import dataclass
from functools import total_ordering


class Identifier(str):
    def __new__(cls, value: str):
        if isinstance(value, Identifier) and not isinstance(value, cls):
            raise TypeError(f"Expected {cls.__name__}")
        if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", value):
            raise ValueError(f"Invalid {cls.__name__}")
        return super().__new__(cls, value)


class ProjectId(Identifier):
    """An identifier issued by the project registry."""


class JobId(Identifier):
    """A task may execute on behalf of a run."""


class RunId(Identifier):
    """A legacy run can share the spelling of a task ID. Its authority is the run record."""


@dataclass(frozen=True, slots=True)
class RunRef:
    project_id: ProjectId
    run_id: RunId

    def __post_init__(self):
        if not isinstance(self.project_id, ProjectId) or not isinstance(self.run_id, RunId):
            raise TypeError("A run requires project and run identities")


@total_ordering
@dataclass(frozen=True, slots=True)
class RoundId:
    value: str

    def __post_init__(self):
        if not isinstance(self.value, str) or not re.fullmatch(r"r(0|[1-9][0-9]*)", self.value):
            raise ValueError("Invalid round ID")

    def __str__(self) -> str:
        return self.value

    def __lt__(self, other):
        if not isinstance(other, RoundId):
            return NotImplemented
        return (len(self.value), self.value) < (len(other.value), other.value)


@dataclass(frozen=True, slots=True)
class SourceRef:
    ref: RunRef
    round_id: RoundId
    source_id: str

    def as_dict(self) -> dict:
        return {
            "project_id": self.ref.project_id,
            "run_id": self.ref.run_id,
            "round_id": self.round_id.value,
            "source_id": self.source_id,
        }


@dataclass(frozen=True, slots=True)
class CandidateRef:
    ref: RunRef
    route_id: str
    iteration: int

    def as_dict(self) -> dict:
        return {
            "project_id": self.ref.project_id,
            "run_id": self.ref.run_id,
            "route_id": self.route_id,
            "iteration": self.iteration,
        }
