"""Read submitted changes from the project's bound repository."""

import re
import subprocess

from .legacy_artifacts_io import Reader, obj, text


def git_files(reader: Reader, base: str, commit: str) -> list[dict]:
    if not all(re.fullmatch(r"[0-9a-fA-F]{40}", sha) for sha in (base, commit)):
        return []
    execution = obj(reader.config("contract.yaml").get("execution"))
    binding = text(execution.get("binding_id")) or text(obj(reader.load("execution.json")).get("binding_id"))
    if not re.fullmatch(r"[0-9a-f]{8,64}", binding):
        return []
    root = reader.root.parent.parent
    repo = root / "workspace" / "bindings" / binding / "base"
    try:
        if not repo.resolve().is_relative_to(root.resolve()) or not (repo / ".git").exists():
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
