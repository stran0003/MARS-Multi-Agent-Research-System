"""Read submitted changes from the project's bound repository."""

import re
import subprocess
from pathlib import Path

from .legacy_artifacts_io import Reader, obj, text


def git_files(reader: Reader, base: str, commit: str) -> list[dict]:
    if not all(re.fullmatch(r"[0-9a-fA-F]{40}", sha) for sha in (base, commit)):
        return []
    repo = bound_repo(reader)
    if repo is None:
        return []
    try:
        if not (repo / ".git").exists():
            return []
        # Separate rename sides so each path passes the same preview filters.
        result = subprocess.run(
            ["git", "-C", str(repo), "diff", "--no-ext-diff", "--unified=3", "--no-textconv",
             "--no-renames", "--no-color", "--src-prefix=a/", "--dst-prefix=b/", base, commit, "--"],
            check=True, capture_output=True, timeout=5, encoding="utf-8", errors="replace",
        )
    except (OSError, RuntimeError, subprocess.SubprocessError):
        reader.warnings.append("Could not read submitted code changes")
        return []
    files = []
    for section in re.split(r"(?m)^diff --git ", result.stdout, maxsplit=13)[1:13]:
        header, _, patch = section.partition("\n")
        match = re.fullmatch(r"a/(\S+) b/\1", header)
        if match:
            files.append({"path": match[1], "patch": patch})
    return files


def bound_repo(reader: Reader) -> Path | None:
    execution = obj(reader.config("contract.yaml").get("execution"))
    binding = text(execution.get("binding_id")) or text(obj(reader.load("execution.json")).get("binding_id"))
    if not re.fullmatch(r"[0-9a-f]{8,64}", binding):
        return None
    root = reader.root.parent.parent
    repo = root / "workspace" / "bindings" / binding / "base"
    return repo if Reader(root).permitted(repo, directory=True) else None


def python_sources(reader: Reader, record: dict, commit: str):
    config = obj(obj(obj(reader.load("execution.json")).get("binding")).get("config"))
    names = config.get("editable_files") or record.get("diff_files") or ["model.py"]
    if not isinstance(names, list):
        return
    repo = bound_repo(reader)
    project = Reader(reader.root.parent.parent)
    for name in names[:40]:
        if not isinstance(name, str) or not re.fullmatch(r"[\w./ -]+\.py", name):
            continue
        if ".." in Path(name).parts or name.startswith("/"):
            continue
        if not commit:
            yield name, project.read(Path("source") / name) or project.read(name)
        elif repo and re.fullmatch(r"[0-9a-fA-F]{40}", commit):
            try:
                result = subprocess.run(
                    ["git", "-C", str(repo), "cat-file", "blob", f"{commit}:{name}"],
                    check=True, capture_output=True, timeout=5, encoding="utf-8", errors="replace",
                )
                yield name, result.stdout
            except (OSError, subprocess.SubprocessError):
                reader.warnings.append("Could not read submitted Python source")
