"""Static checks for the shipped Python packages. No Git history or application imports required."""

import ast
import tomllib
from collections import deque
from importlib.util import resolve_name
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
ROOTS = (
    REPO / "mars-core/mars",
    REPO / "mars-core/mars_memory",
    REPO / "mars-app/server/mars_app",
    REPO / "mars-app/server/mars_workbench",
)
BASELINE = tomllib.loads(Path(__file__).with_name("architecture_c1d9dee.toml").read_text(encoding="utf-8"))
MAX_LINES = 400


def has_exports(tree: ast.Module) -> bool:
    """Only a module-level, explicit sequence of public names declares the package API."""
    exports = None
    for node in tree.body:
        if not isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        if any(isinstance(t, ast.Name) and t.id == "__all__" for t in targets):
            if isinstance(node, ast.AugAssign) or exports is not None:
                return False
            exports = node.value
    return isinstance(exports, (ast.List, ast.Tuple)) and all(
        isinstance(item, ast.Constant)
        and isinstance(item.value, str)
        and item.value.isidentifier()
        and not item.value.startswith("_")
        for item in exports.elts
    )


def dependencies(tree: ast.Module, name: str, package: str, modules: set[str], errors: list[str]) -> set[str]:
    """Resolve both import styles, including function-local imports and package re-exports."""
    edges = set()
    aliases = {}
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        base = ""
        if isinstance(node, ast.ImportFrom):
            if node.module == "__future__" and not node.level:
                continue
            base = resolve_name("." * node.level + (node.module or ""), package)
        for alias in node.names:
            full = f"{base}.{alias.name}" if base else alias.name
            if full.split(".")[0] == "bench":
                errors.append(f"{name}:{node.lineno} imports bench: {full}")
            if (
                any(part.startswith("_") for part in full.split("."))
                and (base != name or full in modules)
                and full not in BASELINE["private_imports"].get(name, ())
            ):
                errors.append(f"{name}:{node.lineno} private import: {full}")

            # 'from . import peer' names a module; 'from .peer import f' names a symbol.
            target = full if full in modules else base
            if target in modules:
                edges.add(target)
            if full in modules:
                if alias.asname or base:
                    aliases[alias.asname or alias.name] = full
                else:
                    root = full.split(".")[0]
                    aliases[root] = root

    # Catch 'import ... as m; m._helper' without flagging private fields of arbitrary objects.
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute) or not node.attr.startswith("_"):
            continue
        value = node.value
        parts = []
        while isinstance(value, ast.Attribute):
            parts.append(value.attr)
            value = value.value
        if isinstance(value, ast.Name) and value.id in aliases:
            owner = ".".join([aliases[value.id], *reversed(parts)])
            full = f"{owner}.{node.attr}"
            if owner in modules and owner != name and full not in BASELINE["private_attributes"].get(name, ()):
                errors.append(f"{name}:{node.lineno} private attribute: {full}")
    return edges


def subpackage_cycles(graph: dict[str, set[str]], members: set[str]) -> list[str]:
    """Follow dependencies through the whole graph, reporting only cycles involving subpackages."""
    known = [frozenset(cycle) for cycle in BASELINE["subpackage_cycles"]]
    errors = []
    for start in sorted(members):
        queue = deque([(start,)])
        seen = {start}
        while queue:
            path = queue.popleft()
            for target in sorted(graph[path[-1]]):
                if target == start:
                    if frozenset(path) not in known:
                        errors.append("import cycle: " + " -> ".join((*path, start)))
                        known.append(frozenset(path))
                elif target not in seen:
                    seen.add(target)
                    queue.append((*path, target))
    return errors


def violations(roots: tuple[Path, ...]) -> list[str]:
    errors = []
    files = {}
    packages = set()
    for root in roots:
        assert (root / "__init__.py").is_file(), f"missing package: {root}"
        for path in sorted(root.rglob("*.py")):
            relative = path.relative_to(root.parent)
            parts = relative.with_suffix("").parts
            name = ".".join(parts[:-1] if path.name == "__init__.py" else parts)
            if name in files:
                errors.append(f"duplicate module {name}: {files[name][1]} and {relative}")
            files[name] = (path, relative)
            for depth in range(1, len(parts)):
                packages.add(".".join(parts[:depth]))

    graph = {}
    members = set()
    modules = set(files)
    for package in sorted(packages):
        if package not in files or files[package][0].name != "__init__.py":
            errors.append(f"{package} needs __init__.py with __all__")
    for name, (path, relative) in files.items():
        source = path.read_text(encoding="utf-8-sig")
        tree = ast.parse(source, filename=str(path))
        lines = len(source.splitlines())
        if lines > MAX_LINES and relative.as_posix() not in BASELINE["oversize"]:
            errors.append(f"{relative.as_posix()} has {lines} lines (limit {MAX_LINES})")
        if name in packages and name not in BASELINE["implicit_exports"] and not has_exports(tree):
            errors.append(f"{name} needs explicit __all__")
        package = ".".join(relative.parent.parts)
        if "." in package:
            members.add(name)
        graph[name] = dependencies(tree, name, package, modules, errors)
    return errors + subpackage_cycles(graph, members)


def test_production_architecture():
    errors = violations(ROOTS)
    assert not errors, "\n" + "\n".join(errors)


@pytest.fixture
def sample(tmp_path):
    root = tmp_path / "mars"
    package = root / "feature"
    package.mkdir(parents=True)
    (root / "__init__.py").touch()
    (package / "__init__.py").write_text('from .reader import read\n__all__: list[str] = ["read"]\n')
    (package / "reader.py").write_text("from . import data as _data\ndef read(): return _data.value\n")
    (package / "data.py").write_text("value = 1\n")
    (package / "shared.py").touch()
    return root


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("from .shared import _secret as public", "private import"),
        ("import mars.feature._internal as api", "private import"),
        ("from . import _internal", "private import"),
        ("from . import shared as d\nx = d._secret", "private attribute"),
        ("import mars.feature.shared\nx = mars.feature.shared._secret", "private attribute"),
        ("import bench.studies as studies", "imports bench"),
        ("def run():\n    from bench import studies", "imports bench"),
        ("from . import reader", "import cycle"),
        ("from mars.feature.reader import read", "import cycle"),
        ("def load():\n    from . import read", "import cycle"),
        ("# line\n" * 401, "401 lines"),
    ],
)
def test_rejects_new_violations(sample, source, expected):
    (sample / "feature/data.py").write_text(source)
    errors = violations((sample,))
    assert any(expected in error for error in errors), errors


@pytest.mark.parametrize(
    "init",
    [
        None,
        "",
        "def f():\n    __all__ = []",
        "__all__ = build_api()",
        "__all__ = [1]",
        "__all__ = []\n__all__ = build_api()",
        "__all__ = []\n__all__ += names",
    ],
)
def test_requires_explicit_package_exports(sample, init):
    path = sample / "feature/__init__.py"
    if init is None:
        path.unlink()
    else:
        path.write_text(init)
    assert any("__all__" in error for error in violations((sample,)))


def test_module_cannot_mask_a_package_during_migration(sample):
    (sample / "feature.py").touch()
    assert any("duplicate module mars.feature" in error for error in violations((sample,)))


def test_new_code_and_legacy_exceptions_are_independent(sample):
    (sample / "feature/data.py").write_text("from __future__ import annotations\n" + "# line\n" * 399)
    (sample / "jobs.py").write_text("from .api import _validate_approval\n" + "# line\n" * 400)
    assert violations((sample,)) == []
    (sample / "jobs.py").write_text("from .api import _new\nimport bench\n")
    assert len(violations((sample,))) == 2
