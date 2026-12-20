"""Run-local read models for current projects and offline copies of research runs."""

from __future__ import annotations

from pathlib import Path

from ..domain.identity import JobId, RunRef
from ..domain.models import EvolutionGraph, LiteratureView, ProposalView, RunSummary, SystemGraphDTO
from .legacy_artifacts_evolution import evolution
from .legacy_artifacts_io import Reader, obj, rows, text
from .legacy_artifacts_research import ResearchRound
from .trace_normalizer import read_jsonl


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

    def summary(self, status: dict) -> RunSummary:
        contract = self.reader.config("contract.yaml")
        metric, direction = _metric(self.reader, contract)
        rounds = self.reader.rounds()
        approval = obj(status.get("pending_node")) or self.pending()
        if not approval and obj(status.get("pending_approval")).get("id"):
            approval = status["pending_approval"]
        state = text(status.get("task_state")) or text(status.get("state")) or text(status.get("phase"))
        if approval:
            state = "awaiting_approval"
        elif not state:
            if self.reader.permitted("report.md") or self.reader.permitted("result.json"):
                state = "finished"
            elif self.reader.permitted("step2", directory=True):
                state = "step2"
            else:
                state = "step1" if rounds else "starting"
        raw_job = text(status.get("job_id")) or self.reader.read("job_id", limit=256).strip()
        try:
            job = JobId(raw_job) if raw_job else None
        except ValueError:
            self.warnings.append("Invalid task identifier")
            job = None
        return RunSummary(
            self.ref,
            text(contract.get("title")) or text(contract.get("objective")) or self.ref.run_id,
            state,
            [folder.name for folder in rounds],
            metric,
            direction,
            approval,
            job,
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

    def evolution(self) -> EvolutionGraph:
        return evolution(self.reader, self.ref, self.proposals().proposals)
