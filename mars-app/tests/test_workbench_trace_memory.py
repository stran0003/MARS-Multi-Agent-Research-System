import json
import os
import stat
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import quote

import pytest
from mars_workbench.adapters import trace_cache, trace_normalizer
from mars_workbench.adapters.legacy_artifacts_io import Reader
from mars_workbench.adapters.memory_adapter import MemoryAdapter
from mars_workbench.adapters.trace_normalizer import read_jsonl, trace_call_detail, trace_page
from mars_workbench.domain.identity import ProjectId, RunId, RunRef
from test_workbench_v1 import body, mount, write

REF = RunRef(ProjectId('plasma'), RunId('sweep'))


def write_lines(path, *records):
    path.write_text(''.join(json.dumps(row) + '\n' for row in records), encoding='utf-8')


def test_jsonl_keeps_physical_lines_and_complete_last_object(tmp_path):
    reader = Reader(tmp_path)
    assert read_jsonl(reader, 'events.jsonl') == []
    path = tmp_path / 'events.jsonl'
    path.write_bytes(b'{"x":1}\n{broken}\n{"x":2,"x":3}\n{"x":4}')
    assert read_jsonl(reader, path) == [(1, {'x': 1}), (4, {'x': 4})]
    assert reader.warnings == [
        'missing_file: events.jsonl',
        'corrupt_line: events.jsonl:2',
        'corrupt_line: events.jsonl:3',
    ]
    path.write_bytes(b'{"x":1}\n{"x":"\xe4\xb8')
    assert read_jsonl(reader, path) == [(1, {'x': 1})]
    assert reader.warnings[-1] == 'incomplete_tail: events.jsonl:2'


def test_incremental_calls_retry_only_provisional_tail(tmp_path):
    path = tmp_path / 'llm_calls.jsonl'
    (tmp_path / 'events.jsonl').touch()
    path.write_bytes(b'{"call_id":"a"}\r\n\n{"x":1,"x":2}\n{"call_id":"b')
    first = trace_page(tmp_path, REF)
    assert first.warnings == ['corrupt_line: llm_calls.jsonl:3', 'incomplete_tail: llm_calls.jsonl:4']
    assert first.data.total == 1
    with patch.object(trace_cache, '_parse', wraps=trace_cache._parse) as parse:
        reader = Reader(tmp_path)
        assert read_jsonl(reader, path) == [(1, {'call_id': 'a'})]
        assert reader.warnings == first.warnings
        parse.assert_not_called()
        with path.open('ab') as stream:
            stream.write(b'"}\n{"call_id":"c"}')
        second = trace_page(tmp_path, REF)
        assert [call.args[2] for call in parse.call_args_list] == [4, 5]
        assert second.warnings == first.warnings[:1]
        assert [(row['log_line'], row['call_id']) for row in second.data.calls] == [(1, 'a'), (4, 'b'), (5, 'c')]
        with path.open('ab') as stream:
            stream.write(b'\n')
        assert trace_page(tmp_path, REF).data.calls == second.data.calls
        assert parse.call_count == 3


def test_rewrite_truncate_and_replace_invalidate_trace(tmp_path):
    path = tmp_path / 'llm_calls.jsonl'
    (tmp_path / 'events.jsonl').touch()

    def ids():
        return [row['call_id'] for row in trace_page(tmp_path, REF).data.calls]

    write_lines(path, {'call_id': 'a'})
    assert ids() == ['a']
    changed = path.stat().st_mtime_ns + 2_000_000_000
    write_lines(path, {'call_id': 'b'})
    os.utime(path, ns=(changed, changed))
    assert ids() == ['b']
    write_lines(path, {'call_id': 'c'}, {'call_id': 'd'})
    assert ids() == ['c', 'd']
    write_lines(path, {'call_id': 'e'})
    assert ids() == ['e']
    replacement = tmp_path / 'replacement'
    write_lines(replacement, {'call_id': 'f'})
    replacement.replace(path)
    assert ids() == ['f']


