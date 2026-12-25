"""Read allow-list routing for the existing platform sandbox wrapper."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def wrapper():
    spec = importlib.util.spec_from_file_location('analysis_sandbox', ROOT / 'sandbox/mars_sandbox.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_strict_analysis_routing_and_bubblewrap_allow_list(tmp_path, monkeypatch):
    module = wrapper()
    monkeypatch.setattr(module.sys, 'platform', 'linux')
    monkeypatch.setenv('MARS_BWRAP', '/test/bwrap')
    seen = []
    monkeypatch.setattr(module, 'run_child', lambda args: seen.append(args) or 0)
    reads, output = tmp_path / 'runs', tmp_path / 'output'
    reads.mkdir()
    output.mkdir()
    assert module.main([f'--read={reads}', f'--write={output}', '--port=0', '--', 'python', 'analysis.py']) == 0
    command = seen[0]
    assert '--unshare-all' in command and ['--tmpfs', '/'] == command[command.index('--tmpfs'):command.index('--tmpfs') + 2]
    assert ['--ro-bind', '/', '/'] != command[command.index('--ro-bind'):command.index('--ro-bind') + 3]
    assert str(reads) in command and str(output) in command
    assert module.main([f'--read={reads}', f'--write={output}', '--port=80', '--', 'python']) == module.REFUSED


def test_windows_refuses_analysis_instead_of_unrestricted_reads(tmp_path, monkeypatch):
    module = wrapper()
    monkeypatch.setattr(module.sys, 'platform', 'win32')
    assert module.analysis_sandbox([str(tmp_path)], [tmp_path], [], ['python']) == module.REFUSED


def test_windows_sandbox_strips_node_use_env_proxy_and_keeps_loopback_no_proxy(tmp_path, monkeypatch):
    module = wrapper()
    seen = {}
    monkeypatch.setenv('MARS_SANDBOX_WINDOWS_NETWORK', 'unrestricted')
    monkeypatch.setenv('NODE_USE_ENV_PROXY', '1')
    monkeypatch.setenv('http_proxy', 'http://corp.invalid:8080')
    monkeypatch.setenv('no_proxy', '*.corp.invalid')
    monkeypatch.setattr(module.subprocess, 'run', lambda *a, **k: type('R', (), {'returncode': 0})())
    monkeypatch.setattr(module, 'run_child', lambda cmd, env=None: seen.update(env=env) or 0)
    assert module.windows([str(tmp_path)], [], 8000, ['node', 'zcode.cjs']) == 0
    assert 'NODE_USE_ENV_PROXY' not in {k.upper() for k in seen['env']}
    assert seen['env']['NO_PROXY'] == '127.0.0.1,localhost,::1'
    assert seen['env']['no_proxy'] == '127.0.0.1,localhost,::1'
