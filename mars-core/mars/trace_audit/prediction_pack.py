"""Opt-in API 16 adapter. Import only inside a dedicated MARS worker.

The standard packer owns retrieval, redaction and selection. A second receipt is
created before MARS records its action, retries the transport or logs the call.
"""

import json
import re
from contextlib import contextmanager
from pathlib import Path
from threading import Lock, current_thread

from .context_audit import forecast_copy, revised_manifest, unique_fields
from .reader import Reader

# Only one scoped installation per worker. Other threads and other clients pass through.
_scope = Lock()


def _publish(path, data):
    encoded = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    with path.open("xb") as f:
        try:
            f.write(encoded)
            f.flush()
        except OSError:
            f.close()
            path.unlink(missing_ok=True)
            raise


def _apply(run, role, proposed, original, context, schema):
    messages, name = original
    if (
        not isinstance(name, str)
        or not isinstance(messages, list)
        or len(messages) != 3
        or messages[1:] != proposed
        or messages[-1] != schema
    ):
        return original
    folder = Path(run.run_dir)
    root = Path(run.llm.project_root)
    prefix = f"runs/{folder.name}/"
    rel = name.replace("\\", "/")
    short = rel.removeprefix(prefix)
    if not re.fullmatch(r"context/[0-9a-f]{32}\.json", short):
        return original
    path = folder / short
    if not folder.is_absolute() or folder != root / "runs" / folder.name:
        return original
    # Apply the same no-link, local-only and bounded-read rules as the audit endpoint.
    raw = Reader(folder).read(short)
    if not raw:
        return original
    manifest = json.loads(raw, object_pairs_hook=unique_fields)
    if not isinstance(manifest, dict) or manifest.get("role") != role or manifest.get("messages") != messages:
        return original
    pair = forecast_copy(manifest)
    if not pair:
        return original
    changed = pair[0]
    delta = context.call_tokens(context.dump(messages[1])) - context.call_tokens(context.dump(changed[1]))
    staged = revised_manifest(manifest, pair)
    if not staged or manifest["tokens"] - staged["tokens"] != delta:
        return original
    target = path.with_name("atlas-" + path.name)
    _publish(target, staged)
    return changed, name[: -len(path.name)] + target.name


@contextmanager
def single_copy_predictions(run, *, enabled=False):
    """Scope to this thread and this run. Normal MARS behavior is the default."""
    if enabled is not True:
        yield
        return
    from mars import api, context, llm, predictions

    client = getattr(run, "llm", None)
    if api.API_VERSION != 16 or client is None or getattr(client, "context_run", None) is not run:
        raise ValueError("需要已绑定的 MARS API 16 运行")
    schema = llm.schema_message(predictions.Prediction)
    if not _scope.acquire(blocking=False):
        raise RuntimeError("当前进程已有拼接适配器")
    owner = current_thread()
    prepare = context.prepare_call
    active = True

    def dispatch(llm, role, messages, tag, params, *, requested_role=None):
        result = prepare(llm, role, messages, tag, params, requested_role=requested_role)
        if (
            not active
            or current_thread() is not owner
            or llm is not client
            or llm is not run.llm
            or getattr(llm, "context_run", None) is not run
            or tag != "step1.predict"
            or role not in ("strong", "fast")
            or requested_role not in (None, "strong", "fast")
            or not isinstance(params, dict)
            or "tools" in params
            or "tool_choice" in params
        ):
            return result
        try:
            return _apply(run, role, messages, result, context, schema)
        except (AttributeError, OSError, ValueError, TypeError, OverflowError, KeyError, IndexError, RecursionError):
            # The native, already-redacted receipt is intact. No second model call.
            return result

    try:
        context.prepare_call = dispatch
        yield
    finally:
        active = False
        if context.prepare_call is dispatch:
            context.prepare_call = prepare
        _scope.release()
