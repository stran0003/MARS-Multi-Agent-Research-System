"""The portable application and the public product surface stay project-independent."""

import ast
import re
from importlib.util import resolve_name
from pathlib import Path

import pytest
from fastapi import FastAPI
from mars_workbench.bootstrap import create_v1_router

ROOT = Path(__file__).resolve().parents[1] / "server/mars_workbench"
FILES = sorted(ROOT.rglob("*.py"))
ALLOWED = {
    "domain": {"domain"},
    "ports": {"domain", "ports"},
    "application": {"domain", "ports", "application"},
    "adapters": {"domain", "ports", "adapters"},
    "http": {"application", "domain", "http"},
}
LAYOUT = re.compile(r"step[12](?:[/\\]|$)|(?:record|screening|routes_final)\.json|contract\.yaml", re.IGNORECASE)
TOPIC = re.compile(r"pimc|tf80|curve-demo|digits", re.IGNORECASE)


def imports(tree, package):
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = resolve_name("." * node.level + (node.module or ""), package)
            yield from (f"{base}.{alias.name}" for alias in node.names)
        elif isinstance(node, ast.Call) and node.args:
            name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
            if name in {"__import__", "import_module"} and isinstance(node.args[0], ast.Constant):
                yield node.args[0].value


@pytest.mark.parametrize("path", FILES, ids=lambda path: path.name)
def test_dependencies_and_layout(path):
    relative = path.relative_to(ROOT)
    layer = relative.parts[0]
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    package = ".".join(("mars_workbench", *relative.parent.parts))
    for name in imports(tree, package):
        top, _, rest = name.partition(".")
        if top == "mars_workbench" and layer in ALLOWED:
            assert rest.split(".")[0] in ALLOWED[layer], name
        if layer in {"domain", "ports", "application"}:
            assert top not in {"fastapi", "sqlite3", "mars", "mars_app", "mars_memory", "pathlib", "os"}, name
        if layer == "http":
            assert top not in {"mars", "mars_app", "sqlite3", "pathlib", "os"}
    literals = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    assert not TOPIC.search(source)
    assert not any(TOPIC.search(value) for value in literals)
    if not (layer == "adapters" and path.stem.startswith("legacy_artifacts")):
        assert not LAYOUT.search(source.replace("\\", "/"))
        assert not any(LAYOUT.search(value) for value in literals)
    if layer == "ports":
        assert not re.search(r"\b(?:Path|Connection|runs_dir|project_root|tasks_dir)\b", source)
    if layer == "http":
        assert not any(
            isinstance(node, ast.Call)
            and (getattr(node.func, "id", "") == "open" or getattr(node.func, "attr", "") in {"read_text", "open"})
            for node in ast.walk(tree)
        )


def test_router_has_only_generic_research_endpoints():
    app = FastAPI()
    app.include_router(create_v1_router(lambda: None, lambda _: None, None))
    actual = {(method, path) for path, spec in app.openapi()["paths"].items() for method in spec}
    projects = "/v1/projects"
    project = projects + "/{pid}"
    runs = project + "/runs"
    run = runs + "/{rid}"
    views = ("system", "literature", "proposals", "evolution", "trace", "memory-snapshot")
    assert actual == {
        ("get", projects),
        ("get", runs),
        ("get", run),
        ("get", run + "/evolution/nodes/{node_id}/visuals"),
        ("get", run + "/trace/calls/{call_id}"),
        ("delete", run),
        ("get", project + "/memory"),
        ("post", project + "/memory/screen"),
        ("post", runs),
        *(("get", f"{run}/{view}") for view in views),
        *(("post", f"{run}/{verb}") for verb in ("approvals", "interrupt", "resume")),
    }
