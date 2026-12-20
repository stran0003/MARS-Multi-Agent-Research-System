"""Reconstruct a read-only, bounded timeline of model calls and other run activities."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from .accounting import accounting, count, ratio, sources
from .events import classify, clean, final_answer, record
from .reader import Reader
from .replay_calls import Calls
from .replay_context import IDENTITY, ModelLog, activity_ref, compatible
from .replay_context import USAGE as TOKEN_FIELDS
from .replay_fields import ident, number, obj, private_message, rows
from .replay_fields import key as valid_key
from .tool_links import connect

HUMAN = {
    "contract": ("研究约定", "Research contract"),
    "proposals": ("路线审批", "Proposal review"),
    "conclusion": ("结论确认", "Conclusion review"),
    "verify": ("复核确认", "Verification review"),
    "gate": ("人工把关", "Human review"),
    "paused": ("暂停确认", "Pause review"),
}


def _additional(reader, gates):
    # An approval and its native gate receipt describe one decision.
    seen = set()
    for index, (key, entry) in enumerate(obj(reader.load("approvals.json")).items()):
        action = obj(entry)
        answer = action.get("answer", action.get("response"))
        kind = ident(action.get("kind") or key)
        if answer is None or kind not in HUMAN:
            continue
        if receipt := valid_key(obj(answer).get("_gate_record_id")):
            seen.add(receipt)
        approved = obj(answer).get("approve", answer)
        row = record(
            {
                "started": action.get("created", action.get("answered")),
                "finished": action.get("answered"),
                "status": "completed",
            },
            "human",
            f"human-{kind}-{index}",
            None,
            "human." + kind,
        )
        contract = obj(obj(action.get("payload")).get("contract"))
        row.update(
            title=HUMAN[kind][0],
            title_en=HUMAN[kind][1],
            input=clean(contract.get("objective")) or clean(contract.get("title")),
            output=("已确认" if approved else "未确认")
            if type(approved) is bool
            else ident(obj(answer).get("decision")),
        )
        yield row
    for index, event in gates:
        if valid_key(event.get("gate_record_id") or event.get("id")) in seen:
            continue
        gate = ident(event.get("gate"))
        row = record(
            {
                "started": event.get("timestamp"),
                "ts": event.get("ts"),
                "status": "failed" if event.get("accepted") is False else "completed",
            },
            "human",
            f"gate-{index}",
            index,
            "gate." + gate,
        )
        row.update(title=HUMAN["gate"][0], title_en=HUMAN["gate"][1], input=gate, output=ident(event.get("decision")))
        yield row
    for folder in reader.dirs("step1", r"r\d+"):
        for n, line in enumerate(rows(reader.load(folder.relative_to(reader.root) / "research_log.json"))):
            reuse, calls = count(line.get("reused")), count(line.get("external_queries"))
            if reuse is not None:
                item = record({"round": folder.name}, "skip", f"reuse-{folder.name}-{n}", None, "step1.research.reuse")
                item.update(
                    title="文献检索记录",
                    title_en="Literature search",
                    output=f"复用 {reuse} 张证据卡" + (f" · 外部查询 {calls} 次" if calls is not None else ""),
                )
                yield item


def _model(reader, logs, calls, row, action, conflict):
    if row["status"] == "running":
        row["finished"] = None
        return
    linked = row["event_index"] is None
    if linked:
        call, ref, valid = action, activity_ref(action, reader.root.name), True
    else:
        call, ref, valid = logs.consume(action, row)
    if conflict or not valid:
        ref, call = "", {}
        row["input"] = row["output"] = ""
    if private_message(action.get("output")) or private_message(call.get("output")):
        reader.warnings.add("已忽略非助手角色的消息")
        row["output"] = ""
        call = {}
        valid = False
    # The native Action finishes normally even if the provider fell back to another role.
    requested = valid_key(call.get("requested_role"))
    status = call.get("status", "completed")
    if (
        call.get("ok") is True
        and status == "degraded_completed"
        and requested
        and row["role"]
        and requested != row["role"]
        and row["status"] == "completed"
    ):
        row.update(degraded=True, requested_role=requested)
    elif (
        call.get("ok") is True
        and (status != "completed" or row["status"] in ("failed", "interrupted"))
        or call.get("ok") is False
        and row["status"] == "completed"
    ):
        reader.warnings.add("请求状态冲突，已跳过归属")
        valid = False
    if valid and not row["output"]:
        row["output"] = final_answer(call.get("output"))
    for field in TOKEN_FIELDS:
        row[field] = count(action.get(field, call.get(field)))
    if action.get("cached_tokens", call.get("cached_tokens")) is not None and (
        row["cached_tokens"] is None or row["input_tokens"] is None or row["cached_tokens"] > row["input_tokens"]
    ):
        reader.warnings.add("缓存命中数超出输入量或无法验证，已忽略")
        row["cached_tokens"] = None
        valid = False
    profile = logs.profiles.get((row["model"], row["role"]), {})
    row.update(
        accounting(
            reader,
            action if valid and not conflict else {},
            ref,
            profile,
            call,
            eligible=valid and not conflict and not linked and not row.get("link_estimated"),
        )
    )
    row["window_ratio"] = ratio(row["input_tokens"], row["window_tokens"])
    if not linked and valid and not conflict and not row.get("link_estimated"):
        calls.observe(reader, row, action, call)


def read_trace(run: Path, *, proposal: str | None = None, round: int | None = None) -> dict:
    """Read a run in place. Join before filtering to retain event indices and first-use semantics."""
    reader = Reader(run)
    logs, calls = ModelLog(reader), Calls()
    active, gates = {}, []
    for index, event in reader.log():
        if event.get("stage") == "gate" and event.get("actor") == "human":
            gates.append((index, event))
        aid = valid_key(event.get("activity_id"))
        if event.get("stage") == "activity" and re.fullmatch(r"activity-[\w-]{1,80}", aid):
            active[aid] = (index, event)
    items, records = [], []

    def append(key, index, action, conflict=False):
        tag = ident(action.get("tag"))
        tool = ident(obj(action.get("output")).get("toolName")) or ident(action.get("tool_name"))
        if not tool and tag.startswith(("tool.", "step2.tool.")):
            tool = tag.split("tool.", 1)[1]
        kind = classify(action, tag, tool)
        if not kind:
            return
        row = record(action, kind, key, index, tag or tool, tool)
        if kind == "model":
            if index is None:
                row["status"] = "completed" if action.get("ok") else "failed"
            _model(reader, logs, calls, row, action, conflict)
        items.append(row)
        if index is not None and not conflict and kind in ("tool", "model", "skill"):
            records.append((row, action))

    pending = []
    for aid, (index, event) in active.items():
        detail = obj(reader.load("activity/" + aid + ".json"))
        if detail.get("activity_id", aid) != aid:
            reader.warnings.add("活动详情标识不一致，已跳过")
            detail = {}
        conflict = not compatible(event, detail, IDENTITY + TOKEN_FIELDS + ("status",))
        if conflict:
            reader.warnings.add("事件与活动详情冲突，已跳过上下文关联")
        action = {**detail, **event}
        logs.register(action)
        pending.append((aid, index, action, conflict))
    for aid, index, action, conflict in pending:
        append(aid, index, action, conflict=conflict)
    for i, call in enumerate(logs.remaining.values()):
        append(f"log-{i}", None, call)
    connect(sorted(records, key=lambda pair: pair[0]["event_index"]), active)
    items.extend(_additional(reader, gates))
    items.sort(key=lambda row: (row["ts"] is None, row["ts"] or 0))
    items = calls.scope(reader, items, proposal, round)
    return _report(reader, items, scoped=proposal is not None or round is not None)


def _report(reader, items, *, scoped):
    models = [x for x in items if x["kind"] == "model"]
    skills = [x for x in items if x["kind"] == "skill"]
    groups = Counter(x["kind"] for x in items)
    totals = Counter()
    for x in models:
        totals.update({part["kind"]: part["tokens"] for part in x["sources"]})
    windows = {row["window_tokens"] for row in models}
    budget = {} if scoped else obj(reader.load("budget_status.json"))
    limits, used = obj(budget.get("limits")), obj(budget.get("used"))
    sums = {k: sum(row[k] or 0 for row in models) for k in TOKEN_FIELDS}
    total = sums["input_tokens"] + sums["output_tokens"]
    snapshot, cap = count(used.get("tokens")), count(limits.get("tokens"))
    if snapshot is not None and total != snapshot:
        reader.warnings.add(f"预算快照 {snapshot} 与逐调用合计 {total} 不一致，分别显示")
    if any(row[k] is None for row in models for k in ("input_tokens", "output_tokens")):
        reader.warnings.add("部分调用缺少用量，汇总仅包含有记录的 token")
    hours, limit = number(used.get("hours")), number(limits.get("hours"))
    overlaps = [m["overlap"] for m in models if m.get("overlap")]
    summary = dict(
        duplicate_calls=sum(bool(row.get("overlap") or obj(row.get("packing")).get("duplicates")) for row in models),
        duplicate_chars=sum(_duplicate_total(row, "duplicate_chars") for row in models),
        duplicate_bytes=sum(_duplicate_total(row, "duplicate_bytes") for row in models),
        reducible_bytes=sum(m["saved_bytes"] for m in overlaps),
        peak_window_ratio=max((row["window_ratio"] for row in models if row["window_ratio"] is not None), default=None),
        reducible_chars=sum(m["saved_chars"] for m in overlaps),
        total=len(items),
        models=len(models),
        tools=groups["tool"],
        skills=len(skills),
        evals=groups["eval"],
        checks=groups["check"],
        human=groups["human"],
        skips=groups["skip"],
        tool_failures=sum(x["kind"] == "tool" and x["status"] == "failed" for x in items),
        **sums,
        total_tokens=total,
        snapshot_tokens=snapshot,
        context_tokens=sum(totals.values()),
        budget_tokens=cap,
        budget_used=snapshot,
        budget_ratio=ratio(snapshot, cap),
        hours_limit=limit,
        hours_used=hours,
        hours_ratio=ratio(hours, limit),
        window_tokens=next(iter(windows)) if len(windows) == 1 else None,
    )
    return {
        "run": ident(reader.root.name),
        "items": items,
        "summary": summary,
        "sources": sources(totals),
        "skills": skills,
        "warnings": sorted(reader.warnings),
    }


def _duplicate_total(row, field):
    # A prediction may also appear in the general exact-material scan. Count that copy only once.
    packing = obj(row.get("packing"))
    overlap = row.get("overlap")
    total = packing.get(field, 0)
    if overlap and not any(
        all(item[key] == overlap[key] for key in ("source_message", "duplicate_message", "duplicate_chars"))
        for item in packing.get("duplicates", ())
    ):
        total += overlap[field]
    return total
