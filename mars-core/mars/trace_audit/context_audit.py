"""Numeric message layout and verifiable proposal references. Never export message text."""

import json
import re

from .layout import HISTORY, PREFIX, PROBS, SCHEMA, material_spans, message_layout


def audit_context(manifest: dict) -> dict:
    """Measure a context manifest without reading files, including potential prediction savings."""
    if not isinstance(manifest, dict):
        return {"packing": None, "overlap": None}
    try:
        packing = message_layout(manifest.get("messages"), manifest.get("entries"))
        pair = forecast_copy(manifest) if packing else None
        return {"packing": packing, "overlap": pair[1] if pair else None}
    except UnicodeError:
        return {"packing": None, "overlap": None}


def compact_prediction(prompt, entries):
    """Return a new candidate request and aggregate counts. Keep ambiguous cases as-is.

    A single full JSON proposal must occur exactly twice in separate user messages.
    The first keeps the evidence. Only the copy between MARS's fixed instruction
    and its history line in the second message may become a reference.
    """
    if not isinstance(prompt, list) or not all(
        isinstance(m, dict) and isinstance(m.get("content"), str) for m in prompt
    ):
        return prompt, None
    if not isinstance(entries, list) or len(entries) > 100 or not all(isinstance(e, dict) for e in entries):
        return prompt, None
    if sum(str(e.get("id")).startswith(("predict:", "judge:")) for e in entries) != 1:
        return prompt, None
    targets = [
        e
        for e in entries
        if isinstance(e, dict)
        and e.get("kind") == "current_evidence"
        and e.get("precision") == "full"
        and re.fullmatch(r"predict:P[0-9]{2,6}", str(e.get("id", "")))
    ]
    if len(targets) != 1:
        return prompt, None
    entry = targets[0]
    proposal = entry["id"].split(":")[1]
    raw = entry.get("content")
    if not isinstance(raw, str) or not 48 <= len(raw) <= 200000:
        return prompt, None
    try:
        value = json.loads(raw, object_pairs_hook=unique_fields)
        json.dumps(value, allow_nan=False)
    except (ValueError, RecursionError):
        return prompt, None
    if not isinstance(value, dict) or value.get("id") != proposal:
        return prompt, None
    matches = [i for i, m in enumerate(prompt) if raw in m["content"]]
    if len(matches) != 2 or any(
        prompt[i].get("role") != "user" or prompt[i]["content"].count(raw) != 1 for i in matches
    ):
        return prompt, None
    position = matches[1]
    source = prompt[position]
    left, _, right = source["content"].partition(raw)
    if not (left.startswith("只预测当前一个方案") and left.endswith("\n") and right.startswith("\n历史成功率：")):
        return prompt, None
    reference = f"当前方案见上方 {proposal} 的完整提案。"
    if any(reference in m["content"] for m in prompt) or left.count("\n") != 1:
        return prompt, None
    reduced = list(prompt)
    reduced[position] = {**source, "content": left + reference + right}
    before = sum(len(m["content"]) for m in prompt)
    after = sum(len(m["content"]) for m in reduced)
    return reduced, {
        "proposal": proposal,
        "before_bytes": sum(len(m["content"].encode()) for m in prompt),
        "after_bytes": sum(len(m["content"].encode()) for m in reduced),
        "duplicate_bytes": len(raw.encode()),
        "saved_bytes": len(raw.encode()) - len(reference.encode()),
        "before_chars": before,
        "after_chars": after,
        "duplicate_chars": len(raw),
        "saved_chars": before - after,
        "copies_before": 2,
        "copies_after": 1,
        "source_message": matches[0] + 1,
        "duplicate_message": position + 1,
    }


def unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("重复字段")
    return result


def _history(text):
    # Native forecast prints a Python dict of three smoothed rates, in a fixed order.
    match = re.fullmatch(
        r"\{" + ", ".join("'" + key + "': " + r"([01]\.[0-9]{1,20}(?:e-[0-9]{1,3})?)" for key in PROBS) + r"\}",
        text,
    )
    return match is not None and all(0 <= float(rate) <= 1 for rate in match.groups())


