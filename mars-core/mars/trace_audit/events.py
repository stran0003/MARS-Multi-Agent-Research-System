"""Project activities into bounded display fields without publishing full model or tool payloads."""

import re
from datetime import datetime

from .accounting import count
from .replay_fields import ident, metrics, model_name, model_reply, number, obj, private_message, rows, text, unpack

BLOCKED = re.compile(
    r"(?i)(?:<[/!]?\w|system(?:\s+(?:prompt|message)|\s*:)|developer\s*:|reasoning[_ -]?content|"
    r"chain.of.thought|系统(?:消息|提示)|思维链|隐藏推理|(?:^|\s)[.~]\.?[/\\]|[/\\][\w-]+[/\\]|"
    r"(?<!\w)[\w.-]+[/\\][\w.-]+|(?:token|key)\s*[=:]|(?:https?|file)://|[A-Za-z0-9+_=]{56,})"
)
OUTPUT_FIELDS = (
    "title",
    "verdict",
    "decision",
    "comment",
    "baseline_understanding",
    "summary",
    "mechanism_assessment",
    "expected_observation",
    "failure_mode",
    "reason",
    "one_sentence",
    "message",
    "answer",
    "passed",
    "ok",
    "params",
    "target_probability",
)


def clean(value, size=300):
    if not isinstance(value, str) or BLOCKED.search(value[:4096]):
        return ""
    return text(value, size)


def final_answer(value):
    """Only final answer fields, never free-form nested structures or private message roles."""
    if private_message(value):
        return ""
    data = model_reply(value)
    if not data:
        if not isinstance(value, str) or any(c in value for c in "{}[]"):
            return ""
        return clean(value, 440)
    bits = []
    if all(
        number(data.get(f)) is not None and 0 <= data[f] <= 1
        for f in ("start_probability", "screen_probability", "target_probability")
    ):
        return " · ".join(
            f"{label} {data[field] * 100:g}%"
            for field, label in (
                ("start_probability", "启动概率"),
                ("screen_probability", "过筛概率"),
                ("target_probability", "达标概率"),
            )
        )
    for note in rows(data.get("issues"))[:3]:
        if s := clean(note.get("issue"), 160):
            bits.append(s)
    for name in OUTPUT_FIELDS:
        v = data.get(name)
        if type(v) is bool or number(v) is not None:
            bits.append(f"{name}={v}")
        elif s := clean(v, 240):
            bits.append(
                {"revise": "建议修订", "reject": "建议淘汰", "accept": "建议采纳"}.get(s, s) if name == "verdict" else s
            )
    for note in rows(data.get("rebuttals"))[:2]:
        if s := clean(note.get("response"), 160):
            bits.append(s)
    if not bits:
        for item in data.get("bottlenecks", [])[:3] if isinstance(data.get("bottlenecks"), list) else []:
            if line := clean(item, 180):
                bits.append(line)
    if data.get("role") == "assistant" and (s := clean(data.get("content"))):
        bits.append(s)
    for call in rows(data.get("tool_calls")):
        if name := ident(obj(call.get("function")).get("name")):
            bits.append(name)
    for entry in rows(data.get("scores")):
        key = ident(entry.get("id") or entry.get("proposal_id"))
        score = number(entry.get("score"))
        if key and score is not None:
            bits.append(f"{key}={score}")
        elif key:
            axes = {
                "innovation": "创新",
                "evidence": "证据",
                "constraints_feasible": "约束",
                "mechanism_clarity": "机理",
                "history_distinct": "差异",
            }
            scores = [f"{label} {entry[k]}" for k, label in axes.items() if number(entry.get(k)) is not None]
            if scores:
                bits.append(f"{key} " + " / ".join(scores))
    return " · ".join(bits)[:600]


