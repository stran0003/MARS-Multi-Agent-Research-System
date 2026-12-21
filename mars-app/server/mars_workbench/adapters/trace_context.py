"""Measure only transmitted material. Keep message text and tool arguments out of the DTO."""

from __future__ import annotations

import json
from collections import Counter, defaultdict

from .legacy_artifacts_io import obj as mapping
from .legacy_artifacts_io import rows as objects


def identifier(value) -> str:
    return value if isinstance(value, str) and 0 < len(value) <= 256 else ''


def recorded_prompt(action: dict):
    return action.get('prompt') or action.get('messages') or mapping(action.get('inputs')).get('messages')


def messages(action: dict) -> list[dict]:
    prompt = recorded_prompt(action)
    if isinstance(prompt, str):
        return [{'role': 'user', 'content': prompt}]
    return objects(prompt)


def _content(message: dict) -> str:
    value = message.get('content')
    if isinstance(value, str):
        return value
    return ''.join(part['text'] for part in objects(value) if isinstance(part.get('text'), str))


def audit_context(action: dict, manifest: dict) -> dict:
    """Role proportions use text characters, never provider token estimates."""
    history = messages(action)
    texts = [_content(message) for message in history]
    roles = Counter()
    repeated = []
    seen = {}
    for index, (message, text) in enumerate(zip(history, texts)):
        role = identifier(message.get('role')) or 'unknown'
        roles[role] += len(text)
        if text:
            first = seen.setdefault((role, text), index)
            if first != index:
                repeated.append({'first': first, 'repeat': index, 'chars': len(text)})
    total = sum(roles.values())
    materials = []
    measured = set()
    for entry in objects(manifest.get('entries')):
        body = entry.get('content')
        if not isinstance(body, str) or not body.strip() or body in measured:
            continue
        measured.add(body)
        copies = sum(text.count(body) for text in texts)
        if copies > 1:
            materials.append({'kind': identifier(entry.get('kind')), 'copies': copies, 'chars': len(body)})
    return {
        'chars': total,
        'role_chars': dict(roles),
        'role_shares': {role: size / total if total else 0 for role, size in roles.items()},
        'duplicate_messages': repeated,
        'duplicate_materials': materials,
    }


def _decode(value):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (ValueError, RecursionError):
            return None
    return value


def _matches(declaration: dict, tool: dict, inputs) -> bool:
    fn = mapping(declaration.get('function'))
    if fn.get('name') != tool['name']:
        return False
    if inputs is None or 'arguments' not in fn:
        return True
    return _decode(fn['arguments']) == inputs


def _request(calls, prefix, declaration, receipt):
    # Some gateways persist the assistant text without the structured declaration.
    matches = [
        row
        for row, action in calls
        if prefix
        and row['model'] == receipt['model']
        and row['role'] == receipt['role']
        and messages(action) == prefix
        and isinstance(action.get('output'), str)
        and action['output']
        and action['output'] == declaration.get('content')
    ]
    return matches[0] if len(matches) == 1 else None


def link_tools(calls: list[tuple[dict, dict]], tools: list[tuple[dict, dict]], warnings: list[str]) -> None:
    """Link by tool call ID and arguments. A replayed history is not a new receipt."""
    requests = defaultdict(list)
    receipts = defaultdict(list)
    for row, action in calls:
        output = mapping(_decode(action.get('output')))
        if output.get('role', 'assistant') == 'assistant':
            for item in objects(output.get('tool_calls') or action.get('tool_calls')):
                requests[identifier(item.get('id'))].append((row, item))
        history = messages(action)
        declarations = {}
        for index, message in enumerate(history):
            if message.get('role') == 'assistant':
                declarations = {identifier(v.get('id')): v for v in objects(message.get('tool_calls'))}
                prefix_length = index
            elif message.get('role') == 'tool':
                key = identifier(message.get('tool_call_id'))
                if key in declarations:
                    receipts[key].append((row, history, prefix_length, declarations.pop(key)))
            else:
                declarations.clear()

    counts = Counter(tool['tool_call_id'] for tool, _ in tools)
    for tool, inputs in tools:
        key = tool['tool_call_id']
        if not key:
            continue
        if counts[key] > 1 or len(requests[key]) > 1:
            warnings.append('ambiguous_tool_call')
            continue
        caller = result = None
        if requests[key]:
            caller, declaration = requests[key][0]
            if not _matches(declaration, tool, inputs):
                warnings.append('tool_declaration_mismatch')
                continue
        if receipts[key]:
            result, history, position, declaration = receipts[key][0]
            if not _matches(declaration, tool, inputs):
                warnings.append('tool_receipt_mismatch')
                continue
            if caller is None:
                caller = _request(calls, history[:position], history[position], result)
        for peer, field, kind in ((caller, 'request_call_id', 'invoked'), (result, 'receipt_call_id', 'returned')):
            if peer is not None:
                tool[field] = peer['call_id']
                peer['tools'].append({'tool_id': tool['tool_id'], 'kind': kind})