def forecast_copy(manifest):
    """Recognize a single exact API 16 forecast, including the rendered mandatory entry."""
    if (
        not isinstance(manifest, dict)
        or manifest.get("tag") != "step1.predict"
        or manifest.get("role") not in ("strong", "fast")
    ):
        return None
    messages = manifest.get("messages")
    if (
        not isinstance(messages, list)
        or len(messages) != 3
        or not all(
            isinstance(m, dict)
            and set(m) == {"role", "content"}
            and m["role"] == "user"
            and isinstance(m["content"], str)
            for m in messages
        )
    ):
        return None
    entries = manifest.get("entries")
    reduced, counts = compact_prediction(messages, entries)
    if (
        not counts
        or counts["source_message"] != 1
        or counts["duplicate_message"] != 2
        or not material_spans(messages[0]["content"], entries)
    ):
        return None
    discarded = manifest.get("dropped", [])
    if not isinstance(discarded, list) or any(
        not isinstance(e, dict) or str(e.get("id")).startswith(("predict:", "judge:")) for e in discarded
    ):
        return None
    pid = counts["proposal"]
    entry = next(e for e in entries if e.get("id") == "predict:" + pid)
    raw = entry["content"]
    if entry.get("priority") != "must" or entry.get("original_chars") != len(raw) or entry.get("source") != "":
        return None
    evidence, instruction, schema = [m["content"] for m in messages]
    header = f"[current_evidence predict:{pid}]\n"
    if evidence.count(header) != 1 or header + raw + "\n路径: \n" not in evidence:
        return None
    start = PREFIX + raw + HISTORY
    if not instruction.startswith(start) or not _history(instruction[len(start) :]) or not schema.startswith(SCHEMA):
        return None
    try:
        model = json.loads(schema[len(SCHEMA) :], object_pairs_hook=unique_fields)
        if (
            not isinstance(model, dict)
            or model.get("title") != "Prediction"
            or not isinstance(model.get("properties"), dict)
            or not all(k in model["properties"] for k in (*PROBS, "delta_quantiles"))
        ):
            return None
    except (ValueError, RecursionError):
        return None
    return reduced, counts


def _portable_estimate(message):
    """API 16 offline byte-floor estimate, independent of worker imports or cached tokenizers."""
    text = json.dumps(message, sort_keys=True, ensure_ascii=False)
    size = len(text.encode("utf8"))
    if size > 65536:
        return size
    pieces = re.finditer(r"[A-Za-z0-9_]+|[^\s]", text)
    return max((size + 2) // 3, sum((len(m[0].encode("utf8")) + 1) // 2 for m in pieces))


def revised_manifest(original, pair):
    """Keep selection identical. Only the instruction affects the reserved estimate."""
    messages, counts = pair
    before = _portable_estimate(original["messages"][1])
    delta = before - _portable_estimate(messages[1])
    # The two user messages each have a 16-token allowance, plus 32 for the request.
    minimum = before + _portable_estimate(messages[2]) + 64
    entries = original["entries"]
    first = entries[0]
    reserve = original.get("reserved_tokens")
    total = original.get("tokens")
    budget = original.get("budget")
    if not (
        all(type(v) is int and v > 0 for v in (delta, reserve, total, budget))
        and delta < minimum < reserve <= total <= budget
        and "atlas_reference" not in original
        and original.get("accounting") == "local_token_estimate_with_utf8_floor"
        and first.get("id") == "current_call"
        and first.get("source") == "step1.predict"
        and first.get("tokens") == reserve
        and first.get("precision") == "full"
        and first.get("original_chars") == sum(len(m["content"]) for m in original["messages"][1:])
        and all(type(e.get("tokens")) is int and e["tokens"] >= 0 for e in entries)
        and len({e.get("id") for e in entries if isinstance(e.get("id"), str)}) == len(entries)
        and sum(e["tokens"] for e in entries) == total
    ):
        return None
    amount = reserve - delta
    current = dict(first, tokens=amount, original_chars=first["original_chars"] - counts["saved_chars"])
    return dict(
        original,
        messages=messages,
        entries=[current, *entries[1:]],
        reserved_tokens=amount,
        tokens=total - delta,
        # Keep API 16 receipts replayable. UTF-8 sizes are derived when reading the original.
        atlas_reference=dict(version=1, **{k: v for k, v in counts.items() if not k.endswith("_bytes")}),
    )


def reference_proof(reader, ref, manifest):
    """Replay only a matching local pair. Never follow a path supplied in a manifest."""
    match = re.fullmatch(r"context/atlas-([0-9a-f]{32}\.json)", ref)
    if not match or "atlas_reference" not in manifest:
        return None
    original = reader.load("context/" + match[1])
    try:
        pair = forecast_copy(original)
        if pair and type(manifest.get("tokens")) is int:
            expected = revised_manifest(original, pair)
            if expected and expected == manifest:
                return pair[1]
    except (TypeError, ValueError, KeyError, RecursionError, OverflowError):
        pass
    return None