@pytest.mark.parametrize('link', ['hardlink_to', 'symlink_to'])
def test_linked_log_cannot_reuse_cached_records(tmp_path, link, monkeypatch):
    path = tmp_path / 'llm_calls.jsonl'
    write_lines(path, {'call_id': 'private'})
    assert trace_page(tmp_path, REF).data.total == 1
    target = path.rename(tmp_path / 'original')
    try:
        getattr(path, link)(target)
    except OSError as error:
        if link != 'symlink_to' or getattr(error, 'winerror', None) != 1314:
            raise
        # Windows without Developer Mode: simulate only the reparse flag on
        # the original file, leaving its cached identity and timestamps intact.
        target.rename(path)
        original = Path.lstat

        def linked_info(file):
            info = original(file)
            if file == path:
                return SimpleNamespace(st_mode=info.st_mode, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
            return info

        monkeypatch.setattr(Path, 'lstat', linked_info)
    assert read_jsonl(Reader(tmp_path), path) == []
    result = trace_page(tmp_path, REF)
    assert result.data.total == 0
    assert 'missing_file: llm_calls.jsonl' in result.warnings


def test_concurrent_trace_reuses_index_and_unchanged_activities(tmp_path):
    trace_fixture(tmp_path)
    barrier = Barrier(5)

    def page(_):
        barrier.wait(timeout=10)
        return trace_page(tmp_path, REF)

    with patch.object(trace_normalizer, '_build_index', wraps=trace_normalizer._build_index) as build:
        with ThreadPoolExecutor(max_workers=5) as pool:
            pages = list(pool.map(page, range(5)))
        assert all(result.data.total == 3 for result in pages)
        build.assert_called_once()
    pages[0].data.calls.clear()
    assert len(trace_page(tmp_path, REF).data.calls) == 3
    with (tmp_path / 'events.jsonl').open('ab') as stream:
        stream.write(b'{"activity_id":"new"}\n')
    write_lines(tmp_path / 'activity/new.json', {'call_id': 'added'})
    with patch.object(Reader, 'load', autospec=True, side_effect=Reader.load) as load:
        result = trace_page(tmp_path, REF)
        assert result.data.total == 4
        assert [c.args[1] for c in load.call_args_list if c.args[1].startswith('activity/')] == ['activity/new.json']
        trace_call_detail(tmp_path, REF, 'c1')
        assert load.call_count == 2
    write_lines(tmp_path / 'activity/new.json', {'call_id': 'changed'})
    assert 'changed' in [row['call_id'] for row in trace_page(tmp_path, REF).data.calls]


def trace_fixture(root):
    (root / 'activity').mkdir()
    (root / 'context').mkdir()
    messages = [
        {'role': 'system', 'content': 'once'},
        {'role': 'user', 'content': 'skipme'},
        {'role': 'user', 'content': 'skipme'},
    ]
    declaration = {
        'role': 'assistant',
        'tool_calls': [{'id': 't1', 'function': {'name': 'measure', 'arguments': '{"k":1}'}}],
    }
    receipt = {'role': 'tool', 'tool_call_id': 't1', 'content': 'raw sample'}
    call = {
        'prompt': messages,
        'model': 'm',
        'call_id': 'c1',
        'output': declaration,
        'context_manifest': 'runs/sweep/context/scope.json',
    }
    manifest = {'entries': [{'kind': 'evidence', 'content': 'skipme'}]}
    (root / 'context/scope.json').write_text(json.dumps(manifest), encoding='utf-8')
    (root / 'activity/request.json').write_text(
        json.dumps({'inputs': {'messages': messages, 'context_manifest': 'context/scope.json'}}), encoding='utf-8'
    )
    write_lines(
        root / 'events.jsonl',
        {'stage': 'activity', 'activity_id': 'request', 'model': 'm', 'subject': 'Candidate title'},
        {
            'stage': 'activity',
            'activity_id': 'measure-1',
            'tag': 'tool.measure',
            'tool_call_id': 't1',
            'inputs': {'k': 1},
        },
    )
    after = [*messages, declaration, receipt]
    write_lines(
        root / 'llm_calls.jsonl',
        {'event': 'model_request', 'role': 'lead'},
        call,
        {'model': 'm', 'call_id': 'c2', 'prompt': after},
        {'model': 'm', 'prompt': [*after, {'role': 'assistant', 'content': 'again'}]},
    )


def test_trace_joins_before_paging_and_measures_context_without_returning_messages(tmp_path):
    trace_fixture(tmp_path)
    first = trace_page(tmp_path, REF, limit=1)
    assert not first.warnings
    assert first.next_cursor == 1 and first.data.total == 3
    call = first.data.calls[0]
    assert call['activity_id'] == 'request'
    assert call['subject'] == 'Candidate title'
    assert call['call_id'] == 'c1'
    assert call['tools'] == [{'tool_id': 'measure-1', 'kind': 'invoked'}]
    assert call['context']['role_shares'] == {'system': 0.25, 'user': 0.75}
    assert call['context']['duplicate_messages'] == [{'first': 1, 'repeat': 2, 'chars': 6}]
    assert call['context']['duplicate_materials'] == [{'kind': 'evidence', 'copies': 2, 'chars': 6}]
    second = trace_page(tmp_path, REF, cursor=first.next_cursor)
    assert second.next_cursor is None
    assert second.data.tools == first.data.tools
    tool = second.data.tools[0]
    assert (tool['request_call_id'], tool['receipt_call_id']) == ('c1', 'c2')
    assert second.data.calls[0]['tools'] == [{'tool_id': 'measure-1', 'kind': 'returned'}]
    assert second.data.calls[1]['tools'] == []
    assert second.data.calls[1]['call_id'] == 'log:4'
    assert second.data.calls[1]['subject'] == ''
    assert not any(item in json.dumps(asdict(second)) for item in ('skipme', 'raw sample'))


def test_call_endpoint_matches_paged_duplicate_id_and_keeps_payloads_off_the_list(tmp_path, monkeypatch):
    root = tmp_path / 'lab'
    run = root / 'runs/sweep'
    write(root / '.mars/project.yaml', {'schema_version': 2, 'name': 'Lab'})
    write(run / 'contract.yaml', {'title': 'Test'})
    write_lines(run / 'events.jsonl')
    error = '请求失败' * 150
    failed = {
        'call_id': 'a/b#1',
        'role': 'lead',
        'tag': 'confirm',
        'model': 'm',
        'ts': 2,
        'ok': False,
        'error': error,
        'messages': [{'role': 'system', 'content': 'rules'}, {'role': 'user', 'content': 'question'}],
        'output': {'answer': '结果'},
        'reasoning_content': 'review evidence',
    }
    write_lines(run / 'llm_calls.jsonl', {'call_id': 'a/b#1', 'ts': 3, 'prompt': 'earlier in log'}, failed)
    client, prefix = mount(root, tmp_path, monkeypatch)
    url = prefix + '/runs/sweep/trace'
    page = body(client.get(url + '?limit=1'))['data']
    row = page['calls'][0]
    assert row['call_id'] == 'a/b#1:2' and row['error'] == error[:400] and row['status'] == 'failed'
    assert not any(value in json.dumps(page) for value in ('rules', 'question', 'answer', 'review evidence'))
    response = body(client.get(url + '/calls/' + quote(row['call_id'], safe='')))
    assert response['completeness'] == 'partial' and response['warnings'] == ['duplicate_call_id']
    detail = response['data']
    for key in ('call_id', 'role', 'tag', 'model', 'status'):
        assert detail[key] == row[key]
    assert detail['error'] == error and detail['prompt'] == failed['messages']
    assert json.loads(detail['output']) == failed['output'] and detail['reasoning'] == 'review evidence'
    assert detail['raw'] == {**failed, 'log_line': 2} and not detail['truncated']
    body(client.get(url + '/calls/missing'), 404)


def test_detail_preserves_joined_activity_and_generated_log_keys(tmp_path):
    trace_fixture(tmp_path)
    joined = trace_call_detail(tmp_path, REF, 'c1').data
    assert joined['raw']['activity_id'] == 'request'
    assert joined['prompt'][0] == {'role': 'system', 'content': 'once'}
    assert json.loads(joined['output'])['role'] == 'assistant'
    assert joined['error'] == joined['reasoning'] == ''
    assert trace_call_detail(tmp_path, REF, 'log:4').data['prompt'][-1]['content'] == 'again'


def test_detail_caps_individual_display_blocks_only_above_limit(tmp_path):
    large = '文' * 200_001
    write_lines(
        tmp_path / 'llm_calls.jsonl',
        {'prompt': large[:-1], 'reasoning': 'recorded'},
        {'prompt': [{'role': 'user', 'content': large}], 'output': large},
    )
    first = trace_call_detail(tmp_path, REF, 'log:1').data
    assert first['prompt'] == large[:-1] and not first['truncated'] and first['reasoning'] == 'recorded'
    second = trace_call_detail(tmp_path, REF, 'log:2').data
    assert second['truncated'] and second['output'] == large[:-1] and second['raw']['output'] == large
    assert second['prompt'] == [{'role': 'user', 'content': large[:-1], 'truncated': True}]


def test_no_speculative_tool_link_or_renumbering_on_damaged_logs(tmp_path):
    trace_fixture(tmp_path)
    with (tmp_path / 'events.jsonl').open('ab') as stream:
        stream.write(b'{"activity_id":"other","tag":"tool.measure","tool_call_id":"t1"}\n')
    with (tmp_path / 'llm_calls.jsonl').open('ab') as stream:
        stream.write(b'broken\n{"call_id":')
    result = trace_page(tmp_path, REF)
    assert result.warnings == [
        'corrupt_line: llm_calls.jsonl:5',
        'incomplete_tail: llm_calls.jsonl:6',
        'ambiguous_tool_call',
    ]
    assert all(not row['tools'] for row in result.data.calls)
    assert result.data.calls[-1]['call_id'] == 'log:4'


class MemoryAPI:
    def memory_query(self, *, limit, offset):
        return {
            'items': [{'id': 'rev', 'object_id': 'test', 'card': 'energy gain'}],
            'summary': {'metrics': ['energy']},
        }

    def memory_read(self, layer, *, id):
        assert layer == 'record' and id == 'rev'
        return {'conditions': {'observed_seeds': [2], 'protocol': {'seeds': [2, 3]}}}

    def memory_objects(self, *, kind, limit, offset):
        assert kind == 'insight'
        return {
            'items': [
                {'id': 'i', 'content': 'gain', 'metadata': {'stages': ['summary']}},
                {'id': 'j', 'content': 'obsolete', 'legacy': {'disabled': True}},
            ],
        }


def test_screening_respects_observed_conditions_stage_and_indivisible_blocks(tmp_path):
    memory = MemoryAdapter(lambda _: tmp_path, lambda _: MemoryAPI())
    pid = REF.project_id
    assert memory.memory(pid).data.summary == {'metrics': ['energy'], 'total': 2}
    rejected = memory.screen(pid, {'conditions': {'seed': 3}, 'include_ids': ['test']}).data.screening
    assert not rejected['selected']
    assert rejected['skipped'][0]['reason'] == 'condition_mismatch'
    for query in ('seed 3', '种子：3', 'seed=3 energy'):
        mismatch = memory.screen(pid, {'query': query, 'include_ids': ['test']}).data.screening
        assert not mismatch['selected'] and not mismatch['alternatives']
        assert mismatch['skipped'][0]['gaps'] == ['seed']
    with pytest.raises(ValueError, match='条件冲突'):
        memory.screen(pid, {'query': 'seed=3', 'conditions': {'seed': 2}})
    accepted = memory.screen(pid, {'conditions': {'seed': 2}, 'query': 'energy'}).data.screening
    assert accepted['selected'] == [{'id': 'test', 'reason': 'matched'}]
    assert accepted['used'] == len('[test] energy gain')
    small = memory.screen(pid, {'budget': accepted['used'] - 1, 'include_ids': ['i']}).data.screening
    assert not small['text']
    assert {row['reason'] for row in small['skipped']} == {'condition_mismatch', 'over_budget'}
    combined = memory.screen(pid, {'stage': 'summary', 'include_ids': ['i']}).data.screening
    assert combined['text'] == '[i] gain\n\n[test] energy gain'
    assert combined['used'] == len(combined['text'])
    for reference in combined['package']['references']:
        block = combined['text'][reference['start'] : reference['end']]
        assert block.startswith(f"[{reference['objects'][0]}] ")
    with pytest.raises(ValueError, match='冲突'):
        memory.screen(pid, {'include_ids': ['i'], 'exclude_ids': ['i']})
    assert not list(tmp_path.iterdir())


def test_run_receipts_never_backfill_from_current_project_memory(tmp_path):
    memory = MemoryAdapter(lambda _: tmp_path, lambda _: pytest.fail('read live memory'))
    assert memory.memory_snapshot(REF).warnings == ['memory_snapshot_unavailable']
    (tmp_path / 'context').mkdir()
    receipt = {'tag': 'model', 'memory': {'text': 'frozen'}, 'messages': [{'content': 'private'}]}
    (tmp_path / 'context/ref.json').write_text(json.dumps(receipt), encoding='utf-8')
    result = memory.memory_snapshot(REF)
    assert result.data.snapshots[0]['package']['text'] == 'frozen'
    assert 'private' not in json.dumps(asdict(result))
