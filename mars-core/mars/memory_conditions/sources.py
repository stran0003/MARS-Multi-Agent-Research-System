"""Adapt the project's existing library and current revision heads to evidence cards."""

from __future__ import annotations

from collections.abc import Iterator

from mars_memory.database import load_record


def _library(library: dict) -> Iterator[dict]:
    config = library['settings']
    for card in library['cards'].values():
        if card['tier'] == 'archive' or card['status'] in {'过时', '已合并'}:
            continue
        if card.get('task') not in (None, 'common', library['task']) and library['task']:
            continue
        stages = card['stages']
        if card['id'].startswith(tuple(config['analysis_only_prefixes'])):
            stages = ['analysis']
        yield {
            'id': card['id'],
            'kind': 'card',
            'title': card['title'],
            'body': card['card'],
            'source': card['path'],
            'version': card.get('version') or card['head'].get('version'),
            'stages': stages,
            'tags': card.get('tags', []),
            'status': card['status'],
            'confidence': card['confidence'],
        }


def _experiment(record: dict) -> dict:
    # Rendered cards can say “current conditions” or count seeds without naming them.
    # Keep actual observations distinct from planned protocol values.
    conditions = record['conditions']
    protocol = conditions.get('protocol', {})
    facts = list(conditions.get('observed_datasets') or record['results'].get('by_dataset', {}))
    external = record.get('external_evaluations', [])
    if seeds := conditions.get('observed_seeds') or sorted({r['seed'] for r in external if r.get('seed') is not None}):
        facts.append('seed ' + ', '.join(map(str, seeds)))
    steps = record['completion'].get('steps_done')
    if steps is None and record['completion']['status'] == 'completed':
        steps = protocol.get('steps')
    if steps:
        facts.append(f'{steps} steps')
    for key in ('split', 'keep'):
        value = protocol.get(key, protocol.get('parameters', {}).get(key))
        if value is not None:
            facts.append(f'{key} {value}')
    return {
        'kind': 'record',
        'candidate_id': record['candidate_id'],
        'title': ' · '.join(filter(None, [record['candidate_id'], record['direction']])),
        'body': ' · '.join(filter(None, [record['card'], *facts])),
        'tags': record['directions'],
        'source': record['task_id'] or record['source'],
    }


def _insight(record: dict) -> dict | None:
    legacy = record.get('legacy', {})
    if legacy.get('disabled') or legacy.get('status', 'valid') != 'valid':
        return None
    metadata = record.get('metadata', {})
    return {
        'kind': 'insight',
        'title': metadata.get('title') or ' · '.join(record.get('components', [])),
        'body': record['content'],
        'source': legacy.get('source') or record['source'],
        'version': metadata.get('version'),
        'tags': record.get('components', []),
    }


def project_rows(db, library: dict | None) -> Iterator[dict]:
    """One read-only projection, including historical insights, without constructing Store."""
    if library:
        yield from _library(library)
    for head in db.execute(
        "SELECT record_id FROM heads WHERE archived=0 AND folded=0 "
        "UNION ALL SELECT record_id FROM entity_heads WHERE kind='insight'"
    ):
        record = load_record(db, head[0])
        row = _insight(record) if record.get('kind') == 'insight' else _experiment(record)
        if row:
            # The UI selects a revision. Export references point to its stable upstream object.
            yield {**row, 'id': record['id'], 'object_id': record['object_id']}
