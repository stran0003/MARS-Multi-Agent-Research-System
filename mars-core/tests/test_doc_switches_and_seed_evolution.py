"""Document injection, unseeded search and evolution from a distinct parent topology."""

import json
from pathlib import Path

import pytest
from mars import materials, pretrain, project, step1
from mars.context import Entry, prepare_call
from mars.run import Run
from mars.step2 import Evolver
from mars.workspace import git
from mars_memory import integration
from test_context import memory_run as memory_run  # noqa: PLC0414

ALL = dict.fromkeys(('context_sources', 'domain', 'implement'), True)


def test_document_permissions_are_intersected(toy):
    original = project.resolve(toy).binding['id']
    assert project.external_docs_settings(None) == ALL
    assert project.external_docs_settings({'external_docs': False}) == dict.fromkeys(ALL, False)
    contract = {'external_docs': {'domain': False, 'implement': True}}
    settings = project.research_settings(contract, {'external_docs': {'implement': False}})
    assert settings['external_docs'] == dict(ALL, domain=False, implement=False)
    assert 'external_docs' not in settings['unrecognized_fields']
    spec = materials.declaration(toy)
    materials.write(toy, dict(spec, external_docs=True))
    assert project.resolve(toy).binding['id'] == original
    materials.write(toy, dict(spec, external_docs={'unknown': False}))
    report, context = project.inspect(toy)
    assert context is None and 'external_docs' in report['checks'][-1]['message']


@pytest.mark.parametrize('invalid', [0, 'true', [], {'decide': True}, {'domain': 1}, {'implement': None}])
def test_invalid_document_settings(invalid):
    with pytest.raises(
        ValueError, match='external_docs 必须是布尔值或包含 context_sources/domain/implement 布尔开关的映射'
    ):
        project.research_settings({'external_docs': invalid}, {})


def test_document_switches_keep_base_and_seed_code(toy, monkeypatch):
    spec = materials.declaration(toy)
    for key in ('implement', 'decide'):
        spec['prompts'][key] = f'.mars/pack/prompts/{key}.md'
        (toy / spec['prompts'][key]).write_text(f'{key}-only', encoding='utf-8')
    seed = toy / 'seeds/alt_model.py'
    seed.parent.mkdir()
    seed.write_text('def alt(x): return x**3', encoding='utf-8')
    spec['seeds'] = [{'name': 'alt', 'file': 'seeds/alt_model.py', 'summary': 'cubic'}]
    materials.write(toy, spec)
    original = project.resolve(toy).binding['id']
    run = Run.open(toy / 'runs/docs', toy / 'tasks/research.yaml', project_root=toy)
    assert run.contract['execution']['binding_id'] == original
    assert any(c['kind'] == 'project_context' for c in run.kb.chunks)
    for key in spec['prompts']:
        assert run.prompt_text(key, '') == (toy / spec['prompts'][key]).read_text(encoding='utf-8')

    run.contract['external_docs'] = dict.fromkeys(ALL, False)
    run.refresh_kb()
    assert all(c['kind'] == 'baseline_code' for c in run.kb.chunks)
    assert {run.kernel.base / 'model.py', seed} <= {Path(c['source']) for c in run.kb.chunks}
    for key in spec['prompts']:
        assert '显式关闭' in run.prompt_text(key, '')
    monkeypatch.setattr(materials, 'image_messages', lambda *a, **kw: pytest.fail('image injection'))
    profile = run.llm.profile('strong')
    monkeypatch.setattr(run.llm, 'profile', lambda role: dict(profile, supports_images=True))
    run.llm._local.context_request = {
        'entries': [Entry('old', 'project_material', 'STALE_DOC', source='context/notes.md', required=True)],
        'project_material_ids': {c['id'] for c in run.kb.chunks},
    }
    packed, _ = prepare_call(run.llm, 'strong', [{'role': 'user', 'content': 'test'}], 'step1.propose', {})
    assert 'STALE_DOC' not in str(packed) and 'def alt' in str(packed)

    materials.write(toy, dict(spec, external_docs={'context_sources': False, 'domain': False}))
    restricted = Run.open(toy / 'runs/restricted', toy / 'tasks/research.yaml', project_root=toy)
    assert all(c['kind'] == 'baseline_code' for c in restricted.kb.chunks)
    assert '显式关闭' in restricted.prompt_text('decide', '')
    assert restricted.prompt_text('implement', '') == 'implement-only'


