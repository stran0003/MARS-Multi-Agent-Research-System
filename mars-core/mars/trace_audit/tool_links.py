"""Recover trace links from matching native records without exporting their private payloads."""

import json
from collections import defaultdict

from .context_audit import unique_fields
from .replay_fields import ident, obj, private_message, rows, unpack


def _key(value):
    if isinstance(value, str) and 0 < len(value) <= 256:
        return value
    return ""


def _call_id(action):
    output = obj(action.get("output"))
    return _key(output.get("toolCallId") or action.get("tool_call_id"))


def _memory_key(args):
    layer, item = _key(args.get("layer")), _key(args.get("id"))
    return (layer, item) if layer and item else None


def _link(tool, model, role, reverse):
    for row, peer, kind in ((tool, model, role), (model, tool, reverse)):
        row.setdefault("relations", []).append({"kind": kind, "event_index": peer["event_index"]})


def _option_failure(row, inputs, content):
    """Check the structured validation error against the actual submitted option count."""
    if row["status"] != "failed" or row["tool"] != "AskUserQuestion":
        return
    if not isinstance(content, str) or len(content) > 8192 or "[" not in content:
        return
    try:
        problems, _ = json.JSONDecoder(object_pairs_hook=unique_fields).raw_decode(content[content.index("[") :])
    except (ValueError, RecursionError):
        return
    questions = inputs.get("questions")
    for problem in rows(problems):
        path = problem.get("path")
        bound = problem.get("minimum")
        if not (
            problem.get("code") == "too_small"
            and problem.get("origin") == "array"
            and problem.get("inclusive") is True
            and isinstance(path, list)
            and len(path) == 3
            and path[0] == "questions"
            and path[2] == "options"
            and isinstance(questions, list)
            and type(path[1]) is int
            and 0 <= path[1] < len(questions)
            and type(bound) is int
            and 1 <= bound <= 1000
        ):
            continue
        options = obj(questions[path[1]]).get("options")
        if isinstance(options, list) and len(options) < bound:
            row["issue"] = {
                "code": "too_small",
                "field": f"questions[{path[1]}].options",
                "minimum": bound,
                "actual": len(options),
            }
            row["output"] = f"问题 {path[1] + 1} 有 {len(options)} 个选项，至少需要 {bound} 个。"
            return


def _matches_arguments(function, inputs):
    # A real empty object is valid for a tool without arguments. Malformed JSON is not.
    args = function.get("arguments")
    if isinstance(args, str):
        try:
            args = json.loads(args, object_pairs_hook=unique_fields)
        except (ValueError, RecursionError):
            return False
    if not isinstance(inputs, dict) or not isinstance(args, dict):
        return False
    try:
        return json.dumps(args, sort_keys=True) == json.dumps(inputs, sort_keys=True)
    except RecursionError:
        return False


def _message_pair(messages, call_id, tool, inputs):
    """Require the assistant declaration, matching arguments, and exactly one response."""
    results = [(i, m) for i, m in enumerate(messages) if m.get("role") == "tool" and m.get("tool_call_id") == call_id]
    if len(results) != 1:
        return None
    occurrences = 0
    for step in messages:
        calls = step.get("tool_calls") or []
        if not isinstance(calls, list) or len(calls) > 100 or not all(isinstance(v, dict) for v in calls):
            return None
        occurrences += sum(v.get("id") == call_id for v in calls)
    if occurrences != 1:
        return None
    position, reply = results[0]
    for n in range(position - 1, -1, -1):
        prior = messages[n]
        if prior.get("role") == "tool":
            continue
        if prior.get("role") != "assistant":
            return None
        matches = [v for v in rows(prior.get("tool_calls")) if v.get("id") == call_id]
        if len(matches) != 1:
            return None
        fn = obj(matches[0].get("function"))
        if fn.get("name") != tool or not _matches_arguments(fn, inputs):
            return None
        return n, prior, position, reply


