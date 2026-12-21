"""Exercise offline vocabulary packaging and launch without any network requests."""

import importlib.util
import io
import json
import shutil
import sys
from importlib.metadata import distribution
from pathlib import Path

import pytest

DEPLOY = Path(__file__).resolve().parents[1]
KEY = "9b5ad71b2ce5302211f9c61530b329a4922fc6a4"


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def vocabulary():
    # The installed LiteLLM wheel includes the official ranks, sometimes with CRLF.
    path = distribution("litellm").locate_file(f"litellm/litellm_core_utils/tokenizers/{KEY}")
    return path.read_bytes().replace(b"\r\n", b"\n")


@pytest.mark.parametrize("source", ["system", "cache", "download", "corrupt"])
def test_bundle_uses_only_verified_vocabulary(tmp_path, monkeypatch, vocabulary, source):
    builder = load(DEPLOY / "build/build_bundle.py")
    monkeypatch.setattr(builder.tempfile, "gettempdir", lambda: str(tmp_path))
    system = tmp_path / "data-gym-cache" / KEY
    cached = tmp_path / "cache/tiktoken-cache" / KEY
    for name, path in [("system", system), ("cache", cached)]:
        path.parent.mkdir(parents=True)
        path.write_bytes(vocabulary if source == name else b"bad")

    def download(url, timeout):
        assert source in {"download", "corrupt"}
        assert url == builder.TIKTOKEN_CL100K_URL
        return io.BytesIO(vocabulary if source == "download" else b"bad")

    monkeypatch.setattr(builder.urllib.request, "urlopen", download)
    bundle = tmp_path / "bundle"
    target = bundle / "tiktoken-cache" / KEY
    if source == "corrupt":
        with pytest.raises(SystemExit, match="校验失败"):
            builder.tiktoken_cache(bundle, tmp_path / "cache")
        assert not cached.exists() and not target.exists()
    else:
        builder.tiktoken_cache(bundle, tmp_path / "cache")
        assert target.read_bytes() == vocabulary
    assert system.read_bytes() == (vocabulary if source == "system" else b"bad")


def test_install_and_launch_offline_encoding(tmp_path, monkeypatch, vocabulary):
    deploy = tmp_path / "code/mars-deploy"
    (deploy / "install").mkdir(parents=True)
    for script in ["install.py", "run.py"]:
        shutil.copy2(DEPLOY / "install" / script, deploy / "install")
    shutil.copytree(DEPLOY / "templates", deploy / "templates")
    installer = load(deploy / "install/install.py")
    launcher = load(deploy / "install/run.py")
    bundle = installer.BUNDLE / "tiktoken-cache"
    bundle.mkdir(parents=True)
    (bundle / KEY).write_bytes(vocabulary)
    (installer.BUNDLE / "node.zip").touch()
    node = installer.RUNTIME / "node" / ("node.exe" if installer.WINDOWS else "bin/node")
    node.parent.mkdir(parents=True)
    node.touch()
    cache = installer.RUNTIME / "tiktoken-cache"
    cache.mkdir()
    (cache / KEY).write_bytes(b"stale")
    platform = "windows-x64" if installer.WINDOWS else "linux-x64"
    builder = load(DEPLOY / "build/build_bundle.py")
    entry = {"path": f"bundle/tiktoken-cache/{KEY}", "sha256": builder.TIKTOKEN_CL100K_SHA256}
    (tmp_path / "MANIFEST.json").write_text(json.dumps({"platform": platform, "files": [entry]}))
    monkeypatch.setattr(sys, "argv", ["install.py", "--no-check", "--pip"])
    monkeypatch.setattr(installer, "unpack", lambda archive, target: target)
    monkeypatch.setattr(installer, "run", lambda args: None)
    monkeypatch.setattr(installer, "private", lambda path: None)
    assert installer.main() == 0
    assert (cache / KEY).read_bytes() == vocabulary
    monkeypatch.delenv("TIKTOKEN_CACHE_DIR", raising=False)
    env, paths = launcher.environment()
    assert paths["tiktoken_cache"] == env["TIKTOKEN_CACHE_DIR"] == str(cache)

    monkeypatch.setenv("TIKTOKEN_CACHE_DIR", env["TIKTOKEN_CACHE_DIR"])
    monkeypatch.syspath_prepend(str(DEPLOY.parent / "mars-core"))
    import tiktoken.load
    import tiktoken.registry
    from mars.context import _encoding

    monkeypatch.setattr(tiktoken.load, "read_file", lambda url: pytest.fail(f"unexpected download: {url}"))
    monkeypatch.setattr(tiktoken.registry, "ENCODINGS", {})
    _encoding.cache_clear()
    try:
        encoding = _encoding()
        assert encoding.name == "cl100k_base"
        assert encoding.encode("hello world") == [15339, 1917]
    finally:
        _encoding.cache_clear()


def test_launcher_cache_fallback_and_overrides(tmp_path, monkeypatch):
    launcher = load(DEPLOY / "install/run.py")
    monkeypatch.setattr(launcher, "CODE", tmp_path / "code")
    monkeypatch.setattr(launcher, "LOCAL", tmp_path)
    monkeypatch.delenv("TIKTOKEN_CACHE_DIR", raising=False)
    paths = {"node": "node", "codingagent_cjs": "zcode.cjs", "venv_python": "python"}
    config = tmp_path / "paths.json"
    config.write_text(json.dumps(paths))
    assert "TIKTOKEN_CACHE_DIR" not in launcher.environment()[0]
    fallback = tmp_path / "runtime/tiktoken-cache"
    fallback.mkdir(parents=True)
    assert launcher.environment()[0]["TIKTOKEN_CACHE_DIR"] == str(fallback)
    config.write_text(json.dumps({**paths, "tiktoken_cache": str(tmp_path)}))
    assert launcher.environment()[0]["TIKTOKEN_CACHE_DIR"] == str(tmp_path)
    monkeypatch.setenv("TIKTOKEN_CACHE_DIR", "custom")
    assert launcher.environment()[0]["TIKTOKEN_CACHE_DIR"] == "custom"