def describe(kind, action, tag, tool):
    inp = obj(action.get("inputs"))
    out = action.get("output")
    title = clean(obj(action.get("label")).get("zh"), 90) or tool or tag
    source = clean(action.get("purpose")) or clean(inp.get("description"))
    answer = ""
    if kind == "model":
        answer = final_answer(out)
    elif kind in ("eval", "check"):
        if kind == "eval":
            data, steps, seed = ident(inp.get("dataset")), count(inp.get("steps")), count(inp.get("seed"))
            source = " · ".join(
                filter(
                    None,
                    [
                        data,
                        f"{steps} 步" if steps is not None else "",
                        f"种子 {seed}" if seed is not None else "",
                    ],
                )
            )
        else:
            source = ident(inp.get("check")) or ident(inp.get("stage"))
        raw = obj(out).get("stdout")
        report = unpack(raw.strip().splitlines()[-1]) if isinstance(raw, str) and raw.strip() else obj(out)
        answer = " · ".join(f"{k}={v:.7g}" for k, v in metrics(report.get("metrics")).items()) or final_answer(report)
    elif kind in ("tool", "skill"):
        source = source or ident(inp.get("name")) or ident(inp.get("kind")) or ident(inp.get("layer")) or tool
        if tool != "Edit":
            answer = final_answer(obj(out))
    elif kind == "skip":
        answer = clean(action.get("message"))
    return title, source, answer


def classify(action, tag, tool):
    inp = obj(action.get("inputs"))
    if tag == "skill" or tag.startswith(("skill.", "tool.skill.")) or tool.lower() == "skill":
        return "skill"
    if tag == "step1.research.local":
        return "skip"
    if tag == "step2.checks" or inp.get("kind") == "check":
        return "check"
    if inp.get("kind") == "evaluate" or tag in (
        "step2.screen",
        "step2.verify",
        "step2.confirm",
        "step2.prequick",
    ):
        return "eval"
    if tool or tag.startswith(("tool.", "step2.tool.", "step1.sources", "step1.fetch")):
        return "tool"
    if action.get("model") and (
        action.get("input_tokens") is not None
        or "messages" in inp
        or action.get("status") in ("running", "failed")
        or "prompt" in action
        or "ok" in action
    ):
        return "model"
    return ""


def timestamp(value):
    """Activity clocks are epoch seconds. Legacy events may only have a local ISO timestamp."""
    if isinstance(value, str) and len(value) <= 40:
        try:
            return datetime.fromisoformat(value).timestamp()
        except (ValueError, OverflowError, OSError):
            return None
    return number(value)


def round_number(value):
    match = re.fullmatch(r"r?(\d{1,6})", value) if isinstance(value, str) else None
    return int(match[1]) if match else count(value)


def record(action, kind, key, index, tag, tool=""):
    status = ident(action.get("status")) or "recorded"
    start, end = timestamp(action.get("started")), timestamp(action.get("finished"))
    duration = None if status == "running" else number(action.get("seconds"))
    if duration is None and start is not None and end is not None and end >= start and status != "running":
        duration = end - start
    title, inp, out = describe(kind, action, tag, tool)
    row = {
        "id": key,
        "kind": kind,
        "event_index": index,
        "tag": tag,
        "title": title,
        "title_en": clean(obj(action.get("label")).get("en"), 90) or tool or tag,
        "round": round_number(action.get("round")),
        "role": ident(action.get("role")),
        "model": model_name(action.get("model")),
        "status": status,
        "duration_s": duration,
        "ts": start if start is not None else timestamp(action.get("ts")),
        "finished": end,
        "input": inp,
        "output": out if status != "running" else "",
        "tool": tool,
        "sources": [],
        "input_tokens": None,
        "output_tokens": None,
        "cached_tokens": None,
        "window_tokens": None,
        "window_ratio": None,
        "context_tokens": None,
        "context_estimated": False,
        "budget_tokens": None,
        "budget_ratio": None,
        "dropped": None,
    }

    if tool == "Edit":
        inputs = obj(action.get("inputs"))
        for field, argument in (("edit_before_chars", "old_string"), ("edit_after_chars", "new_string")):
            if isinstance(inputs.get(argument), str):
                row[field] = len(inputs[argument])
    return row
