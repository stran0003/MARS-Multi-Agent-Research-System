"""Small display-safe fields shared by the MARS replay readers."""

import json
import math
import re

from .context_audit import unique_fields

PRIVATE = re.compile(
    r"(?i)(?:[\ud800-\udfff]|ssh-(?:rsa|ed25519)|sk-[a-z0-9_-]{8}|-----BEGIN|private[_ -]?key|api[_ -]?key|bearer\b|authorization|"
    r"password|passphrase|credential|secret|access[_ -]?token|token\s*[:=]|traceback|stack trace|"
    r"\b\w+(?:Error|Exception):|[a-z]:[\\/]|\\\\|(?<!\w)/[a-z0-9_.-]|[<>]script|"
    r"gh[pousr]_[a-z0-9]+|AKIA[0-9A-Z]{16}|\S{1,64}@\S{1,128}\.\S{1,8})"
)


def text(value, limit=240):
    if not isinstance(value, str) or PRIVATE.search(value[:4096]):
        return ""
    return " ".join(value[:4096].split())[:limit]


def ident(value):
    value = text(value, 110)
    return value if re.fullmatch(r"[\w:.+-]+", value) else ""


def model_name(value):
    """Allow provider/model identifiers without admitting local paths or URLs."""
    if not isinstance(value, str) or len(value) > 160 or PRIVATE.search(value):
        return ""
    return value if re.fullmatch(r"(?:[\w-][\w.+-]*/){0,2}[\w-][\w.:+-]*", value) else ""


def obj(value):
    return value if isinstance(value, dict) else {}


def items(value, limit=100):
    return value[:limit] if isinstance(value, list) else []


def rows(value):
    return [v for v in items(value) if isinstance(v, dict)]


def number(v):
    return v if type(v) in (int, float) and abs(v) < 1e100 and math.isfinite(v) else None


def metrics(data):
    return {ident(k): v for k, v in list(obj(data).items())[:32] if ident(k) and number(v) is not None}


def unpack(value):
    if isinstance(value, str):
        try:
            return obj(json.loads(value, object_pairs_hook=unique_fields))
        except (ValueError, RecursionError):
            return {}
    return obj(value)


def key(value):
    """Use only complete, unmodified identifiers for cross-file joins."""
    return value if isinstance(value, str) and value and value == ident(value) else ""


def model_reply(value):
    """Only parse a whole JSON response or one complete Markdown JSON fence."""
    if isinstance(value, str):
        match = re.fullmatch(r"\s*```(?:json)?[ \t]*\r?\n(.*)\r?\n```\s*", value, re.IGNORECASE | re.DOTALL)
        if match:
            value = match[1]
    return unpack(value)


def private_message(value):
    """An explicit message envelope may expose only an assistant reply."""
    data = model_reply(value)
    return "role" in data and (not isinstance(data["role"], str) or data["role"].strip().casefold() != "assistant")
