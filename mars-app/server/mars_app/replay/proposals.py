"""Read draft and reviewed proposals, keeping IDs local to a single Step 1 round."""

from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path

from .fields import key, obj, rows, text
from .origins import Origins
from .reader import Reader
from .sources import Sources


def _versions(reader: Reader, file: Path) -> dict[str, tuple[dict, dict]]:
    versions = {}
    for row in reader.collection(file):
        proposal = obj(row["proposal"]) if "proposal" in row else row
        pid = key(proposal.get("id"))
        if not pid:
            continue
        if pid in versions:
            reader.warnings.add("同轮提案编号重复，已跳过对应版本")
            versions[pid] = ({}, {})
        else:
            versions[pid] = proposal, row
    return versions


def _changes(proposal: dict) -> list[str]:
    return [change for row in rows(proposal.get("changes"))[:8] if (change := text(row.get("change"), 360))]


def _round_plans(reader: Reader, folder: Path, n: int, sources: Sources, origins: Origins) -> list[dict]:
    drafts = _versions(reader, folder / "proposals.json")
    judged = folder / "judged_proposals.json"
    reviewed = _versions(reader, judged if reader.permitted(judged) else folder / "debate.json")
    handoffs = defaultdict(list)
    for hand in reader.collection(folder / "handoff.json"):
        if "round" in hand and (type(hand["round"]) is not int or hand["round"] != n):
            continue
        if pid := key(hand.get("id")):
            handoffs[pid].append(hand)
    ranking = {key(item.get("id")): item for item in reader.collection(folder / "ranking.json")}
    plans = []
    for pid in dict.fromkeys([*ranking, *reviewed, *drafts]):
        if not pid:
            continue
        proposal, review = reviewed.get(pid, ({}, {}))
        draft, raw = drafts.get(pid, ({}, {}))
        original = obj(review.get("original"))
        if original and original.get("id", pid) == pid:
            draft = original
        ranked = ranking.get(pid, {})
        selected = handoffs.get(pid, [])
        carried = bool(review.get("carried_from") or raw.get("carried_from"))
        plan = {
            "id": pid,
            "round": n,
            "reviewed": bool(proposal),
            "title": text(proposal.get("title")) or text(ranked.get("title")) or text(draft.get("title")),
            "summary": text(proposal.get("one_sentence"))
            or text(ranked.get("one_sentence"))
            or text(draft.get("one_sentence")),
            "original_title": text(draft.get("title")),
            "original_summary": text(draft.get("one_sentence")),
            "original_changes": _changes(draft),
            "original_spec": text(draft.get("implementation_spec"), 720),
            "draft_citations": sources.citations(draft, carried),
            "changes": _changes(proposal),
            "spec": text(proposal.get("implementation_spec"), 720),
            "citations": sources.citations(proposal, carried),
            "implementations": [],
        }
        plan["selected"] = origins.accept(plan, proposal, selected)
        plans.append(plan)
    return plans


def proposals(reader: Reader, origins: Origins) -> tuple[list[dict], list[dict], list[dict]]:
    plans, papers, materials = [], [], []
    folders = reader.dirs("step1", r"r\d{1,6}")
    counts = Counter(int(folder.name[1:]) for folder in folders)
    for folder in folders:
        n = int(folder.name[1:])
        if counts[n] != 1:
            reader.warnings.add("研究轮次目录重复")
            continue
        sources = Sources(reader, folder, n, materials, papers)
        plans.extend(_round_plans(reader, folder, n, sources, origins))
    # Check uniqueness across all rounds, even when only part of the list is displayed.
    if len(plans) > 150:
        reader.warnings.add("提案列表达到上限")
    return plans[:150], papers, materials
