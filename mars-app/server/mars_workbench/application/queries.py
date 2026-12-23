"""Read-side use cases. No execution capability is available here."""

import hashlib
import json
from dataclasses import asdict, dataclass
from typing import TypeVar

from ..domain.identity import ProjectId, RunRef
from ..domain.models import ApiEnvelope, Projection, RunSummary
from ..ports import MemoryQueries, ResearchQueries

T = TypeVar("T")


def _revision(value: object) -> str:
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode()).hexdigest()


def approval_revision(ref: RunRef, pending: dict) -> str:
    return _revision({"ref": asdict(ref), "pending": pending})


def envelope(result: Projection[T]) -> ApiEnvelope[T]:
    # A pending node is the versioned resource for approval. Background activity
    # unrelated to that node must not invalidate a researcher's selection.
    if isinstance(result.data, RunSummary) and result.data.approval:
        version = approval_revision(result.data.ref, result.data.approval)
    else:
        version = _revision(asdict(result))
    return ApiEnvelope(
        revision=version,
        data=result.data,
        warnings=result.warnings,
        completeness="partial" if result.warnings else "complete",
        next_cursor=result.next_cursor,
    )


@dataclass(frozen=True, slots=True)
class Queries:
    research: ResearchQueries
    experience: MemoryQueries

    def projects(self):
        return envelope(self.research.projects())

    def runs(self, pid: ProjectId):
        return envelope(self.research.runs(pid))

    def summary(self, ref: RunRef):
        return envelope(self.research.summary(ref))

    def system(self, ref: RunRef):
        return envelope(self.research.system(ref))

    def literature(self, ref: RunRef):
        return envelope(self.research.literature(ref))

    def proposals(self, ref: RunRef):
        return envelope(self.research.proposals(ref))

    def visuals(self, ref: RunRef, node_id: str):
        return envelope(self.research.visuals(ref, node_id))

    def evolution(self, ref: RunRef):
        return envelope(self.research.evolution(ref))

    def trace(self, ref: RunRef, cursor: int, limit: int):
        return envelope(self.research.trace(ref, cursor, limit))

    def trace_call(self, ref: RunRef, call_id: str):
        return envelope(self.research.trace_call(ref, call_id))

    def memory(self, pid: ProjectId):
        return envelope(self.experience.memory(pid))

    def screen(self, pid: ProjectId, options: dict):
        return envelope(self.experience.screen(pid, options))

    def memory_snapshot(self, ref: RunRef):
        return envelope(self.experience.memory_snapshot(ref))
