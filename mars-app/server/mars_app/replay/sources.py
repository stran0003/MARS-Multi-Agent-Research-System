"""Resolve evidence card IDs within their own Step 1 round."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from .fields import PRIVATE, key, rows, text
from .reader import Reader


def _material(record: dict, round_number: int) -> dict:
    # A local citation need not expose a private path or the contents of the file.
    kind = key(record.get("kind"))
    filename = title = ""
    if kind == "baseline_code":
        source = record.get("source")
        if isinstance(source, str):
            leaf = key(source.replace("\\", "/").split("/")[-1])
            if re.fullmatch(r"[\w.-]{1,80}\.(?:py|cpp|m|jl|java|rs|c|h|js|ts|r)", leaf, re.IGNORECASE):
                filename = leaf
        label = text(record.get("title"), 88)
        if re.fullmatch(r"(?:def|class) [\w.]+|module", label):
            title = label
    return {"id": record["id"], "round": round_number, "kind": kind, "file": filename, "title": title}


def _verified(card: dict, source: dict) -> bool:
    if not text(source.get("title")) or card.get("verified") is not True:
        return False
    for row in (source, card):
        if row.get("error") or any(str(row.get(k, "")).strip().lower() == "web" for k in ("source", "type", "kind")):
            return False
    if any(card.get(k) for k in ("reused", "carried_reference", "carried_from")):
        return False
    return all(not card.get(k) or not source.get(k) or card[k] == source[k] for k in ("title", "url"))


def _paper(source: dict, round_number: int) -> dict:
    url = source.get("url")
    if (
        not isinstance(url, str)
        or not re.fullmatch(r"https://[\w.-]+/[\w./-]{1,180}", url)
        or PRIVATE.search(url.removeprefix("https://"))
    ):
        url = ""
    return {
        "id": source["id"],
        "round": round_number,
        "title": text(source["title"]),
        "url": url,
        "full_text": False,
        "summary": "",
        "cards": [],
    }


class Sources:
    def __init__(self, reader: Reader, folder: Path, round_number: int, materials: list, papers: list):
        self.links: dict[str, tuple[str, str]] = {}
        local = reader.collection(folder / "kb_cited.json")
        cards = reader.collection(folder / "cards.json")
        names = Counter(key(record.get("id")) for record in local + cards)
        for record in local:
            identity = key(record.get("id"))
            if identity and names[identity] == 1 and len(materials) < 240:
                materials.append(_material(record, round_number))
                self.links[identity] = ("local", identity)

        status = reader.load(folder / "research_status.json")
        if isinstance(status, dict) and (status.get("external_research") is False or status.get("local_only") is True):
            return
        sources = reader.collection(folder / "sources.json")
        counts = Counter(key(s.get("id")) for s in sources)
        unique = {sid: s for s in sources if (sid := key(s.get("id"))) and counts[sid] == 1}
        by_source = {}
        for card in cards:
            cid, sid = key(card.get("id")), key(card.get("source_id"))
            source = unique.get(sid)
            if not cid or names[cid] != 1 or not source or not _verified(card, source):
                continue
            if sid not in by_source:
                if len(papers) >= 100:
                    continue
                by_source[sid] = _paper(source, round_number)
                papers.append(by_source[sid])
            paper = by_source[sid]
            paper["cards"].append(cid)
            paper["full_text"] |= card.get("full_text") is True
            if not paper["summary"]:
                paper["summary"] = text(card.get("mechanism"))
            self.links[cid] = ("paper", sid)

    def citations(self, proposal: dict, carried: bool) -> list[dict]:
        uses: dict[str, dict[str, None]] = {}
        unresolved = set()
        for evidence in rows(proposal.get("evidence"))[:24]:
            cid = key(evidence.get("id"))
            if not cid:
                continue
            if carried or proposal.get("carried_from") or evidence.get("carried_reference"):
                unresolved.add(cid)
            explanation = text(evidence.get("how_used"), 360)
            uses.setdefault(cid, {})[explanation] = None
        citations = []
        for cid, descriptions in uses.items():
            link = None if cid in unresolved else self.links.get(cid)
            kind, source = link or ("unresolved", "")
            use = "\n".join(filter(None, descriptions))[:720]
            citations.append({"id": cid, "kind": kind, "source": source, "use": use})
        return citations
