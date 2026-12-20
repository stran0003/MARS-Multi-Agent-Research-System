import json
from dataclasses import asdict

import pytest
from mars_workbench.adapters.legacy_artifacts_io import Reader
from mars_workbench.adapters.memory_adapter import MemoryAdapter
from mars_workbench.adapters.trace_normalizer import read_jsonl, trace_page
from mars_workbench.domain.identity import ProjectId, RunId, RunRef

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
