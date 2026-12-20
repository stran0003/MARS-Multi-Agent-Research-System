"""Literal research conditions. Only a card's title, text and typed metadata are evidence."""

from __future__ import annotations

import re
import unicodedata
from decimal import Decimal

_METRICS = {
    "MSE": r"mse|均方误差|(?<!root )(?<!root-)mean[ -]squared[ -]error",
    "RMSE": r"rmse|均方根误差|root[ -]mean[ -]squared[ -]error",
    "MAE": r"mae|平均绝对误差|mean[ -]absolute[ -]error",
    "R²": r"r\^?2|决定系数|r[ -]squared",
    "accuracy": r"accuracy|准确率|正确率",
    "cross entropy": r"cross[ -]entropy|交叉熵",
    "F1": r"f1(?:[ -]score)?",
    "AUC": r"auc",
    "recall": r"recall|召回率",
    "precision": r"precision|精确率",
}
_ATTRIBUTES = {
    "sampling rate": r"采样率|采样频率|sampl(?:ing|e) (?:rate|frequency)",
    "confidence interval": r"置信区间|confidence interval",
    "standard deviation": r"标准差|standard deviation",
    "training time": r"训练耗时|训练时长|training time",
    "learning rate": r"学习率|learning rate",
    "momentum": r"动量|momentum",
}
_ALIASES = [
    (field, name, re.compile(rf"(?<![a-z])(?:{pattern})(?![a-z])", re.IGNORECASE))
    for field, aliases in (
        ("metric", _METRICS),
        ("noise", {"clean": "clean|无噪声", "noisy": "noisy|含噪|带噪"}),
        (
            "direction",
            {
                "min": "越小越好|越低越好|lower is better|minimi[zs]e",
                "max": "越大越好|越高越好|higher is better|maximi[zs]e",
            },
        ),
        ("attribute", _ATTRIBUTES),
    )
    for name, pattern in aliases.items()
]
_NAME = re.compile(
    r"(?:候选(?:名|模型|方案)?|分支|父代|(?<![a-z])(?:candidate|branch)(?:[ _]id)?(?![a-z]))"
    r"\s*[:=#]?\s*([a-z][a-z0-9_-]{0,63})(?![a-z0-9_-])",
    re.IGNORECASE,
)
_ID = re.compile(r"(?<![a-z0-9])([a-z]{1,4}[-_]?\d{1,9})(?![a-z0-9])", re.IGNORECASE)
_RESERVED = re.compile(r"(?-i:x)\d|f1|r2|(?:v|top|step|seed|fold|fp|int|bf)[-_]?\d+", re.IGNORECASE)
_SEEDS = re.compile(
    r"(?:种子|seeds?)\s*[:=#为-]?\s*\[?(\d+(?:\s*(?:[、,]|和|与|and)\s*\d+(?!\d|\s*(?:步|steps?)))*)\]?", re.IGNORECASE
)
_WORDS = {v: str(i) for i, v in enumerate("一二三四五六七八九十", 1)}
_WORDS["两"] = "2"
_WORDS.update(
    {
        v: str(i)
        for i, v in enumerate(["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"], 1)
    }
)
_COUNT = r"(\d+|" + "|".join(_WORDS) + r")(?![a-z0-9])"
_PARTITIONS = {
    alias: name
    for name, aliases in {
        "train": ("训练", "训练集", "train", "training"),
        "validation": ("验证", "验证集", "val", "valid", "validation"),
        "test": ("测试", "测试集", "test"),
    }.items()
    for alias in aliases
}
_FIELDS = {
    "split": (
        r"(?:切分|划分|(?<![a-z])(?:split|fold))(?:编号|号|[ _]id)?\s*"
        rf"(?:[:=#为]\s*([a-z][\w-]*)|[:=#为-]?\s*(\d+|[a-z]\d*|dev|holdout|{'|'.join(_PARTITIONS)}))"
        r"(?![a-z0-9]|\s*次)"
    ),
    "step": (
        rf"第\s*{_COUNT}\s*步|(\d+)\s*步|(?<![a-z]){_COUNT}\s*steps?\b|"
        rf"(?:步数|(?<![a-z])steps?)\s*[:=#为-]?\s*{_COUNT}"
    ),
    "keep": rf"(?:保留(?:数|前)?|只留|留下|只剩|top|best|keep|retain)\s*[:=#为-]?\s*{_COUNT}",
    "version": r"第\s*(\d+)\s*版|(?:版本号?|(?<![a-z])(?:version|revision|v))\s*[:=#为-]?\s*v?(\d+(?:\.\d+)*)",
}
_SOFTWARE = re.compile(r"(?:api|软件|协议|python)\s*$", re.IGNORECASE)
_VALUE_QUERY = re.compile(r"多少|几个|具体|分别是|几次|多长|how (?:much|many|long)|what (?:is|was|were)", re.IGNORECASE)
_LOOKUP = re.compile(r"反查|查找|定位|which (?:run|model|branch)|look up", re.IGNORECASE)
_ASK_GATE = re.compile(r"能通过|通过吗|是否通过|(?:does|will|can) .+pass", re.IGNORECASE)