def _request(candidates, response, tool_row, prefix, declaration, call_id, inputs):
    """The coder sometimes persists only assistant text. A full prefix match can recover it."""
    matches = []
    for row, action in candidates:
        if row["event_index"] >= tool_row["event_index"] or row["status"] != "completed":
            continue
        if (row["model"], row["role"]) != (response["model"], response["role"]):
            continue
        previous = obj(action.get("inputs")).get("messages")
        if previous != prefix:
            continue
        raw = action.get("output")
        if private_message(raw):
            continue
        calls = [obj(c.get("function")) for c in rows(unpack(raw).get("tool_calls")) if c.get("id") == call_id]
        if calls:
            if (
                len(calls) != 1
                or calls[0].get("name") != tool_row["tool"]
                or ("arguments" in calls[0] and not _matches_arguments(calls[0], inputs))
            ):
                continue
        elif not (isinstance(raw, str) and raw.strip() and raw == declaration.get("content") and prefix):
            continue
        matches.append(row)
    return matches[0] if len(matches) == 1 else None


def connect(records, active):
    """Index by native call IDs, never by adjacency, clock proximity, or shared project."""
    tools = defaultdict(list)
    replies = defaultdict(list)
    declarations = defaultdict(list)
    plans = defaultdict(list)
    candidates = defaultdict(list)
    for row, action in records:
        inputs = obj(action.get("inputs"))
        if row["kind"] == "model":
            # Do not truncate or filter a history used to prove prefix equality.
            messages = inputs.get("messages")
            if not (
                isinstance(messages, list) and len(messages) <= 4096 and all(isinstance(m, dict) for m in messages)
            ):
                messages = []
            candidates[len(messages)].append((row, action))
            seen_refs = set()
            for message in messages:
                ref = _key(message.get("tool_call_id"))
                if message.get("role") == "tool" and ref and ref not in seen_refs:
                    replies[ref].append((row, messages))
                    seen_refs.add(ref)
            answer = unpack(action.get("output"))
            if private_message(answer):
                continue
            if row["status"] == "completed":
                for call in rows(answer.get("tool_calls")):
                    if ref := _key(call.get("id")):
                        declarations[ref].append((row, obj(call.get("function"))))
            for entry in rows(answer.get("diagnostics")):
                if entry.get("name") == "memory_read" and (key := _memory_key(obj(entry.get("args")))):
                    plans[key].append(row)
        elif row["kind"] in ("tool", "skill"):
            if ref := _call_id(action):
                tools[ref].append((row, action.get("inputs")))
            parent = active.get(_key(action.get("parent_activity")))
            if parent and parent[0] > row["event_index"] and ident(parent[1].get("tag")):
                row["parent"] = {
                    "event_index": parent[0],
                    "stage": ident(parent[1].get("tag")),
                    "status": ident(parent[1].get("status")),
                }
            if row["tag"] == "tool.memory_read":
                if row["status"] == "failed" and action.get("error") == "未知记忆层":
                    row["issue"] = {"code": "unknown_layer", "field": "layer"}
                    row["output"] = "未知记忆层"
                prior = [p for p in plans.get(_memory_key(inputs), []) if p["event_index"] < row["event_index"]]
                if len(prior) == 1:
                    _link(row, prior[0], "plan", "diagnostic")
    for call_id, actions in tools.items():
        if len(actions) != 1:
            continue
        tool, inputs = actions[0]
        # A direct, unique declaration can establish the caller before a receipt exists.
        if not replies.get(call_id) and len(declarations[call_id]) == 1:
            caller, function = declarations[call_id][0]
            if (
                caller["event_index"] < tool["event_index"]
                and function.get("name") == tool["tool"]
                and _matches_arguments(function, inputs)
            ):
                _link(tool, caller, "request", "invoked")
        if tool["status"] == "running":
            continue
        delivered = None
        for model, messages in replies.get(call_id, []):
            if model["event_index"] <= tool["event_index"]:
                continue
            pair = _message_pair(messages, call_id, tool["tool"], inputs)
            if not pair:
                continue
            offset, declaration, position, reply = pair
            first = delivered is None
            if first:
                request = _request(candidates[offset], model, tool, messages[:offset], declaration, call_id, inputs)
                if request:
                    _link(tool, request, "request", "invoked")
                _link(tool, model, "receipt", "returned")
                _option_failure(tool, inputs, reply.get("content"))
                delivered = messages[: position + 1]
            elif delivered != messages[: position + 1]:
                continue
            # Later requests can retain this turn. The execution and first receipt stay unique.
            if model.get("packing") and model.get("usage_verified"):
                model["packing"].setdefault("tool_links", []).append(
                    {
                        "declaration": offset + 1,
                        "response": position + 1,
                        "event_index": tool["event_index"],
                        "first": first,
                    }
                )
    for model, _ in records:
        links = obj(model.get("packing")).get("tool_links")
        if links:
            links.sort(key=lambda link: link["response"])
