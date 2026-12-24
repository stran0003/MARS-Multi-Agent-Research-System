"""Launch environment precedence, including case-sensitive parent shells."""

import importlib.util
import json
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("run", Path(__file__).resolve().parents[1] / "install/run.py")
run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run)


@pytest.fixture
def parent(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "LOCAL", tmp_path)
    monkeypatch.setattr(run, "CODE", tmp_path / "code")
    paths = {"node": "node", "codingagent_cjs": "agent.cjs", "venv_python": "python"}
    (tmp_path / "paths.json").write_text(json.dumps(paths), encoding="utf-8")
    # Windows os.environ folds case. A plain dict also exercises conflicting POSIX entries.
    env = {
        "HTTP_PROXY": "http://127.0.0.1:50502",
        "http_proxy": "http://stale.invalid",
        "HTTPS_PROXY": "http://old.invalid",
        "https_proxy": "http://stale.invalid",
        "NO_PROXY": "old.invalid",
        "no_proxy": "stale.invalid",
        "MARS_APP_PORT": "1234",
    }
    monkeypatch.setattr(run.os, "environ", env)
    return env


@pytest.mark.parametrize("case", [str.upper, str.lower])
def test_file_overrides_shell_and_synchronizes_proxy_cases(tmp_path, parent, case):
    (tmp_path / "mars.env").write_text(
        f"{case('HTTP_PROXY')}=http://proxy.invalid:8080\n"
        f"{case('HTTPS_PROXY')}=http://proxy.invalid:8081\n"
        f"{case('NO_PROXY')}=*.internal.invalid, *.cloud.invalid,192.0.2.12, localhost,192.0.2.12, ,\n"
        "MARS_APP_PORT=8020\n",
        encoding="utf-8",
    )
    env, _ = run.environment()
    assert env["HTTP_PROXY"] == env["http_proxy"] == "http://proxy.invalid:8080"
    assert env["HTTPS_PROXY"] == env["https_proxy"] == "http://proxy.invalid:8081"
    assert env["NO_PROXY"] == env["no_proxy"] == "*.internal.invalid,*.cloud.invalid,192.0.2.12,localhost,127.0.0.1,::1"
    assert env["MARS_APP_PORT"] == "8020"
    assert parent["MARS_APP_PORT"] == "1234"


def test_inherited_proxy_preserves_both_host_lists(parent):
    env, _ = run.environment()
    assert env["NO_PROXY"] == env["no_proxy"] == "old.invalid,stale.invalid,127.0.0.1,localhost,::1"


def test_empty_values_clear_parent_proxies(tmp_path, parent):
    (tmp_path / "mars.env").write_text("http_proxy=\nHTTPS_PROXY=\nNO_PROXY=internal.invalid\n", encoding="utf-8")
    env, _ = run.environment()
    assert env["HTTP_PROXY"] == env["http_proxy"] == env["HTTPS_PROXY"] == env["https_proxy"] == ""
    assert env["NO_PROXY"] == env["no_proxy"] == "internal.invalid"
