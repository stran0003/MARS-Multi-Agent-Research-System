"""Keep context estimates, verified composition and provider usage separate."""

from collections import Counter

from .context_audit import audit_context, reference_proof
from .replay_context import IDENTITY, compatible, same_messages
from .replay_fields import ident, number, obj, rows
from .replay_fields import key as valid_key

LABELS = {
    "current_evidence": "本轮证据",
    "contract": "任务约束",
    "frontier": "候选前沿",
    "project_material": "项目资料",
    "evidence_table": "证据表",
    "parent_card": "父代记录",
    "family_history": "路线历史",
    "literature": "文献",
    "failed_attempt": "失败记录",
    "user_note": "用户备注",
    "current_call": "当前调用",
    "memory": "记忆索引",
    "project": "项目设置",
    "tools": "工具说明",
    "other": "其他上下文",
    "unattributed": "未归类",
    "skill": "技能说明",
}


def count(value):
    return value if type(value) is int and 0 <= value < 2**53 else None


def ratio(value, budget):
    return number(value / budget) if value is not None and budget and budget > 0 else None


def sources(totals):
    total = sum(totals.values())
    return [
        {"kind": k, "label": LABELS.get(k, "其他上下文"), "tokens": v, "ratio": ratio(v, total), "estimated": True}
        for k, v in totals.most_common()
    ]


def accounting(reader, activity, ref, profile, call, *, eligible=False):
    manifest = obj(reader.load(ref)) if ref else {}
    messages = obj(activity.get("inputs")).get("messages")
    if manifest and (
        not compatible(activity, manifest, IDENTITY)
        or ("messages" in manifest and messages is not None and not same_messages(messages, manifest["messages"]))
        or ("messages" in manifest and "prompt" in call and not same_messages(call["prompt"], manifest["messages"]))
    ):
        reader.warnings.add("清单与请求内容不一致，已跳过来源分析")
        manifest, activity, call = {}, {}, {}
    verified = bool(
        eligible
        and call.get("ok") is True
        and valid_key(call.get("call_id"))
        and activity.get("status") == "completed"
        and activity.get("tag") == call.get("tag") == manifest.get("tag")
        and activity.get("role") == call.get("role") == manifest.get("role")
        and activity.get("model") == call.get("model")
        and same_messages(messages, call.get("prompt"))
        and same_messages(messages, manifest.get("messages"))
        and all(
            count(activity.get(k)) is not None and count(call.get(k)) == activity[k]
            for k in ("input_tokens", "output_tokens")
        )
        and (
            not valid_key(call.get("tag")).startswith("step1.")
            or (activity.get("output") is not None and compatible(activity, call, ("output",)) and "output" in call)
        )
    )
    estimates = Counter()
    entries = rows(manifest.get("entries") or activity.get("sources"))
    packing = overlap = None
    if verified:
        audit = audit_context(manifest if "entries" in manifest else {**manifest, "entries": entries})
        packing, overlap = audit["packing"], audit["overlap"]
    if packing and ("atlas_reference" in manifest or ref.startswith("context/atlas-")):
        proof = reference_proof(reader, ref, manifest)
        overlap = None
        if proof:
            packing["reference"] = proof
        else:
            packing = None
            reader.warnings.add("无法核实引用前的提案，已跳过拼接分析")
    for entry in entries:
        size = count(entry.get("tokens"))
        if size is None:
            continue
        kind = ident(entry.get("kind"))
        if entry.get("id") == "current_call":
            kind = "current_call"
        elif ident(entry.get("id")).startswith("memory:"):
            kind = "memory"
        estimates[kind if kind in LABELS else "other"] += size
    total = count(manifest.get("tokens"))
    if total is None and estimates:
        total = sum(estimates.values())
    if total is not None and (difference := total - sum(estimates.values())):
        if difference > 0:
            estimates["unattributed"] += difference
            reader.warnings.add("部分来源缺失，已列为未归类")
        else:
            estimates = Counter(unattributed=total) if total else Counter()
            reader.warnings.add("来源合计超出清单，已跳过占比推断")
    budget = count(manifest.get("budget")) or count(profile.get("context_budget"))
    return {
        "usage_verified": verified,
        "overlap": overlap,
        "packing": packing,
        "sources": sources(estimates),
        "context_tokens": total,
        "context_estimated": total is not None,
        "budget_tokens": budget,
        "budget_ratio": ratio(total, budget),
        "dropped": len(manifest["dropped"]) if isinstance(manifest.get("dropped"), list) else None,
        "window_tokens": count(profile.get("context_length")),
    }
