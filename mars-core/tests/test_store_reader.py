"""Public kernel queries preserve archive bytes, timestamps and the absence of files."""

import json
import os
import sqlite3
import time
from pathlib import Path

import pytest
from mars import api, jobs
from mars.store import Store, StoreReader


def snapshot(root):
    return {
        path.relative_to(root): (path.stat().st_mtime_ns, path.read_bytes() if path.is_file() else None)
        for path in root.rglob('*')
    }


def test_queries_never_create_runs_or_materialize_legacy_history(tmp_path):
    assert api.list_runs(project_root=tmp_path) == []
    assert api.experiments(project_root=tmp_path) == []
    assert api.memory_query(project_root=tmp_path)['total'] == 0
    assert not list(tmp_path.iterdir())

    run = tmp_path / 'runs/old'
    folder = run / 'step2/A/i1'
    folder.mkdir(parents=True)
    (run / 'contract.yaml').write_text('budget: {screen: {seeds: [3]}}')
    (run.parent / 'history.jsonl').write_text('{"run":"old","route":"A","iteration":1,"change":"new"}\n')
    (run / 'llm_calls.jsonl').write_text('{"role":"reviewer","model":"test","call_id":"c"}\n{"role":')
    (folder / 'record.json').write_text(
        '{"iteration":1,"task":{},"evidence":{"screen":{"eval":{"metrics":{"accuracy":0.8}}}}}'
    )
    (folder / 'codingagent').mkdir()
    (folder / 'codingagent/codingagent.jsonl').write_text('')
    before = snapshot(tmp_path)
    for _ in range(2):
        assert api.list_runs(project_root=tmp_path)[0]['run_id'] == 'old'
        measurement = api.experiments(project_root=tmp_path)[0]
        assert api.experiment(measurement['id'], project_root=tmp_path) == measurement
        assert measurement['metrics'] == {'accuracy': 0.8} and measurement['seed'] == 3
        assert api.archive('calls', project_root=tmp_path)[0]['id'] == 'c'
        assert api.archive('candidates', project_root=tmp_path)[0]['summary'] == 'new'
        assert api.insights(project_root=tmp_path) == []
        assert api.codingagent_summary('old', 'A', 1, project_root=tmp_path)['turns'] == []
        with StoreReader(tmp_path).connection() as db, pytest.raises(sqlite3.OperationalError, match='readonly'):
            db.execute('DELETE FROM candidates')
        assert snapshot(tmp_path) == before


def test_existing_wal_archives_and_derived_columns_are_read_without_sidecars(tmp_path):
    store = Store(tmp_path)
    ident = store.record_experiment({'dataset': 'test', 'ok': True})
    store.save_derived('count', {ident: 5}, {'script': 'calc.py'})
    before = snapshot(tmp_path)
    for _ in range(2):
        assert api.experiment(ident, project_root=tmp_path)['derived'] == {'count': 5}
        assert api.memory_query(project_root=tmp_path)['total'] == 1
        with StoreReader(tmp_path).connection() as db, pytest.raises(sqlite3.OperationalError, match='readonly'):
            db.execute('DELETE FROM candidates')
        assert snapshot(tmp_path) == before


def test_live_writer_commits_are_visible_to_readers(tmp_path):
    store = Store(tmp_path)
    with store.connection() as writer:
        writer.execute("INSERT INTO candidates(id) VALUES ('fresh')")
        assert api.archive('candidates', project_root=tmp_path) == []
        writer.commit()
        assert api.archive('candidates', project_root=tmp_path)[0]['id'] == 'fresh'
        # Windows byte-range locks prohibit reading a live -shm. Simulate an offline
        # archive with committed WAL frames and an absent or obsolete index.
        replica = tmp_path / 'offline'
        (replica / 'runs').mkdir(parents=True)
        for name in ('mars.db', 'mars.db-wal'):
            (replica / 'runs' / name).write_bytes((tmp_path / 'runs' / name).read_bytes())
    for obsolete in (False, True):
        if obsolete:
            (replica / 'runs/mars.db-shm').write_bytes(bytes(32768))
        before = snapshot(replica)
        assert api.archive('candidates', project_root=replica)[0]['id'] == 'fresh'
        assert api.memory_query(project_root=replica)['total'] == 0
        assert snapshot(replica) == before


@pytest.mark.parametrize('pid', [None, os.getpid()])
def test_job_status_projects_interruption_without_lock_or_writeback(tmp_path, pid):
    job_id = 'job-20260202-123456-001122334455'
    job = tmp_path / 'runs/jobs' / job_id
    job.mkdir(parents=True)
    data = {'id': job_id, 'state': 'running', 'pid': pid, 'created_at': time.time() - 200, 'params': {}}
    (job / 'job.json').write_text(json.dumps(data))
    run = tmp_path / 'runs/old'
    run.mkdir()
    (run / 'job_id').write_text(job_id)
    (run / 'contract.yaml').write_text('{}')
    before = snapshot(tmp_path)
    assert api.status('old', project_root=tmp_path)['task_state'] == 'interrupted'
    assert api.list(project_root=tmp_path)[0]['state'] == 'interrupted'
    assert snapshot(tmp_path) == before


def test_status_never_competes_for_a_starting_workers_lease(tmp_path, monkeypatch):
    job_id = 'job-20260202-123456-001122334455'
    job = tmp_path / 'runs/jobs' / job_id
    job.mkdir(parents=True)
    now = time.time()
    data = {'id': job_id, 'state': 'running', 'pid': os.getpid(), 'started_at': now, 'created_at': now}
    (job / 'job.json').write_text(json.dumps(data))
    (job / 'worker.lock').touch()
    before = snapshot(tmp_path)
    monkeypatch.setattr(jobs.osutil, 'lock', lambda *args, **kwargs: pytest.fail('lease probed before worker startup'))
    assert api.status(job_id, project_root=tmp_path)['running']
    assert snapshot(tmp_path) == before


def test_atomic_read_retries_transient_windows_sharing_error(tmp_path, monkeypatch):
    link = tmp_path / 'job_id'
    link.write_text('active')
    original = Path.read_text
    attempts = []

    def busy_once(path, *args, **kwargs):
        if path == link:
            attempts.append(path)
            if len(attempts) == 1:
                error = PermissionError('atomic rename in progress')
                error.winerror = 32
                raise error
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, 'read_text', busy_once)
    assert jobs.read_atomic_text(link) == 'active'
    assert attempts == [link, link]