def test_analysis_memory_and_seed_facts_reach_model(memory_run, monkeypatch):
    run, peer = memory_run
    seed = {'name': 'alt', 'target': 'model.py', 'summary': 'cubic', 'file': 'alt.py'}
    run.kernel.cfg['seeds'] = [seed]
    (run.kernel.scope.root / 'alt.py').write_text('def unseen_seed(x): return x**3', encoding='utf-8')
    run.refresh_kb()
    evidence = {'checks': {'cost': {'ok': True}}, 'screen': {'clean': {'metrics': {'score': 123.45}}}}
    run.save('step2/SEED_alt/i1/record.json', {'evidence': evidence})
    quotas = []
    assemble = integration.stage_material

    def capture(root, stage, **kwargs):
        result = assemble(root, stage, **kwargs)
        if stage == 'analysis':
            quotas.append(kwargs.get('quota'))
            if result['quota']:
                result['text'] = 'direction:prior_operator'
        return result

    monkeypatch.setattr(integration, 'stage_material', capture)
    step1.analyze(run, 0)
    assert quotas == [0]
    prompt = json.dumps(peer.requests[-1]['messages'], ensure_ascii=False)
    assert 'direction:prior_operator' not in prompt
    assert 'sampleable_seeds' in prompt and '123.45' in prompt and 'unseen_seed' in prompt
    run.contract['memory'] = {'seed_analysis': True}
    step1.analyze(run, 1)
    assert quotas == [0, None]
    assert 'direction:prior_operator' in str(peer.requests[-1]['messages'])


def test_change_and_consistency_use_actual_parent(memory_run, monkeypatch):
    run, peer = memory_run
    kernel = run.kernel
    parent = 'cand/memory-seed-relu3'
    workdir = kernel.create_candidate('memory-seed-relu3', 'mars/base')
    for exponent in (3, 4):
        (workdir / 'model.py').write_text(f'def shallow(x):\n    return x**{exponent}\n', encoding='utf-8')
        git(workdir, 'add', 'model.py')
        tree = git(workdir, 'write-tree')
        revision = git(workdir, 'commit-tree', tree, '-p', 'HEAD', '-m', 'fixture')
        git(workdir, 'reset', '--soft', revision)
        if exponent == 3:
            workdir = kernel.create_candidate('memory-child', parent)

    kernel.cfg['editable_files'] = ['*.py']
    ev = Evolver(run)
    route = ev.new_route({'id': 'P00', 'proposal': {'id': 'P00', 'one_sentence': 'raise power'}})
    route.update(parent=parent, selected_parent={'id': 'memory-seed-relu3'})
    ev._task(route)
    prompt = str(peer.requests[-1]['messages'])
    assert parent in prompt and 'def shallow' in prompt and 'x**3' in prompt and 'x**4' not in prompt
    monkeypatch.setattr(pretrain, 'fast_check', lambda run, tag, payload, fallback: payload)
    payload = pretrain.consistency(run, workdir, {}, {}, {}, parent_ref=parent)
    assert payload['parent_ref'] == parent
    assert payload['diff'] == git(workdir, 'diff', parent, 'HEAD')
    assert '-    return x**3' in payload['diff'] and '+    return x**4' in payload['diff']
    fallback = pretrain.consistency(run, workdir, {}, {}, {}, parent_ref='cand/missing')
    assert fallback['parent_ref'] == 'mars/base'
    assert fallback['diff'] == git(workdir, 'diff', 'mars/base', 'HEAD')
