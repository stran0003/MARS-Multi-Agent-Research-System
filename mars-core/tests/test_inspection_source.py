from __future__ import annotations

import pytest
from mars import inspection, materials

MODEL = 'class 模型:\n    layers = ["conv", "linear"]\n'


@pytest.fixture
def project(tmp_path):
    (tmp_path / '.mars').mkdir()
    source = tmp_path / 'source'
    source.mkdir()
    (source / 'model.py').write_text(MODEL, encoding='utf-8')
    materials.write(
        tmp_path,
        {
            'repo': {'path': 'source'},
            'datasets': [{'name': 'train', 'data': 'source/data'}, {'name': 'test', 'data': 'source/labels.json'}],
        },
    )
    return tmp_path


@pytest.mark.parametrize('topic', ['source', 'artifact'])
@pytest.mark.parametrize('path', ['model.py', 'source/model.py'])
def test_read_project_code(project, topic, path):
    assert inspection.read(project, topic, path=path) == {
        'path': 'model.py',
        'content': MODEL,
        'truncated': False,
        'total_chars': len(MODEL),
    }


def test_source_limits_and_artifact_projection(project):
    text = '模型' * 40000
    (project / 'source/model.py').write_text(text, encoding='utf-8')
    result = inspection.read(project, 'source', path='model.py')
    assert result['content'] == text[:16000] and result['truncated'] and result['total_chars'] == len(text)
    assert inspection.read(project, 'artifact', path='model.py', max_chars=17)['content'] == text[:17]
    (project / 'runs').mkdir()
    (project / 'runs/result.json').write_text('{"score": 0.5}')
    assert inspection.read(project, 'artifact', path='runs/result.json', fields=['score']) == {'score': 0.5}


def test_sensitive_files_are_excluded_from_both_listing_and_reads(project):
    denied = [
        '.git/config.ini',
        '.env',
        '.env.local.txt',
        '.private/hidden.py',
        '__pycache__/old.py',
        'labels.json',
        'data/split/train.txt',
        '../outside.py',
        'secret.key',
        'test.mat',
        'bad.exe',
        'secret.pem',
        'model.pt',
        'model.pth',
        'weights.bin',
        'data.npy',
        'data.npz',
    ]
    for path in denied:
        file = project / 'source' / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text('sensitive')
        for topic in ('source', 'artifact'):
            with pytest.raises(ValueError):
                inspection.read(project, topic, path=path)
    assert inspection.read(project, 'source', path='') == {'files': ['model.py'], 'truncated': False}


def test_source_discovery_is_bounded(project):
    package = project / 'source/network'
    package.mkdir()
    for index in range(100):
        (package / f'{index}.py').touch()
    result = inspection.read(project, 'source')
    assert len(result['files']) == 100 and result['truncated']
    assert 'network/0.py' in result['files']


def test_source_requires_declared_directory(project):
    (project / '.private/source').mkdir(parents=True)
    for repo in ({}, {'path': 'source/model.py'}, {'path': '.private/source'}):
        materials.write(project, {'repo': repo})
        with pytest.raises(ValueError, match='repo.path'):
            inspection.read(project, 'source')


def test_symlink_cannot_escape_source_or_expose_dataset(project):
    for name, target in [('external', project / 'outside'), ('training', project / 'source/data')]:
        target.mkdir()
        (target / 'hidden.py').write_text('sensitive')
        link = project / 'source' / name
        try:
            link.symlink_to(target, target_is_directory=True)
        except OSError as error:
            if getattr(error, 'winerror', None) != 1314:
                raise
            # A directory junction exercises redirection without Windows symlink privileges.
            from _winapi import CreateJunction

            CreateJunction(str(target), str(link))
        assert link.resolve() == target.resolve()
        with pytest.raises(ValueError):
            inspection.read(project, 'source', path=f'{name}/hidden.py')
    assert inspection.read(project, 'source')['files'] == ['model.py']
