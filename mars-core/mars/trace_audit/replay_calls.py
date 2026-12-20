"""Credit only corroborated, exclusive Step 1 calls to saved proposals in the same round."""

import json
from collections import Counter, defaultdict

from .replay_context import prediction_input
from .replay_fields import key, model_reply, obj, rows


def _canonical(value):
    try:
        return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    except (ValueError, RecursionError):
        return None


def _equal(a, b):
    value = _canonical(a)
    return value is not None and value == _canonical(b)


def _subset(sub, data):
    return bool(sub) and sub.keys() <= data.keys() and _equal(sub, {k: data[k] for k in sub})


def _matches(tag, answer, pid, proposal, draft, turns):
    if answer.get("proposal_id", pid) != pid or answer.get("id", pid) != pid:
        return False
    if tag == "step1.predict":
        return bool(proposal and _equal(answer, proposal))
    if tag == "step1.propose":
        fields = ("id", "title", "changes", "implementation_spec", "evidence")
        return (
            answer.get("id") == draft.get("id") == pid
            and bool(answer.get("changes"))
            and all(_equal(answer.get(k), draft.get(k)) for k in fields)
        )
    if tag.startswith("step1.critique."):
        if answer.get("proposal_id") != pid or not (
            rows(answer.get("issues")) or key(answer.get("verdict")) or answer.get("strengths")
        ):
            return False
        return any(
            q.get("role") == tag.split(".")[-1] and q.get("status") != "skipped" and _subset(answer, q)
            for t in turns
            if obj(t.get("proposal_before")).get("id", pid) == pid
            for q in rows(t.get("critiques"))
        )
    if tag in ("step1.revise", "step1.revise.replace"):
        fields = obj(answer.get("fields"))
        if not rows(answer.get("rebuttals")) or not fields:
            return False
        for t in turns:
            if t.get("revision_status") == "unrevised" or obj(t.get("proposal_before")).get("id", pid) != pid:
                continue
            target = obj(t.get("proposal_after"))
            if (
                target.get("id", pid) == pid
                and _equal(t.get("rebuttals"), answer["rebuttals"])
                and _subset(fields, target)
            ):
                return True
    return False


def _versions(reader, records):
    versions = {}
    for record in records:
        plan = obj(record["proposal"]) if "proposal" in record else record
        pid = key(plan.get("id"))
        if not pid:
            continue
        if pid in versions:
            reader.warnings.add("同轮提案编号重复，已跳过归属")
            versions[pid] = None
        else:
            versions[pid] = plan, record
    return versions


def _plans(reader, folder):
    drafts = _versions(reader, reader.collection(folder / "proposals.json"))
    # Judging may further revise the plan. Critiques and rebuttals refer to the debate version.
    debate = _versions(reader, reader.collection(folder / "debate.json"))
    judged = _versions(reader, reader.collection(folder / "judged_proposals.json"))
    critiques = reader.collection(folder / "critiques.json")
    for pid in dict.fromkeys([*drafts, *debate, *judged]):
        if any(versions.get(pid, ()) is None for versions in (drafts, debate, judged)):
            continue
        draft, _ = drafts.get(pid, ({}, {}))
        proposal, judgment = judged.get(pid, debate.get(pid, ({}, {})))
        final, review = debate.get(pid, (proposal, judgment))
        original = obj(review.get("original"))
        if original.get("id", pid) != pid:
            continue
        turns = rows(review.get("debate_rounds")) or [
            {
                "critiques": rows(review.get("critiques")) or [c for c in critiques if c.get("proposal_id") == pid],
                "rebuttals": review.get("rebuttals"),
            }
        ]
        for index, turn in enumerate(turns):
            turn["proposal_after"] = turns[index + 1].get("proposal_before") if index + 1 < len(turns) else final
        yield pid, proposal, original or draft or final, turns


class Calls:
    """Index verified replies once, before slicing the timeline or computing totals."""

    def __init__(self):
        self.pending = defaultdict(list)

    def observe(self, reader, row, action, call):
        tag = row["tag"]
        if not row.get("usage_verified") or row["status"] != "completed" or row.get("round") is None:
            return
        if tag not in ("step1.propose", "step1.revise", "step1.revise.replace", "step1.predict") and not tag.startswith(
            "step1.critique."
        ):
            return
        answer = model_reply(call.get("output"))
        if tag == "step1.predict":
            answer = prediction_input(reader, action, answer)
        if answer and (signature := _canonical(answer)):
            self.pending[row["round"]].append((row, answer, signature))

    def _assign(self, reader, folder, n):
        plans = list(_plans(reader, folder))
        matches = defaultdict(list)
        for row, answer, signature in self.pending[n]:
            owners = [
                pid
                for pid, proposal, draft, turns in plans
                if _matches(row["tag"], answer, pid, proposal, draft, turns)
            ]
            if len(owners) == 1:
                matches[owners[0], row["tag"], signature].append(row)
        # An identical reply from multiple retries cannot prove which request supplied it.
        for (pid, _, _), candidates in matches.items():
            if len(candidates) == 1:
                candidates[0]["proposal"] = pid

    def scope(self, reader, items, proposal, round):
        if self.pending:
            folders = reader.dirs("step1", r"r\d{1,6}")
            counts = Counter(int(folder.name[1:]) for folder in folders)
            for folder in folders:
                n = int(folder.name[1:])
                if counts[n] != 1:
                    reader.warnings.add("研究轮次目录重复，已跳过归属")
                elif n in self.pending:
                    self._assign(reader, folder, n)
        return [
            item
            for item in items
            if (proposal is None or item.get("proposal") == proposal) and (round is None or item.get("round") == round)
        ]