_COMPARISONS = {
    "<=": (
        r"不(?:得|可)?(?:大于|超过|高于)|至多|小于或?等于|≤|≦|<=|at most|"
        r"not? (?:more|greater|higher) than|less than or equal to"
    ),
    ">=": (
        r"不(?:得|可)?(?:小于|低于)|至少|大于或?等于|≥|≧|>=|at least|"
        r"not? (?:less|lower) than|greater than or equal to"
    ),
    "<": r"小于|低于|<|below|less than|lower than",
    ">": r"大于|高于|超过|>|above|greater than|higher than|more than",
    "!=": r"!=|≠|不等于",
    "==": r"==|等于",
}
_OPERATOR = "|".join(f"({value})" for value in _COMPARISONS.values())
_NUMBER = r"[+-]?(?:\d{1,24}(?:\.\d{1,24})?|\.\d{1,24})(?:(?:e|\s*[×*]\s*10\^?)\s*[+-]?\d{1,3})?"
_UNIT = r"(?-i:[fpnumkMGTμ]?(?:Hz|W|V|s|A|m|F|B)|dB(?:m|c)?|%)(?![a-z])"
_BOUND = re.compile(
    rf"(?<!-)(?:严格|strictly )?(?:{_OPERATOR})\s*"
    rf"(?:(?P<number>{_NUMBER})(?:\s*(?P<unit>{_UNIT}))?|(?P<limit>阈值|门槛|(?:the )?(?:threshold|limit)))",
    re.IGNORECASE,
)
_QUANTITY = re.compile(rf"(?P<number>{_NUMBER})\s*(?P<unit>{_UNIT})", re.IGNORECASE)
_LITERAL = re.compile(rf"(?<![a-z0-9.+-])({_NUMBER})(?![a-z0-9]|\.\d)", re.IGNORECASE)


def _normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text).replace("−", "-")


def _number(raw: str) -> str:
    decimal = Decimal(re.sub(r"\s*(?:[×*]\s*10\^?|[eE])\s*", "e", raw))
    return str(decimal.normalize())


def _criterion(match: re.Match) -> str:
    direction = next((op for i, op in enumerate(_COMPARISONS, 1) if match[i]), "") if match.re is _BOUND else ""
    if not match["number"]:
        return direction + "threshold"
    return direction + _number(match["number"]) + (match["unit"] or "")


def criterion_signature(text: str) -> tuple[str, tuple[str, ...]]:
    """Identify otherwise identical rules before similarity ranking or deduplication."""
    criteria = []

    def capture(match: re.Match) -> str:
        criteria.append(_criterion(match))
        return "\x01"

    masked = _BOUND.sub(capture, _normalize(text).strip().removesuffix("。"))
    return _QUANTITY.sub(capture, masked), tuple(criteria)


def _parse(text: str) -> dict[str, dict[str, str]]:
    """Keep the surface form alongside each canonical coordinate for evidence highlighting."""
    fields: dict[str, dict[str, str]] = {}
    original, text = text, _normalize(text)
    if len(original) != len(text):
        original = text
    for key, name, rule in _ALIASES:
        if match := rule.search(text):
            fields.setdefault(key, {})[name] = original[match.start() : match.end()]
    for match in _ID.finditer(text):
        if not _RESERVED.fullmatch(match[1]):
            fields.setdefault("candidate", {})[match[1].upper()] = match[1]
    for match in _NAME.finditer(text):
        if match[1].casefold() not in {"is", "was", "on", "in", "for", "with", "and", "or", "the"}:
            fields.setdefault("candidate", {})[match[1].upper()] = match[1]
    for match in _SEEDS.finditer(text):
        seeds = sorted(re.findall(r"\d+", match[1]))
        key = "seed" if len(seeds) == 1 else "seed_group"
        fields.setdefault(key, {})[",".join(seeds)] = match[0]
    for key, rule in _FIELDS.items():
        for match in re.finditer(rule, text, re.IGNORECASE | re.ASCII):
            raw = match[match.lastindex].casefold()
            name = "software" if key == "version" and _SOFTWARE.search(text[: match.start()]) else key
            canonical = _PARTITIONS.get(raw, raw) if key == "split" else _WORDS.get(raw, raw)
            fields.setdefault(name, {})[canonical] = match[0]
    for match in _BOUND.finditer(text):
        fields.setdefault("bound", {})[_criterion(match)] = match[0]
    return fields


