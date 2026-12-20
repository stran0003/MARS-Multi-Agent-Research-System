"""Apply the production AST rules to the complete studies package, including its CLI."""

import ast
from importlib.util import resolve_name
from pathlib import Path
from runpy import run_path

import pytest

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "bench/atlas_studies"
GATES = run_path(str(REPO / "mars-core/tests/test_architecture_gates.py"))
MAX_LINES = GATES["MAX_LINES"]
has_exports = GATES["has_exports"]
subpackage_cycles = GATES["subpackage_cycles"]


def dependencies(tree: ast.Module, name: str, package: str, modules: set[str], errors: list[str]) -> set[str]:
    """Adapt T0's import walk to both spellings of bench modules and external private attributes."""
    edges = set()
    aliases = set()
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
            if any(part.startswith("_") for part in full.split(".")):
                errors.append(f"{name}:{node.lineno} private import: {full}")
            aliases.add(alias.asname or alias.name.split(".")[0])

            # A from-import can refer to either a submodule or a package re-export.
            target = full.removeprefix("bench.")
            if target not in modules:
                target = base.removeprefix("bench.")
            if target in modules:
                edges.add(target)

    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute) or not node.attr.startswith("_"):
            continue
        owner = node.value
        while isinstance(owner, ast.Attribute):
            owner = owner.value
        if isinstance(owner, ast.Name) and owner.id in aliases:
            errors.append(f"{name}:{node.lineno} private attribute: {ast.unparse(node)}")
    return edges


def violations(root: Path) -> list[str]:
    errors = []
    modules = {}
    packages = {root}
    for path in sorted(root.rglob("*.py")):
        relative = path.relative_to(root.parent)
        if path.parent == root and path.name not in {"__init__.py", "cli.py"}:
            errors.append(f"{relative} belongs in a domain subpackage")
        name = ".".join(relative.with_suffix("").parts).removesuffix(".__init__")
        if name in modules:
            errors.append(f"duplicate module {name}: {modules[name]} and {path}")
        modules[name] = path
        packages.update(root.parent / parent for parent in relative.parents if parent.parts)

    for package in sorted(packages):
        if not (package / "__init__.py").is_file():
            errors.append(f"{package} needs __init__.py with __all__")

    graph = {}
    names = set(modules)
    for name, path in modules.items():
        source = path.read_text(encoding="utf-8-sig")
        tree = ast.parse(source, filename=str(path))
        lines = len(source.splitlines())
        if lines > MAX_LINES:
            errors.append(f"{name} has {lines} lines (limit {MAX_LINES})")
        if path.name == "__init__.py" and not has_exports(tree):
            errors.append(f"{name} needs explicit __all__")
        package = ".".join(("bench", *path.parent.relative_to(root.parent).parts))
        graph[name] = dependencies(tree, name, package, names, errors)
    return errors + subpackage_cycles(graph, names)


def test_studies_architecture():
    errors = violations(ROOT)
    assert not errors, "\n".join(errors)


@pytest.fixture
def sample(tmp_path):
    root = tmp_path / "bench/atlas_studies"
    package = root / "search"
    package.mkdir(parents=True)
    (root / "__init__.py").write_text('from .cli import main\n__all__ = ["main"]\n')
    (root / "cli.py").write_text("from .search import run\ndef main(): return run()\n")
    (package / "__init__.py").write_text('from .engine import run\n__all__: list[str] = ["run"]\n')
    (package / "engine.py").write_text("def run(): return 1\n")
    return root


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("from ..cli import _private as public", "private import"),
        ("import bench.atlas_studies._data as data", "private import"),
        ("from .. import cli as entry\nx = entry._helper", "private attribute"),
        ("import bench.atlas_studies.cli\nx = bench.atlas_studies.cli._helper", "private attribute"),
        ("import numpy as np\nx = np.linalg._helper", "private attribute"),
        ("def run():\n    from .. import main", "import cycle"),
        ("from ... import atlas_studies", "import cycle"),
        ("from bench.atlas_studies.cli import main", "import cycle"),
        ("import atlas_studies.cli as entry", "import cycle"),
        ("# line\n" * 401, "401 lines"),
    ],
)
def test_rejects_violations(sample, source, expected):
    (sample / "search/engine.py").write_text(source)
    errors = violations(sample)
    assert any(expected in item for item in errors), errors


def test_root_cycles_and_exact_line_limit(sample):
    (sample / "cli.py").write_text("from __future__ import annotations\n" + "# line\n" * 399)
    assert violations(sample) == []
    (sample / "cli.py").write_text("from bench import atlas_studies\n")
    assert any("import cycle" in error for error in violations(sample))


@pytest.mark.parametrize(
    "source", [None, "", "__all__ = names", '__all__ = ["_secret"]', "__all__ = []\n__all__ += []"]
)
def test_requires_explicit_exports(sample, source):
    init = sample / "search/__init__.py"
    if source is None:
        init.unlink()
    else:
        init.write_text(source)
    assert any("__all__" in error for error in violations(sample))


def test_flat_module_cannot_mask_package(sample):
    (sample / "search.py").touch()
    assert any("duplicate module atlas_studies.search" in error for error in violations(sample))


def test_studies_live_in_domain_packages(sample):
    (sample / "experiments.py").touch()
    assert any("domain subpackage" in error for error in violations(sample))
