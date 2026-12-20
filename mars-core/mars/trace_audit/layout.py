"""Measure message text and exact material spans without exposing inputs or paths."""

from collections import Counter

PREFIX = "只预测当前一个方案，差值按主指标方向取越大越差；分位数按 10/50/90%。\n"
HISTORY = "\n历史成功率："
SCHEMA = "只输出一个 JSON 对象，不要输出其他文字。思考与字段表述保持简洁，优先完成所有必填字段。JSON 必须符合下面的 JSON Schema：\n"
PROBS = ("start_probability", "screen_probability", "target_probability")
STAGES = {"system": "system", "user": "prompt", "assistant": "answer", "tool": "tool"}


CATEGORIES = frozenset(
    {
        "contract",
        "frontier",
        "parent_card",
        "user_note",
        "gate_feedback",
        "family_history",
        "failed_attempt",
        "insight",
        "pending_insight",
        "skill",
        "project_material",
        "literature",
        "current_evidence",
        "negative_index",
        "evidence_table",
        "memory_library_core",
        "memory_library_stage",
        "memory_library_card",
    }
)


def material_spans(text, entries):
    """Read the exact rendered sequence. Keep neither IDs, labels, paths nor payloads."""
    if (
        not isinstance(entries, list)
        or not 1 < len(entries) <= 100
        or not all(isinstance(entry, dict) for entry in entries)
        or entries[0].get("id") != "current_call"
    ):
        return []
    spans = []
    offset = 0
    for entry in entries[1:]:
        key, body, source = (entry.get(k) for k in ("id", "content", "source"))
        tokens = entry.get("tokens")
        precision = entry.get("precision")
        if not (
            all(isinstance(v, str) for v in (key, body, source))
            and key
            and body
            and type(tokens) is int
            and tokens >= 0
            and precision in ("full", "card", "summary", "index")
        ):
            return []
        end = text.find("\n", offset) + 1
        if end <= offset or not text.startswith("[", offset) or not text[offset:end].endswith(" " + key + "]\n"):
            return []
        rendered = body + "\n路径: " + source + "\n"
        if not text.startswith(rendered, end):
            return []
        size = end - offset + len(rendered)
        offset += size
        kind = entry.get("kind")
        if key.startswith("memory:"):
            kind = "memory"
        elif not isinstance(kind, str) or kind not in CATEGORIES:
            kind = "other"
        spans.append({"kind": kind, "chars": size, "body_chars": len(body), "precision": precision, "tokens": tokens})
    return spans if offset == len(text) else []


def message_layout(messages, entries):
    if not isinstance(messages, list) or not 1 <= len(messages) <= 200:
        return None
    segments = []
    roles = Counter()
    texts = []
    materials = []
    for index, m in enumerate(messages):
        if not isinstance(m, dict) or not isinstance(m.get("role"), str) or m["role"] not in STAGES:
            return None
        role = m["role"]
        text = m.get("content")
        tools = m.get("tool_calls") or []
        if text is None and role == "assistant" and tools:
            text = ""
        if not isinstance(text, str) or not isinstance(tools, list):
            return None
        purpose = STAGES[role]
        if role == "user":
            if text.startswith(SCHEMA):
                purpose = "schema"
            elif text.startswith(PREFIX):
                purpose = "prediction"
            elif index == 0:
                materials = material_spans(text, entries)
                if materials:
                    purpose = "evidence"
        elif role == "assistant" and tools:
            purpose = "action"
        texts.append(text)
        roles[role] += len(text)
        segments.append(
            {"role": role, "chars": len(text), "bytes": len(text.encode()), "tools": len(tools), "purpose": purpose}
        )
    copies = list(_duplicates(texts, segments, entries, materials))
    return {
        "chars": sum(roles.values()),
        "bytes": sum(m["bytes"] for m in segments),
        "roles": dict(roles),
        "messages": segments,
        "materials": materials,
        "duplicates": copies,
        "duplicate_chars": sum(d["duplicate_chars"] for d in copies),
        "duplicate_bytes": sum(d["duplicate_bytes"] for d in copies),
    }


def _duplicates(texts, segments, entries, materials):
    """Compare exact rendered blocks, ignoring repeated protocol/tool acknowledgements."""

    def copy(kind, body, first, next_, source=None, duplicate=None):
        return {
            "kind": kind,
            "source_message": first,
            "duplicate_message": next_,
            "source_material": source,
            "duplicate_material": duplicate,
            "duplicate_chars": len(body),
            "duplicate_bytes": len(body.encode()),
        }

    bodies = {}
    for index, span in enumerate(materials, 1):
        body = entries[index]["content"]
        first = bodies.setdefault(body, index)
        if first != index:
            yield copy(span["kind"], body, 1, 1, first, index)

    # Count an identical message only once, even if it contains several source blocks.
    seen = {}
    ordered = sorted(bodies, key=len, reverse=True)
    for position, (text, segment) in enumerate(zip(texts, segments), 1):
        role = segment["role"]
        if role not in ("user", "system") or not text.strip():
            continue
        first = seen.setdefault((role, text), position)
        if first != position:
            yield copy("message", text, first, position)
        elif position > 1 and role == "user":
            # A source can include another source. Attribute overlapping spans to the longer one.
            covered = []
            for body in ordered:
                start = text.find(body)
                if start < 0 or (len(body) < 48 and body != text):
                    continue
                end = start + len(body)
                if any(start < right and end > left for left, right in covered):
                    continue
                covered.append((start, end))
                source = bodies[body]
                yield copy(materials[source - 1]["kind"], body, 1, position, source)
