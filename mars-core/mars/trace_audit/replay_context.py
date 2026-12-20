"""Read MARS request identity and proposal inputs without exposing the message text."""

import re
from collections import Counter

from .context_audit import reference_proof
from .replay_fields import key, model_name, number, obj, unpack

USAGE = ("input_tokens", "output_tokens", "cached_tokens")
IDENTITY = ("tag", "role", "model", "family", "iteration", "round")


def compatible(left, right, fields):
    """Legacy producers omit some fields. Two present fields may never contradict each other."""
    try:
        return all(
            k not in left or k not in right or (type(left[k]) is type(right[k]) and left[k] == right[k]) for k in fields
        )
    except RecursionError:
        return False


def manifest_name(ref, run):
    if isinstance(ref, str) and len(ref) <= 180:
        match = re.fullmatch(r"(?:runs/([\w.-]+)/)?context/([\w-]+\.json)", ref.replace("\\", "/"))
        if match and (not match[1] or match[1] == run):
            return "context/" + match[2]
    return ""


def activity_ref(action, run):
    return manifest_name(obj(action.get("inputs")).get("context_manifest") or action.get("context_manifest"), run)


def same_messages(a, b):
    return isinstance(a, list) and bool(a) and isinstance(b, list) and compatible({"m": a}, {"m": b}, ("m",))


def prediction_input(reader, activity, answer):
    """A prediction reply has no plan id. Locate the exact plan in the transmitted user messages."""
    ref = activity_ref(activity, reader.root.name)
    if not ref or any(
        number(answer.get(k)) is None for k in ("start_probability", "screen_probability", "target_probability")
    ):
        return {}
    manifest = obj(reader.load(ref))
    entries = manifest.get("entries")
    messages = manifest.get("messages")
    if not (
        manifest.get("tag") == activity.get("tag") == "step1.predict"
        and compatible(activity, manifest, IDENTITY)
        and same_messages(messages, obj(activity.get("inputs")).get("messages"))
        and isinstance(entries, list)
        and len(entries) <= 100
        and all(isinstance(e, dict) for e in entries)
    ):
        return {}
    choices = [e for e in entries if key(e.get("id")).startswith(("predict:", "judge:"))]
    if len(choices) != 1:
        return {}
    entry = choices[0]
    raw = entry.get("content")
    if not (
        entry.get("kind") == "current_evidence"
        and entry.get("precision") == "full"
        and isinstance(raw, str)
        and 0 < len(raw) <= 200000
    ):
        return {}
    plan = unpack(raw)
    pid = key(plan.get("id"))
    if (
        not pid
        or entry.get("id") != "predict:" + pid
        or answer.get("id", pid) != pid
        or answer.get("proposal_id", pid) != pid
    ):
        return {}
    if not any(
        obj(m).get("role") == "user" and isinstance(m.get("content"), str) and raw in m["content"] for m in messages
    ):
        return {}
    if "atlas_reference" in manifest or ref.startswith("context/atlas-"):
        return plan if reference_proof(reader, ref, manifest) else {}
    # If MARS supplied a separate forecast instruction, it must target the same
    # complete draft. A plan mentioned only as background cannot own the call.
    instructions = [
        m["content"]
        for m in messages
        if obj(m).get("role") == "user"
        and isinstance(m.get("content"), str)
        and m["content"].lstrip().startswith("只预测当前一个方案")
    ]
    if instructions:
        if len(instructions) != 1:
            return {}
        prefix, separator, suffix = instructions[0].partition(raw)
        if (
            not separator
            or not prefix.endswith("\n")
            or prefix.count("\n") != 1
            or not suffix.startswith("\n历史成功率：")
        ):
            return {}
    return plan


class ModelLog:
    """Each log entry can be consumed once. Duplicate ids and reused manifests are separate issues."""

    def __init__(self, reader):
        self.run = reader.root.name
        self.warnings = reader.warnings
        self.profiles = {}
        self.remaining = {}
        self.invalid = set()
        self.refs = Counter()
        self.owners = Counter()
        seen = {}
        for i, line in enumerate(reader.read("llm_calls.jsonl", 8 * 1024**2).splitlines()):
            if i >= 4000:
                self.warnings.add("模型日志达到读取上限")
                break
            call = unpack(line)
            if not call:
                self.warnings.add("模型日志包含损坏记录")
            if number(call.get("context_length")) and "prompt" not in call and "ok" not in call:
                if model := model_name(call.get("model")):
                    self.profiles[model, key(call.get("role"))] = call
                continue
            if not (call.get("tag") and ("ok" in call or "prompt" in call)):
                continue
            ref = manifest_name(call.get("context_manifest"), self.run)
            cid = key(call.get("call_id"))
            if cid and cid in seen:
                owner = seen[cid]
                prev = self.remaining.get(owner)
                if prev is not None and compatible({"c": prev}, {"c": call}, ("c",)):
                    self.warnings.add("已去除相同调用编号的重复日志")
                else:
                    self.warnings.add("同一调用编号记录冲突，已跳过关联")
                    self.remaining.pop(owner, None)
                    self.invalid.update((ref, owner))
                continue
            slot = ref if ref and ref not in self.remaining else f"llm-{i}"
            if cid:
                seen[cid] = slot
            self.remaining[slot] = call
            if ref:
                self.refs[ref] += 1

    def register(self, action):
        ref = activity_ref(action, self.run)
        if ref:
            self.owners[ref] += 1

    def consume(self, action, row):
        ref = activity_ref(action, self.run)
        if ref and (ref in self.remaining or ref in self.invalid or self.owners[ref] > 1):
            call = self.remaining.pop(ref, {})
            if ref in self.invalid or self.refs[ref] > 1 or self.owners[ref] > 1:
                self.warnings.add("上下文清单存在多条关联，已跳过归属")
                return {}, "", False
            if call and (
                not compatible(action, call, IDENTITY + USAGE)
                or (key(action.get("tag")).startswith("step1.") and not compatible(action, call, ("output",)))
                or (
                    "messages" in obj(action.get("inputs"))
                    and "prompt" in call
                    and not same_messages(action["inputs"]["messages"], call["prompt"])
                )
            ):
                self.warnings.add("活动与模型日志冲突，已跳过上下文关联")
                return {}, "", False
            return call, ref, True
        declared = obj(action.get("inputs")).get("context_manifest") or action.get("context_manifest")
        # Old exports sometimes only kept a completion time. This is never sufficient for plan usage.
        finished = number(action.get("finished"))
        if finished is None:
            return {}, ref, True
        matches = [
            k
            for k, v in self.remaining.items()
            if number(v.get("ts")) is not None
            and abs(v["ts"] - finished) < 1
            and v.get("tag") == action.get("tag")
            and v.get("input_tokens") == action.get("input_tokens")
            and v.get("model") == action.get("model")
            and not self.owners[manifest_name(v.get("context_manifest"), self.run)]
            and manifest_name(v.get("context_manifest"), self.run) not in self.invalid
            and (
                not declared
                or (
                    same_messages(obj(action.get("inputs")).get("messages"), v.get("prompt"))
                    and compatible(action, v, IDENTITY + USAGE + ("output",))
                    and action.get("output") is not None
                    and v.get("output") is not None
                    and number(action.get("output_tokens")) is not None
                    and number(v.get("output_tokens")) is not None
                )
            )
        ]
        if len(matches) == 1:
            call = self.remaining.pop(matches[0])
            row["link_estimated"] = True
            if declared:
                self.warnings.add("清单引用不一致，仅合并相同完成记录")
                return {}, "", False
            return call, manifest_name(call.get("context_manifest"), self.run), True
        return {}, ref, True
