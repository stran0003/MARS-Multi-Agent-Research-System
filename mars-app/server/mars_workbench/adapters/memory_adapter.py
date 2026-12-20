"""Project memory is the current kernel projection. Run memory is frozen evidence."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from ..domain.identity import ProjectId, RunRef
from ..domain.models import MemorySnapshot, MemoryView, Projection
from .legacy_artifacts_io import Reader, obj, rows


def _catalogue(query: Callable, **filters) -> tuple[list[dict], dict]:
    entries, offset = [], 0
    while True:
        page = query(limit=100, offset=offset, **filters)
        entries.extend(rows(page.get('items')))
        following = page.get('next_offset')
        if following is None:
            return entries, obj(page.get('summary'))
        if type(following) is not int or following <= offset:
            raise ValueError('Invalid memory cursor')
        offset = following


def _entry(record: dict, kind: str) -> dict:
    metadata = obj(record.get('metadata'))
    return {
        'id': record.get('object_id') or record.get('id'),
        'revision': record.get('id'),
        'kind': kind,
        'candidate_id': record.get('candidate_id'),
        'task_id': record.get('task_id'),
        'title': metadata.get('title') or record.get('direction') or record.get('candidate_id') or '',
        'body': record.get('card') or record.get('content') or '',
        'tags': record.get('directions') or record.get('components') or [],
        'stages': record.get('stages') or metadata.get('stages') or [],
        'conditions': {
            **obj(metadata.get('conditions')),
            **obj(record.get('conditions')),
            **{k: record[k] for k in ('condition_fingerprint', 'change_signature') if record.get(k)},
        },
    }


def _coordinates(record: dict) -> dict:
    """Never turn the set of scheduled seeds into measured evidence."""
    conditions = obj(record.get('conditions'))
    protocol = obj(conditions.get('protocol'))
    facts = {**obj(protocol.get('parameters')), **protocol, **conditions}
    for name in ('seed', 'dataset'):
        field = name + 's'
        observed = conditions.get('observed_' + field)
        facts[field] = facts[name] = observed if observed is not None else conditions.get(name)
    completion = obj(record.get('completion'))
    if completion.get('steps_done') is not None:
        facts['steps'] = completion['steps_done']
    elif completion.get('status') != 'completed':
        facts.pop('steps', None)
    return {name: value for name, value in facts.items() if not isinstance(value, dict)}


def _matches(actual, expected) -> bool:
    if isinstance(actual, list):
        return any(_matches(item, expected) for item in actual)
    if type(actual) in (int, float) and type(expected) in (int, float):
        return actual == expected
    return actual is not None and str(actual).casefold() == str(expected).casefold()


def _criteria(options: dict) -> tuple[dict, list[str]]:
    """Parse explicit coordinates separately from search terms, including in manual selections."""
    conditions = dict(options.get('conditions', {}))

    def coordinate(match):
        name, value = match.group(1).casefold(), match.group(2)
        name = {'种子': 'seed', '切分': 'split', '步数': 'steps'}.get(name, name)
        if name in conditions and not _matches(conditions[name], value):
            raise ValueError('记忆筛查条件冲突')
        conditions[name] = value
        return ' '

    query = options.get('query', '')
    terms = re.sub(r'(\w+)\s*=\s*([-\w.]+)', coordinate, query)
    pattern = r'(\bseed\b|\bsplit\b|\bsteps\b|种子|切分|步数)\s*[:：]?\s*(\d+)'
    terms = re.sub(pattern, coordinate, terms, flags=re.IGNORECASE)
    return conditions, re.findall(r'\w+', terms.casefold())


def _screen(entries: list[dict], options: dict, conditions: dict, terms: list[str]) -> dict:
    stage = options.get('stage', 'proposal')
    if stage not in {
        'director',
        'analysis',
        'proposal',
        'critique',
        'review',
        'coding',
        'screening',
        'validation',
        'summary',
        'prediction',
    }:
        raise ValueError('未知记忆阶段')
    budget = options.get('budget', 800)
    if type(budget) is not int or not 0 <= budget <= 100000:
        raise ValueError('记忆预算应为 0–100000 字')
    included, excluded = (set(options.get(field, ())) for field in ('include_ids', 'exclude_ids'))
    if included & excluded:
        raise ValueError('记忆选择冲突')
    query = options.get('query', '').strip()
    selected, skipped, alternatives, blocks, references = [], [], [], [], []
    used = 0
    for entry in sorted(entries, key=lambda item: item['id'] not in included):
        key, body = entry['id'], entry['body']
        facts = {'candidate_id': entry['candidate_id'], 'task_id': entry['task_id'], **entry['conditions']}
        gaps = [k for k, v in conditions.items() if not _matches(facts.get(k), v)]
        reason = None
        if key in excluded:
            reason = 'excluded'
        elif not isinstance(body, str) or not body.strip():
            reason = 'insufficient_evidence'
        elif gaps or (entry['stages'] and stage not in entry['stages']):
            reason = 'condition_mismatch'
        if reason:
            skipped.append({'id': key, 'reason': reason, 'gaps': gaps})
            continue
        corpus = f"{entry['title']} {body} {entry['tags']}".casefold()
        if key not in included and terms and not all(term in corpus for term in terms):
            if any(term in corpus for term in terms):
                alternatives.append({'id': key, 'reason': 'partial_match'})
            else:
                skipped.append({'id': key, 'reason': 'irrelevant'})
            continue
        block = f'[{key}] {body}'
        start = used + (2 if blocks else 0)
        end = start + len(block)
        if end > budget:
            skipped.append({'id': key, 'reason': 'over_budget'})
            continue
        used = end
        blocks.append(block)
        selected.append({'id': key, 'reason': 'manual' if key in included else 'matched'})
        references.append({'objects': [key], 'kind': entry['kind'], 'precision': 'card', 'start': start, 'end': end})
    text = '\n\n'.join(blocks)
    return {
        'query': query,
        'conditions': conditions,
        'stage': stage,
        'budget': budget,
        'used': used,
        'text': text,
        'selected': selected,
        'alternatives': alternatives,
        'skipped': skipped,
        'package': {
            'stage': stage,
            'quota': budget,
            'chars': used,
            'text': text,
            'references': references,
            'model_calls': 0,
        },
    }


@dataclass(frozen=True, slots=True)
class MemoryAdapter:
    run_path: Callable[[RunRef], Path]
    api_for: Callable[[ProjectId], Any]

    def _read(self, pid: ProjectId, *, detailed: bool = False) -> Projection[MemoryView]:
        api = self.api_for(pid)
        if api is None or not hasattr(api, 'memory_query'):
            return Projection(MemoryView(pid, [], {}), ['memory_projection_unavailable'])
        try:
            experiments, summary = _catalogue(api.memory_query)
            entries = [_entry(record, 'experiment') for record in experiments]
            if detailed:
                for item in entries:
                    record = api.memory_read('record', id=item['revision'])
                    item['conditions'].update(_coordinates(record))
            if hasattr(api, 'memory_objects'):
                insights, _ = _catalogue(api.memory_objects, kind='insight')
                for insight in insights:
                    legacy = obj(insight.get('legacy'))
                    if not legacy.get('disabled') and legacy.get('status', 'valid') == 'valid':
                        entries.append(_entry(insight, 'insight'))
        except (OSError, ValueError, sqlite3.Error, yaml.YAMLError):
            return Projection(MemoryView(pid, [], {}), ['memory_projection_unreadable'])
        return Projection(MemoryView(pid, entries, {**summary, 'total': len(entries)}))

    def memory(self, project_id: ProjectId) -> Projection[MemoryView]:
        return self._read(project_id)

    def screen(self, project_id: ProjectId, options: dict) -> Projection[MemoryView]:
        conditions, terms = _criteria(options)
        result = self._read(project_id, detailed=bool(conditions))
        data = result.data
        screening = _screen(data.entries, options, conditions, terms)
        return Projection(MemoryView(project_id, data.entries, data.summary, screening), result.warnings)

    def memory_snapshot(self, ref: RunRef) -> Projection[MemorySnapshot]:
        reader = Reader(self.run_path(ref))
        snapshots = []
        frozen = reader.load('memory_library/snapshot.json')
        if isinstance(frozen, dict):
            snapshots.append(
                {'kind': 'library', 'configured': frozen.get('configured'), 'manifest': frozen.get('manifest')}
            )
        directory = reader.root / 'context'
        if reader.permitted(directory, directory=True):
            for path in sorted(directory.glob('*.json')):
                receipt = obj(reader.load(path))
                package = obj(receipt.get('memory'))
                delivered = [
                    item
                    for item in rows(receipt.get('entries'))
                    if str(item.get('kind', '')).startswith('memory_library_')
                    and item.get('precision') in ('full', 'card', 'index')
                ]
                if package or delivered:
                    snapshots.append(
                        {
                            'kind': 'context',
                            'context_id': path.stem,
                            'tag': receipt.get('tag'),
                            'role': receipt.get('role'),
                            'package': package,
                            'entries': delivered,
                        }
                    )
        if not snapshots:
            reader.warnings.append('memory_snapshot_unavailable')
        return Projection(MemorySnapshot(ref, snapshots), reader.warnings)
