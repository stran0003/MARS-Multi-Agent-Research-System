"""Run-local read models for current projects and offline copies of research runs."""

from __future__ import annotations

import json
import re
from pathlib import Path

from ..domain.identity import JobId, RunRef
from ..domain.models import EvolutionGraph, LiteratureView, ProposalView, RunSummary, SystemGraphDTO
from .legacy_artifacts_evolution import evolution
from .legacy_artifacts_io import Reader, obj, rows, text
from .legacy_artifacts_research import ResearchRound
from .legacy_artifacts_visuals import visuals
from .trace_normalizer import read_jsonl, trace_call_detail, trace_page

_PAUSED = {"paused", "interrupted", "stopped"}
_CREDENTIAL = re.compile(
    r"""(?i)(\bbearer\s+|(?:api[_ -]?key|password|access_token|authorization)["']?\s*[:=]\s*["']?(?:bearer\s+)?)"""
    r"""[^\s"',;}&]+|sk-[\w-]{12,}"""
)


def _diagnostic(value) -> str | None:
    # Legacy copies can contain raw provider errors. Never return unrelated fields or credentials.
    if isinstance(value, dict):
        value = text(value.get("message")) or text(value.get("error")) or text(value.get("detail"))
    return _CREDENTIAL.sub(r"\1[redacted]", text(value)[:4096]) or None


def _stop_detail(reader: Reader) -> str | None:
    path = reader.root / "events.jsonl"
    if not reader.permitted(path):
        return None
    # Read backwards in blocks so recent conclusions need only one disk read.
    try:
        with path.open("rb") as stream:
            offset = stream.seek(0, 2)
            partial = b""
            while offset:
                size = min(offset, 65536)
                offset -= size
                stream.seek(offset)
                lines = (stream.read(size) + partial).split(b"\n")
                partial = lines[0] if offset else b""
                for line in reversed(lines[1:] if offset else lines):
                    if b"conclusion" not in line:
                        continue
                    try:
                        event = obj(json.loads(line))
                    except (ValueError, RecursionError):
                        continue
                    if event.get("gate") == "conclusion":
                        comment = _diagnostic(event.get("comment"))
                        return comment[:1500] if comment else None
    except OSError:
        reader.warnings.append("Unreadable events.jsonl")
    return None


def _run_state(reader: Reader, status: dict) -> tuple[str, str | None, str | None]:
    state = text(status.get("task_state")) or text(status.get("state"))
    phase = text(status.get("phase"))
    # A research phase can still be step1/step2 while the worker is paused.
    if not state and (status.get("running") or phase not in {"", "starting", "step1", "step2", "implementing"}):
        state = phase or "running"
    if not state and (reader.permitted("report.md") or reader.permitted("result.json")):
        state = "finished"
    if state and state not in _PAUSED:
        return state, None, None

    saved = obj(reader.load("state.json"))
    state = state or text(saved.get("state")) or text(saved.get("status"))
    if state and state not in _PAUSED:
        return state, None, None
    config = obj(reader.load("model_configuration_error.json"))
    reason = _diagnostic(status.get("stop_reason")) or _diagnostic(saved.get("stop_reason"))
    detail = _diagnostic(status.get("last_error")) or _diagnostic(saved.get("last_error"))
    if config or status.get("error_type") == "ModelConfigurationError":
        reason = "model_configuration_error"
        detail = (
            _diagnostic(config.get("error"))
            or _diagnostic(config.get("reason"))
            or _diagnostic(config)
            or _diagnostic(status.get("task_error"))
            or detail
        )
    if state or reason or detail:
        return state or "interrupted", reason, detail or _diagnostic(status.get("task_error"))
    return phase, None, None


def run_dirs(project_root: Path) -> list[Path]:
    reader = Reader(project_root)
    paths = reader.dirs("runs", r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}")
    return [path for path in paths if reader.permitted(path / "contract.yaml")]


def _metric(reader: Reader, contract: dict) -> tuple[str, str]:
    # A run's frozen execution binding wins over later edits to the project.
    binding = obj(obj(reader.load("execution.json")).get("binding"))
    config = obj(binding.get("config"))
    metrics = obj(config.get("metrics")) or obj(contract.get("metrics"))
    if not metrics and not contract.get("metric"):
        project = Reader(reader.root.parent.parent)
        metrics = obj(project.config(".mars/project.yaml").get("metrics"))
        reader.warnings.extend(project.warnings)
    metric = text(metrics.get("primary")) or text(contract.get("metric"))
    field = obj(obj(metrics.get("fields")).get(metric))
    direction = text(field.get("better")) or text(field.get("direction")) or text(contract.get("direction"))
    return metric, direction


def _observations(reader: Reader) -> list[dict]:
    """Group status updates for the same logical node, preserving each route and iteration."""
    observed = {}
    for line, event in read_jsonl(reader, "events.jsonl"):
        label = text(event.get("node_id"))
        if not label:
            continue
        family = text(event.get("family")) or text(event.get("route"))
        number = event.get("round")
        round_id = f"r{number}" if type(number) is int else text(number)
        iteration = event.get("iteration") if type(event.get("iteration")) is int else None
        node = observed.setdefault(
            (label, family, round_id, iteration),
            {
                "id": f"observed:{line}",
                "label": label,
                "state": "observed",
                "round_id": round_id or None,
                "route_id": family or None,
                "iteration": iteration,
                "events": 0,
            },
        )
        node["events"] += 1
        node["state"] = text(event.get("decision")) or text(event.get("status")) or node["state"]
    return list(observed.values())


