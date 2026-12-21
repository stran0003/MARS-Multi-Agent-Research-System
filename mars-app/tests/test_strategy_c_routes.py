"""Strategy C HTTP contracts use synthetic memory and never call a model."""

import json

from mars import api
from mars_app import artifacts
from test_commands import workspace as workspace


def test_proposal_and_run_views_keep_evidence_and_efficiency_fields(tmp_path):
    run = tmp_path / 'runs/synthetic'
    round_dir = run / 'step1/r0'
    round_dir.mkdir(parents=True)
    (run / 'contract.yaml').write_text('budget: {routes: 1}\n')
    table = {
        'text': 'Synthetic evidence',
        'rows': [
            {'kind': 'neighbour', 'sources': [{'object': 'X', 'revision': 'R', 'path': 'runs/memory/memory.sqlite#R'}]}
        ],
    }
    (round_dir / 'judged_proposals.json').write_text(json.dumps([{'proposal': {'id': 'P'}, 'evidence_table': table}]))
    (round_dir / 'ranking.json').write_text(json.dumps([{'id': 'P', 'score': 1, 'precheck': []}]))
    found = artifacts.approval(run, 'r0', [{'id': 'P'}], {'budget': {'routes': 1}})
    assert found['candidates'][0]['evidence_table'] == table
    efficiency = {'first_target_seconds': None, 'gpu_idle_ratio': None, 'target_candidates': 0}
    result = artifacts.detail(run, {'efficiency': efficiency, 'pipeline': []}, [])
    assert result['efficiency'] == efficiency and result['pipeline'] == []


def test_discussion_routes_forward_confirmation_without_starting_jobs(workspace, monkeypatch):
    client, roots, headers = workspace
    calls = []

    def turn(text='', *, id='', request_id='', project_root=None):
        calls.append(('turn', str(project_root), text))
        return {'id': id or 'discussion-synthetic', 'status': 'open', 'turns': []}

    def confirm(id, minutes, sections, *, actor='human', project_root=None):
        calls.append(('confirm', str(project_root), sections))
        return {'id': id, 'status': 'confirmed', 'minutes': minutes}

    monkeypatch.setattr(api, 'discussion', turn)
    monkeypatch.setattr(api, 'confirm_minutes', confirm)
    monkeypatch.setattr(api, 'start_run', lambda *a, **k: (_ for _ in ()).throw(AssertionError('Unexpected start')))
    response = client.post('/api/discussions', headers=headers[0], json={'text': 'Synthetic discussion'})
    assert response.status_code == 200 and calls[0][1] == str(roots[0])
    response = client.post(
        '/api/discussions/discussion-synthetic/confirm',
        headers=headers[0],
        json={'minutes': {}, 'sections': ['hypotheses']},
    )
    assert response.status_code == 200 and calls[1][1] == str(roots[0])