def _values(text: str) -> dict[str, str]:
    return {_number(m[1]): m[1] for m in _LITERAL.finditer(_normalize(text)) if re.search("[.eE×*]", m[1])}


def _has_measurement(text: str, actual: dict[str, dict[str, str]]) -> bool:
    # Numbers in candidate IDs, checkpoints and record versions are not observations.
    for snippets in actual.values():
        for snippet in snippets.values():
            text = text.replace(snippet, " ")
    return _LITERAL.search(_normalize(text)) is not None


def extract_coordinates(text: str) -> dict[str, set[str]]:
    """Return explicit coordinates. A number in a question need not be a measured result."""
    fields = {key: set(values) for key, values in _parse(text).items()}
    if _LOOKUP.search(text) and (values := _values(text)):
        fields["value"] = set(values)
    if not _VALUE_QUERY.search(text) and "attribute" in fields:
        fields["attribute"] -= {"learning rate", "momentum"}
        if not fields["attribute"]:
            del fields["attribute"]
    if re.search(r"只找|只看|仅找|仅看|\bonly\b|\bjust\b", text, re.IGNORECASE):
        positive = re.search(r"正例|成功案例|\bpositive\b", text, re.IGNORECASE)
        negative = re.search(r"反例|负例|失败案例|\bnegative\b", text, re.IGNORECASE)
        if bool(positive) != bool(negative):
            fields["outcome"] = {"success" if positive else "failure"}
    return fields


def _label(key: str, value: str) -> str:
    prefix = {"split": "split ", "seed": "seed ", "seed_group": "seeds ", "step": "step ", "keep": "top "}
    if key in {"version", "software"}:
        return "v" + value
    return prefix.get(key, "") + value


def check_conditions(
    query: str, row: dict, *, requested: dict[str, set[str]] | None = None
) -> tuple[str, list[str], list[str]]:
    """Return rejection reason, matching excerpts and missing or conflicting coordinates."""
    if requested is None:
        requested = extract_coordinates(query)
    if not requested:
        return "", [], []
    text = f"{row.get('title', '')}\n{row.get('body', '')}"
    actual = _parse(text)
    if candidate := row.get("candidate_id"):
        actual["candidate"] = {str(candidate).upper(): str(candidate)}
    measurement = _VALUE_QUERY.search(query) and ("metric" in requested or "attribute" in requested)
    missing_value = measurement and not _has_measurement(text, actual)
    if "value" in requested:
        actual["value"] = _values(text)
    if row.get("version") not in (None, ""):
        version = str(row["version"]).lower().removeprefix("v")
        actual["version"] = {version: f"v{version}"}
    if outcome := row.get("outcome"):
        actual["outcome"] = {outcome: outcome}

    matched, gaps = [], []
    reason = ""
    for key, values in requested.items():
        observed = actual.get(key, {})
        hits = values.intersection(observed)
        if key == "bound" and _ASK_GATE.search(query):
            # A question about passing a limit can mention a distinct measured value.
            directions = {re.match(r"[!<>=]+", value)[0] for value in values}
            hits = {value for value in observed if re.match(r"[!<>=]+", value)[0] in directions}
        matched.extend(observed[v] for v in sorted(hits))
        if hits and (key not in {"step", "attribute", "bound"} or len(hits) >= len(values)):
            continue
        gaps.extend(_label(key, value) for value in sorted(values - hits))
        if key in {"version", "software"}:
            reason = "version_conflict"
        elif observed and reason != "version_conflict":
            reason = "condition_mismatch"
        elif not reason:
            reason = "insufficient_evidence"
    if missing_value and not reason:
        reason = "insufficient_evidence"
    return reason, matched, gaps