class LegacyArtifacts:
    def __init__(self, run_dir: Path, ref: RunRef):
        self.reader = Reader(run_dir)
        self.ref = ref
        self.warnings = self.reader.warnings

    def exists(self) -> bool:
        return self.reader.permitted("contract.yaml")

    def pending(self) -> dict | None:
        return obj(self.reader.load("pending.json")) or None

    def running(self, status: dict) -> bool:
        # A pending approval can mask a live worker in the displayed summary.
        return bool(status.get("running")) or _run_state(self.reader, status)[0] == "running"

    def summary(self, status: dict) -> RunSummary:
        contract = self.reader.config("contract.yaml")
        metric, direction = _metric(self.reader, contract)
        rounds = self.reader.rounds()
        approval = obj(status.get("pending_node")) or self.pending()
        if not approval and obj(status.get("pending_approval")).get("id"):
            approval = status["pending_approval"]
        if approval:
            state = "awaiting_approval"
            pause_reason = error_detail = None
        else:
            state, pause_reason, error_detail = _run_state(self.reader, status)
        if not state:
            if self.reader.permitted("step2", directory=True):
                state = "step2"
            else:
                state = "step1" if rounds else "starting"
        raw_job = text(status.get("job_id")) or self.reader.read("job_id", limit=256).strip()
        try:
            job = JobId(raw_job) if raw_job else None
        except ValueError:
            self.warnings.append("Invalid task identifier")
            job = None
        stop_reason = result_level = None
        if state in {"completed", "finished", "success"}:
            stop_reason = _diagnostic(status.get("stop_reason"))
            result_level = text(status.get("result_level"))
            if not stop_reason or not result_level:
                saved = obj(self.reader.load("result.json"))
                stop_reason = stop_reason or _diagnostic(saved.get("stop_reason"))
                result_level = result_level or text(saved.get("result_level")) or None
        return RunSummary(
            self.ref,
            text(contract.get("title")) or text(contract.get("objective")) or self.ref.run_id,
            state,
            [folder.name for folder in rounds],
            metric,
            direction,
            approval,
            job,
            pause_reason,
            error_detail,
            stop_reason=stop_reason,
            stop_detail=_stop_detail(self.reader) if stop_reason or result_level == "not_reached" else None,
            result_level=result_level,
            running=self.running(status) if approval else bool(status.get("running")) or state == "running",
        )

    def system(self, status: dict) -> SystemGraphDTO:
        summary = self.summary(status)
        nodes = [
            {
                "id": "run",
                "label": summary.title,
                "state": summary.state,
                "metric": summary.metric,
                "direction": summary.direction,
                "job_id": summary.job_id,
                "pause_reason": summary.pause_reason,
                "error_detail": summary.error_detail,
            }
        ]
        edges = []
        for number in summary.rounds:
            folder = self.reader.root / "step1" / number
            previous = "run"
            for stage, files in (
                ("literature", ("screening.json", "sources.json", "cards.json", "kb_cited.json")),
                ("proposals", ("proposals.json", "judged_proposals.json", "ranking.json")),
                ("handoff", ("handoff.json",)),
            ):
                uid = f"{number}:{stage}"
                state = "recorded" if any(self.reader.permitted(folder / file) for file in files) else "unknown"
                if stage == "handoff" and summary.approval and number == summary.rounds[-1] and state == "unknown":
                    state = "awaiting_approval"
                nodes.append({"id": uid, "label": stage, "state": state, "round_id": number})
                edges.append({"source": previous, "target": uid})
                previous = uid
        routes = rows(self.reader.load("step2/routes_final.json"))
        families = {text(row.get("id")): text(row.get("status")) for row in routes if text(row.get("id"))}
        for path in self.reader.dirs("step2", r"[\w.-]+"):
            if path.name not in {"rounds", "baseline"} and self.reader.dirs(path, r"i[0-9]+"):
                families.setdefault(path.name, "recorded")
        for family, state in families.items():
            uid = f"route:{family}"
            nodes.append({"id": uid, "label": family, "state": state or "unknown"})
            edges.append({"source": "run", "target": uid})
        for node in _observations(self.reader):
            nodes.append(node)
            family = node["route_id"]
            owner = f"route:{family}" if family in families else "run"
            edges.append({"source": owner, "target": node["id"]})
        return SystemGraphDTO(self.ref, nodes, edges)

    def literature(self) -> LiteratureView:
        sources = []
        for folder in self.reader.rounds():
            sources.extend(ResearchRound(self.reader, folder, self.ref).literature())
        return LiteratureView(self.ref, sources)

    def proposals(self) -> ProposalView:
        plans = []
        for folder in self.reader.rounds():
            plans.extend(ResearchRound(self.reader, folder, self.ref).proposals())
        return ProposalView(self.ref, plans)

    def visuals(self, node_id: str) -> dict:
        return visuals(self.reader, node_id)

    def evolution(self) -> EvolutionGraph:
        return evolution(self.reader, self.ref, self.proposals().proposals)

    def trace(self, cursor: int, limit: int):
        return trace_page(self.reader.root, self.ref, cursor, limit)

    def trace_call(self, call_id: str):
        return trace_call_detail(self.reader.root, self.ref, call_id)
