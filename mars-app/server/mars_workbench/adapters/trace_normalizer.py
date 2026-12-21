"""Read append-only logs in place. Join complete records before taking a page."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

from ..domain.identity import RunRef
from ..domain.models import NotFound, Projection, TracePage
from .legacy_artifacts_io import Reader, finite_number, obj
from .trace_context import audit_context, identifier, link_tools, messages, recorded_prompt

_CONTENT_LIMIT = 200_000


def _unique(pairs) -> dict:
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError('duplicate field')
    return value


def _unfinished(error: Exception) -> bool:
    if isinstance(error, UnicodeDecodeError):
        return error.reason == 'unexpected end of data'
    if not isinstance(error, json.JSONDecodeError):
        return False
    suffix = error.doc[error.pos :]
    return (
        not suffix.strip()
        or error.msg.startswith('Unterminated')
        or any(token.startswith(suffix) for token in ('true', 'false', 'null'))
        or bool(re.fullmatch(r'\\?u[0-9a-fA-F]{0,3}|[eE][+-]?|[-.]', suffix))
    )


def read_jsonl(reader: Reader, path: Path | str) -> list[tuple[int, dict]]:
    """Use physical line numbers so skipping corrupt records never renumbers a call."""
    file = reader.root / path
    if not reader.permitted(file):
        reader.warnings.append(f'missing_file: {file.name}')
        return []
    result = []
    try:
        with file.open('rb') as stream:
            for line, raw in enumerate(stream, 1):
                if not raw.strip():
                    continue
                try:
                    value = json.loads(
                        raw.decode('utf-8-sig'),
                        object_pairs_hook=_unique,
                        parse_float=finite_number,
                        parse_constant=finite_number,
                    )
                    if not isinstance(value, dict):
                        reader.warnings.append(f'corrupt_line: {file.name}:{line}')
                        continue
                    result.append((line, value))
                except (ValueError, RecursionError) as error:
                    tail = not raw.endswith(b'\n') and _unfinished(error)
                    kind = 'incomplete_tail' if tail else 'corrupt_line'
                    reader.warnings.append(f'{kind}: {file.name}:{line}')
    except OSError:
        reader.warnings.append(f'unreadable_file: {file.name}')
    return result


def _manifest(action: dict, run: str) -> str:
    value = identifier(action.get('context_manifest') or obj(action.get('inputs')).get('context_manifest'))
    match = re.fullmatch(r'(?:runs/([^/]+)/)?context/([\w-]+\.json)', value.replace('\\', '/'))
    return match[2] if match and match[1] in (None, run) else ''


def _activities(reader: Reader):
    active = {}
    for line, event in read_jsonl(reader, 'events.jsonl'):
        key = identifier(event.get('activity_id'))
        if re.fullmatch(r'[\w-]+', key) and event.get('stage') in ('activity', None):
            active[key] = (line, event)
    for key, (line, event) in active.items():
        detail = obj(reader.load(f'activity/{key}.json'))
        if detail.get('activity_id', key) != key:
            reader.warnings.append(f'activity_mismatch: events.jsonl:{line}')
            continue
        yield {**event, **detail, 'event_line': line}


def _tool_name(action: dict) -> str:
    name = identifier(obj(action.get('output')).get('toolName') or action.get('tool_name'))
    if name:
        return name
    tag = identifier(action.get('tag'))
    return tag.partition('tool.')[2] if tag.startswith('tool.') or '.tool.' in tag else ''


def _call_log(reader: Reader):
    for line, data in read_jsonl(reader, 'llm_calls.jsonl'):
        if data.get('event') == 'model_request':
            continue
        if 'context_length' in data and 'prompt' not in data and 'ok' not in data:
            continue
        if any(key in data for key in ('call_id', 'prompt', 'messages', 'ok', 'model')):
            yield {**data, 'log_line': line}


def _combine(reader: Reader, actions: list[dict], run_id: str):
    """Use only unique native IDs or compatible manifest references, never timestamps."""
    log = list(_call_log(reader))
    indexes = defaultdict(list)
    used = set()
    for index, data in enumerate(log):
        for field in ('activity_id', 'call_id'):
            if key := identifier(data.get(field)):
                indexes[field, key].append(index)
        if name := _manifest(data, run_id):
            indexes['manifest', name].append(index)
    for action in actions:
        keys = [
            ('activity_id', identifier(action.get('activity_id'))),
            ('call_id', identifier(action.get('call_id'))),
            ('manifest', _manifest(action, run_id)),
        ]
        candidates = [indexes[key] for key in keys if key in indexes]
        if not candidates:
            yield action
            continue
        matches = set(candidates[0]).intersection(*candidates[1:]) - used
        for index in list(matches):
            data = log[index]
            if any(
                action.get(k) and data.get(k) and action[k] != data[k]
                for k in ('activity_id', 'call_id', 'tag', 'role', 'model')
            ) or (messages(action) and messages(data) and messages(action) != messages(data)):
                matches.remove(index)
        if len(matches) != 1:
            reader.warnings.append(f'call_mismatch: events.jsonl:{action["event_line"]}')
            yield action
            continue
        index = matches.pop()
        used.add(index)
        yield {**action, **log[index]}
    for index, data in enumerate(log):
        if index not in used:
            yield data


def _readable(value) -> str:
    if value is None:
        return ''
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2)


def _call(reader: Reader, data: dict, seen: set[str]) -> dict:
    activity_id = identifier(data.get('activity_id'))
    native = identifier(data.get('call_id'))
    key = native or activity_id or f'log:{data["log_line"]}'
    if key in seen:
        reader.warnings.append('duplicate_call_id')
        key = f'{key}:{activity_id or data["log_line"]}'
        while key in seen:
            key += ':duplicate'
    seen.add(key)
    result = {
        'call_id': key,
        'activity_id': activity_id,
        'error': _readable(data.get('error'))[:400],
        'tools': [],
    }
    for field in ('role', 'tag', 'model', 'status', 'family', 'subject'):
        result[field] = identifier(data.get(field))
    if not result['status'] and (data.get('ok') is False or result['error']):
        result['status'] = 'failed'
    for field in ('event_line', 'log_line', 'iteration', 'round', 'input_tokens', 'output_tokens', 'cached_tokens'):
        value = data.get(field)
        result[field] = value if type(value) is int and value >= 0 else None
    for field in ('ts', 'started', 'finished', 'seconds'):
        value = data.get(field)
        result[field] = value if type(value) in (int, float) else None
    return result


def _records(reader: Reader, run_id: str):
    """Assign call IDs in log order before either sorting a page or looking up a detail."""
    actions, tools = [], []
    for action in _activities(reader):
        if name := _tool_name(action):
            key = identifier(obj(action.get('output')).get('toolCallId') or action.get('tool_call_id'))
            tool = {
                'tool_id': action['activity_id'],
                'tool_call_id': key,
                'name': name,
                'status': identifier(action.get('status')),
                'event_line': action['event_line'],
                'request_call_id': None,
                'receipt_call_id': None,
            }
            tools.append((tool, action.get('inputs')))
        elif action.get('call_id') or messages(action) or (action.get('model') and action.get('transport')):
            actions.append(action)
    seen = set()
    records = ((_call(reader, data, seen), data) for data in _combine(reader, actions, run_id))
    return records, tools


def trace_call_detail(run: Path, ref: RunRef, call_id: str) -> Projection[dict]:
    reader = Reader(run)
    records, _ = _records(reader, ref.run_id)
    for row, data in records:
        if row['call_id'] != call_id:
            continue
        detail = {key: row[key] for key in ('call_id', 'role', 'tag', 'model', 'status')}
        prompt = recorded_prompt(data)
        output = _readable(data.get('output'))
        truncated = len(output) > _CONTENT_LIMIT
        if isinstance(prompt, list):
            blocks = []
            for message in prompt:
                role = identifier(obj(message).get('role')) or 'unknown'
                content = _readable(obj(message).get('content', message))
                block = {'role': role, 'content': content[:_CONTENT_LIMIT]}
                if len(content) > _CONTENT_LIMIT:
                    block['truncated'] = truncated = True
                blocks.append(block)
            detail['prompt'] = blocks
        else:
            text = _readable(prompt)
            detail['prompt'] = text[:_CONTENT_LIMIT]
            truncated = truncated or len(text) > _CONTENT_LIMIT
        detail.update(
            output=output[:_CONTENT_LIMIT],
            error=_readable(data.get('error')),
            reasoning=_readable(data.get('reasoning') or data.get('reasoning_content')),
            truncated=truncated,
            raw=data,
        )
        return Projection(detail, list(dict.fromkeys(reader.warnings)))
    raise NotFound('调用记录不存在')


def trace_page(run: Path, ref: RunRef, cursor: int = 0, limit: int = 50) -> Projection[TracePage]:
    reader = Reader(run)
    records, tools = _records(reader, ref.run_id)
    calls = list(records)
    for row, data in calls:
        name = _manifest(data, ref.run_id)
        manifest = obj(reader.load(f'context/{name}')) if name else {}
        row['context'] = audit_context(data, manifest)
    calls.sort(key=lambda pair: pair[0]['started'] or pair[0]['ts'] or 0)
    link_tools(calls, tools, reader.warnings)
    stop = cursor + limit
    page = [row for row, _ in calls[cursor:stop]]
    linked = {link['tool_id'] for row in page for link in row['tools']}
    visible = [
        tool
        for tool, _ in tools
        if tool['tool_id'] in linked or (cursor == 0 and not tool['request_call_id'] and not tool['receipt_call_id'])
    ]
    return Projection(
        TracePage(ref, page, visible, len(calls)),
        list(dict.fromkeys(reader.warnings)),
        stop if stop < len(calls) else None,
    )
