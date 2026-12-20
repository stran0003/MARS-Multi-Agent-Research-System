"""Opt-in evolution policies with a temporary project and the synthetic model fixture."""

from types import SimpleNamespace

import pytest
import yaml
from mars import graph, holdout, strategy
from mars.step2 import Evolver
from test_configonly import configured as configured  # noqa: PLC0414 - pytest fixture
from test_strategy_a import fresh


@pytest.mark.parametrize('key', ['continuous_evolution', 'defer_holdout', 'verify_only_frontier'])
def test_evolution_switches_are_strict_and_opt_in(key):
    for saved in ({}, {'strategy': {'version': 1}}):
        assert strategy.policy(SimpleNamespace(contract=saved))[key] is False
    contract = {'strategy': {key: True}}
    strategy.freeze(contract)
    assert strategy.policy(SimpleNamespace(contract=contract))[key] is True
    with pytest.raises(ValueError, match=key):
        strategy.validate({'strategy': {key: 1}})


def test_coding_policy_excludes_reserved_and_overlapping_roots(configured, monkeypatch):
    root = configured[0].kernel.scope.root
    manifest = root / '.mars/project.yaml'
    spec = yaml.safe_load(manifest.read_text(encoding='utf-8'))
    for name, flags in (
        ('secret', {'private': True}),
        ('sealed', {'holdout': True}),
        ('tagged', {'tags': ['holdout']}),
        ('reserved', {'tags': ['final']}),
    ):
        path = root / name / 'sample.mat'
        path.parent.mkdir()
        path.write_bytes(b'fixture')
        spec['datasets'].append({'name': name, 'data': str(path), **flags})
    spec['datasets'].append({'name': 'alias', 'data': 'secret/sample.mat'})
    manifest.write_text(yaml.safe_dump(spec), encoding='utf-8')
    run = fresh(configured, monkeypatch, 'isolated')
    run.contract['strategy']['holdout'] = False
    run.contract['budget']['holdout'] = {'datasets': ['tag:final']}
    evolver = Evolver(run)
    workdir, runtime = run.kernel.base, run.path('coding')
    allowed = evolver.coding_policy(workdir, runtime)
    assert allowed.decide({'path': str(root / 'data/clean.csv')})[0]
    for name in ('secret', 'sealed', 'tagged', 'reserved'):
        assert root / name not in allowed.roots
        assert not allowed.decide({'path': str(root / name / 'sample.mat')})[0]
    run.contract['execution']['isolate_data'] = True
    isolated = evolver.coding_policy(workdir, runtime)
    assert not isolated.decide({'path': str(root / 'data/clean.csv')})[0]
    assert {workdir, runtime, run.kernel.pack} <= set(isolated.roots)


def test_continuous_success_advances_and_respects_limits(configured, monkeypatch):
    run, _, route, *_ = configured
    monkeypatch.setattr(graph, '_run', lambda config: run)
    monkeypatch.setattr(run, 'distill', lambda *args, **kwargs: None)
    monkeypatch.setattr(Evolver, 'margins', lambda self: [])
    run.contract['budget'].update(max_rounds=3, max_families=3)
    route.update(status='success', success={'branch': 'cand/confirmed'})
    state = {'routes': [route], 'evolution_round': 1}
    assert graph.node_summary(state, {})['stop_reason'] == 'expected_confirmed'
    run.contract['strategy']['continuous_evolution'] = True
    assert 'stop_reason' not in graph.node_summary(state, {})
    assert graph.after_evolve(state, {}) == 'restart'
    refined = graph.node_summary({**state, 'mode': 'refine'}, {})['routes'][0]
    assert refined['status'] == 'active' and refined['success'] == route['success']
    state['routes'].append({**route, 'id': 'F2', 'status': 'active', 'success': None})
    assert graph.after_evolve(state, {}) == 'evolve'
    assert graph.node_summary({**state, 'evolution_round': 3}, {})['stop_reason'] == 'budget:rounds'
    run.contract['budget']['max_families'] = 2
    for status in ('refuted', 'stopped'):
        state['routes'][1]['status'] = status
        assert graph.after_evolve(state, {}) == 'restart'
        assert graph.node_summary(state, {})['stop_reason'] == 'budget:families'
    state['routes'].append({**route, 'id': 'F3', 'status': 'paused', 'success': None})
    assert graph.after_evolve(state, {}) == 'wait'
    run.save('control.json', {'stop': True})
    assert graph.after_evolve(state, {}) == 'finish'


def test_deferred_holdout_finishes_confirm_without_reading_reserved_data(configured, monkeypatch):
    manifest = configured[0].kernel.scope.root / '.mars/project.yaml'
    spec = yaml.safe_load(manifest.read_text(encoding='utf-8'))
    spec['datasets'].append({**spec['datasets'][0], 'name': 'held', 'tags': ['holdout']})
    manifest.write_text(yaml.safe_dump(spec), encoding='utf-8')
    run = fresh(configured, monkeypatch, 'deferred')
    run.contract['strategy'].update(defer_holdout=True, verify_only_frontier=True)
    evolver = Evolver(run)
    route = evolver.new_route({'id': 'F1', 'proposal': configured[2]['proposal']})
    with monkeypatch.context() as patch:
        patch.setattr(holdout, 'evaluate', lambda *args: pytest.fail('automatic holdout'))
        evolver.step(route)
    record = route['history'][0]
    assert record['finalized'] and record['evidence']['confirm']['passed']
    assert 'holdout' not in record['evidence'] and 'holdout_qualified_at' not in record
    assert graph.after_verify({'routes': [route]}) == 'summary'
    assert route['status'] == 'active' and record['result_level'] == 'not_reached'
    assert evolver.archive.summary()['frontier'][0]['stage'] == 'confirm'
    assert holdout.evaluate(evolver, route, record)['passed']


def test_strict_frontier_clears_screen_flags_and_filters_scheduled_parents(configured, monkeypatch):
    run, evolver, route, *_ = configured
    archive = evolver.archive
    for name, stage, vector in (
        ('noise', 'screen', [-9, -9]),
        ('bad', 'verify', [-8, -8]),
        ('verified', 'verify', [1, 0]),
        ('confirmed', 'confirm', [0, 1]),
    ):
        archive.store.record_candidate(
            name,
            family=route['id'],
            stage=stage,
            details={'run': run.run_dir.name, 'feasible': name != 'bad', 'vector': vector},
        )
    assert [c['id'] for c in archive.summary()['frontier']] == ['noise']
    run.contract['strategy']['verify_only_frontier'] = True
    assert {c['id'] for c in archive.summary()['frontier']} == {'verified', 'confirmed'}
    assert {c['id'] for c in archive.candidates() if c['frontier']} == {'verified', 'confirmed'}
    run.save('control.json', {'continue': [{'request': 'retry', 'candidate': 'noise'}]})
    run.contract['budget']['routes'] = 3
    monkeypatch.setattr(evolver, 'step', lambda *args, **kwargs: None)
    evolver.round([route])
    slots = run.load('step2/rounds/r1.json')
    ids = {parent['id'] for slot in slots for parent in (slot['merge'] or [slot['parent']])}
    assert {cid for cid in ids if not cid.startswith('baseline:')} == {'verified', 'confirmed'}
