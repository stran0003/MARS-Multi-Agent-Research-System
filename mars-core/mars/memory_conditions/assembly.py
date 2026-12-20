"""Stage-specific, indivisible evidence blocks and upstream assembly references."""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable

from .recall import evidence_scope, rank_evidence

STAGES = ('proposal', 'coding', 'screening', 'validation', 'summary')


def _frame(item: dict) -> str:
    heading = ' · '.join(str(item[k]) for k in ('title', 'status', 'confidence') if item.get(k))
    label = f'【{heading}】' if heading else ''
    version = str(item.get('version') or '').removeprefix('v')
    revision = f' v{version}' if version else ''
    source = item.get('source', '')
    return f"{label}{item['body']}\n{source} [{item['id']}{revision}]".strip()


def _pack(stage: str, rows: Iterable[dict], budget: int) -> tuple[dict, list, list]:
    if stage not in STAGES:
        raise ValueError('未知记忆阶段')
    if type(budget) is not int or not 1 <= budget <= 100000:
        raise ValueError('字符预算须为 1–100000')
    parts, references, selected, skipped = [], [], [], []
    used = 0
    for row in rows:
        block = _frame(row)
        start = used + (2 if parts else 0)
        end = start + len(block)
        if end > budget:
            skipped.append(dict(row, reason='over_budget'))
            continue
        parts.append(block)
        selected.append(row)
        references.append(
            {
                'start': start,
                'end': end,
                'objects': [row.get('object_id') or row['id']],
                'kind': row.get('kind', 'card'),
                'precision': 'card',
                'topics': row.get('tags', []),
                'comparison_text': row['body'],
                'card': row['body'][:180],
            }
        )
        used = end
    package = {
        'stage': stage,
        'quota': budget,
        'chars': used,
        'text': '\n\n'.join(parts),
        'references': references,
        'nearest': [r['object_id'] for r in selected if r.get('kind') == 'record' and r.get('object_id')],
        'index': '',
        'model_calls': 0,
    }
    return package, selected, skipped


def build_stage_package(stage: str, rows: Iterable[dict], budget: int = 800) -> dict:
    """Pack reviewed cards in order, using mars.api.assemble_memory's response schema."""
    ready, _ = _prepare(rows, stage)
    return _pack(stage, ready, budget)[0]


def _prepare(rows: Iterable[dict], stage: str) -> tuple[list[dict], list[dict]]:
    ready, skipped = [], []
    for raw in rows:
        row = {
            **raw,
            'kind': raw.get('kind', 'card'),
            'title': str(raw.get('title') or raw.get('candidate_id') or ''),
            'source': str(raw.get('source') or raw.get('path') or ''),
            'body': str(raw.get('body') or raw.get('card') or raw.get('content') or '').strip(),
            'tags': [tag for tag in raw.get('tags') or [] if isinstance(tag, str)],
        }
        if not row['body']:
            skipped.append(dict(row, reason='insufficient_evidence', matched=[], gaps=[]))
        elif row.get('stages') and stage not in row['stages']:
            skipped.append(dict(row, reason='condition_mismatch', matched=[], gaps=row['stages']))
        else:
            ready.append(row)
    return ready, skipped


def find_alternatives(query: str, rows: Iterable[dict], *, stage: str = 'proposal') -> list[dict]:
    """Find reviewable suggestions only when no direct answer exists."""
    return screen_memory(query, rows, stage=stage)['alternatives']


def screen_memory(
    query: str,
    rows: Iterable[dict],
    *,
    stage: str = 'proposal',
    budget: int = 800,
    include_ids: Iterable[str] = (),
    exclude_ids: Iterable[str] = (),
) -> dict:
    """Screen before applying human choices. No option can override a hard condition or the quota."""
    if not isinstance(query, str) or not query.strip() or len(query) > 4000:
        raise ValueError('查询应为 1–4000 字')
    query = query.strip()
    included, excluded = set(include_ids), set(exclude_ids)
    if included & excluded:
        raise ValueError('记忆选择冲突')
    candidates, skipped = _prepare(rows, stage)
    direct, hints, rejected = rank_evidence(query, candidates, included)
    skipped.extend(
        dict(row, reason='excluded') if row['id'] in excluded and row['reason'] == 'criterion_conflict' else row
        for row in rejected
    )
    alternatives, ranked, seen = [], [], set()
    # Manual selections have first claim on the budget, never on scientific eligibility.
    for row in sorted(direct + hints, key=lambda item: item['id'] not in included):
        key = (evidence_scope(row), unicodedata.normalize('NFC', row['body']).removesuffix('。'), row.get('outcome'))
        if key in seen:
            skipped.append(dict(row, reason='duplicate'))
            continue
        seen.add(key)
        if row['id'] in excluded:
            skipped.append(dict(row, reason='excluded'))
        elif row['id'] in included:
            ranked.append(dict(row, reason='manual'))
        elif row['reason'] == 'alternative':
            alternatives.append(row)
        else:
            ranked.append(row)
    package, selected, overflow = _pack(stage, ranked, budget)
    return {
        'query': query,
        'stage': stage,
        'budget': budget,
        'used': package['chars'],
        'text': package['text'],
        'selected': selected,
        'alternatives': alternatives,
        'skipped': skipped + overflow,
        'package': package,
    }
