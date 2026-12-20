"""Keep source and proposal joins local to the round that issued their identifiers."""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

from ..domain.identity import RoundId, RunRef, SourceRef
from .legacy_artifacts_io import Reader, obj, rows, text


def _source_id(row) -> str:
    return text(row) or text(obj(row).get("source_id")) or text(obj(row).get("id"))


def _source_name(value) -> str:
    # Runs can move across operating systems. Never resolve a recorded path.
    name = text(value).replace("\\", "/").rsplit("/", 1)[-1].strip()
    return name if name.strip(". ") and re.fullmatch(r"[\w. ()+-]+", name) else ""


def _material_kind(value) -> str:
    kind = text(value).lower().replace("-", "_")
    return kind if re.fullmatch(r"[a-z][a-z0-9_]*", kind) else ""


def _collection(value, field: str) -> list:
    items = obj(value).get(field, value)
    return items if isinstance(items, list) else []


def _fields(row: dict, *keys: str) -> dict:
    return {key: row[key] for key in keys if key in row}


class ResearchRound:
    def __init__(self, reader: Reader, folder: Path, ref: RunRef):
        self.reader = reader
        self.folder = folder
        self.ref = ref
        self.round_id = RoundId(folder.name)
        self.links: dict[str, list[dict]] = defaultdict(list)

    def literature(self) -> list[dict]:
        raw = self.reader.load(self.folder / "screening.json")
        screen = obj(raw)
        selected = _collection(raw, "selected")
        kept = {_source_id(row) for row in _collection(screen, "kept")}
        sources = {}
        decisions = defaultdict(list)
        cards = defaultdict(list)
        # A source can be selected for more than one research question. The final
        # budget decision ("kept") takes precedence over selection and cached cards.
        for item in selected:
            if sid := _source_id(item):
                decisions[sid].append(_fields(obj(item), "question_id", "reason"))
        catalog = self.reader.load(self.folder / "sources.json")
        for item in [
            *_collection(catalog, "sources"),
            *_collection(screen, "sources"),
            *selected,
            *_collection(screen, "kept"),
        ]:
            if sid := _source_id(item):
                sources.setdefault(sid, {}).update(obj(item))
        for card in rows(self.reader.load(self.folder / "cards.json")):
            if sid := text(card.get("source_id")):
                sources.setdefault(sid, card)
                cards[sid].append(
                    _fields(card, "id", "verified", "full_text", "mechanism", "limitations", "quote", "error")
                )
        result = []
        for sid, source in sources.items():
            identity = SourceRef(self.ref, self.round_id, sid).as_dict()
            retained = sid in kept if "kept" in screen else source.get("kept")
            result.append(
                {
                    **identity,
                    **_fields(source, "url", "year", "authors", "abstract", "doi"),
                    "kind": "literature",
                    "title": text(source.get("title")),
                    "selected": sid in decisions
                    if "selected" in screen or isinstance(raw, list)
                    else source.get("selected"),
                    "kept": retained,
                    "decisions": decisions[sid],
                    "cards": cards[sid],
                }
            )
            self.links[sid].append(identity)
            for card in cards[sid]:
                if ident := text(card.get("id")):
                    self.links[ident].append(identity)
        for material in rows(self.reader.load(self.folder / "kb_cited.json")):
            if sid := text(material.get("id")):
                identity = SourceRef(self.ref, self.round_id, sid).as_dict()
                self.links[sid].append(identity)
                result.append(
                    {
                        **identity,
                        "kind": "local",
                        "source_name": _source_name(material.get("source")),
                        "material_kind": _material_kind(material.get("kind")),
                        "title": text(material.get("title")),
                        "text": text(material.get("text")),
                        "cards": [],
                        "kept": None,
                    }
                )
        return result

    def citations(self, proposal: dict, carried: bool) -> list[dict]:
        result = []
        for evidence in rows(proposal.get("evidence")):
            ident = text(evidence.get("id"))
            links = self.links.get(ident, [])
            inherited = carried or proposal.get("carried_from") or evidence.get("carried_reference")
            result.append(
                {
                    "id": ident,
                    "how_used": text(evidence.get("how_used")),
                    "source": links[0] if not inherited and len(links) == 1 else None,
                }
            )
        return result

    def indexed(self, filename: str) -> dict[str, dict]:
        items = self.reader.load(self.folder / filename)
        groups = defaultdict(list)
        for item in rows(_collection(items, "proposals")):
            proposal = obj(item.get("proposal"))
            pid = text(item.get("id")) or text(proposal.get("id"))
            if not pid:
                continue
            if proposal.get("id", pid) != pid or (
                filename == "handoff.json" and "round" in item and f"r{item['round']}" != str(self.round_id)
            ):
                self.reader.warnings.append(f"Conflicting proposal identity in {filename}")
                continue
            groups[pid].append(item)
        if any(len(group) > 1 for group in groups.values()):
            self.reader.warnings.append(f"Ambiguous proposal in {filename}")
        return {pid: group[0] for pid, group in groups.items() if len(group) == 1}

    def proposals(self) -> list[dict]:
        self.literature()
        drafts = self.indexed("proposals.json")
        judged = (
            "judged_proposals.json" if self.reader.permitted(self.folder / "judged_proposals.json") else "debate.json"
        )
        reviews = self.indexed(judged)
        hands = self.indexed("handoff.json")
        ranks = self.indexed("ranking.json")
        result = []
        for pid in dict.fromkeys([*ranks, *drafts, *reviews, *hands]):
            raw = drafts.get(pid, {})
            review = reviews.get(pid, {})
            hand = hands.get(pid, {})
            rank = ranks.get(pid, {})
            original = obj(raw.get("proposal")) or raw or obj(review.get("original"))
            revised = obj(review.get("proposal")) or review
            handoff = obj(hand.get("proposal")) or hand
            carried = bool(raw.get("carried_from") or review.get("carried_from"))
            latest = handoff or revised or original or rank
            result.append(
                {
                    "round_id": str(self.round_id),
                    "proposal_id": pid,
                    "title": text(latest.get("title")) or text(rank.get("title")),
                    "original": original or None,
                    "revised": revised or None,
                    "handoff": handoff or None,
                    "reference": text(obj(hand.get("proposal_ref")).get("reference")),
                    "ranking": rank or None,
                    "review": _fields(
                        review, "critiques", "rebuttals", "precheck", "revision_status", "revision_reason"
                    ),
                    "citations": self.citations(latest, carried),
                    "original_citations": self.citations(original, carried),
                }
            )
        return result
