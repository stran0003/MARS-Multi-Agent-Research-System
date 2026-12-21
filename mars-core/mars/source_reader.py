"""Read the declared source tree without exposing project data or private files."""

from __future__ import annotations

import os
from pathlib import Path

from mars.materials import SKIPPED_FOLDERS, declaration
from mars.project import Scope, resolve_path

SOURCE_SUFFIXES = {
    '.py',
    '.yaml',
    '.yml',
    '.json',
    '.toml',
    '.md',
    '.txt',
    '.cfg',
    '.ini',
    '.sh',
    '.bat',
    '.ts',
    '.tsx',
    '.js',
    '.c',
    '.cpp',
    '.h',
    '.cu',
    '.m',
}
SENSITIVE_SUFFIXES = ('.pem', '.key', '.mat', '.pt', '.pth', '.bin', '.npy', '.npz')


def _allowed(path: Path, repo: Path, datasets: list[Path]) -> bool:
    if not path.is_relative_to(repo) or any(path.is_relative_to(data) for data in datasets):
        return False
    for part in path.relative_to(repo).parts:
        name = part.casefold()
        if name.startswith('.') or ':' in name or name in SKIPPED_FOLDERS or name.endswith(SENSITIVE_SUFFIXES):
            return False
    return True


def _files(repo: Path, datasets: list[Path]) -> dict:
    def visible(path: Path) -> bool:
        return _allowed(path, repo, datasets) and not path.is_symlink() and path.resolve() == path

    files = []
    for directory, folders, names in os.walk(repo):
        base = Path(directory)
        # Prune data directories and links (including Windows junctions) before descent.
        folders[:] = sorted(name for name in folders if visible(base / name))
        for name in sorted(names):
            path = base / name
            if path.suffix.lower() in SOURCE_SUFFIXES and visible(path) and path.is_file():
                if len(files) == 100:
                    return {'files': files, 'truncated': True}
                files.append(path.relative_to(repo).as_posix())
    return {'files': files, 'truncated': False}


def read_source(scope: Scope, path: str, *, max_chars: int = 16000) -> dict:
    spec = declaration(scope.root)
    value = (spec.get('repo') or {}).get('path')
    if not value:
        raise ValueError('项目尚未配置 repo.path')
    repo = resolve_path(value, scope.root)
    if not repo.is_dir():
        raise ValueError('repo.path 必须指向本地代码目录')
    if any(part in {'.git', '.private'} or part.startswith('.env') for part in map(str.casefold, repo.parts)):
        raise ValueError('repo.path 不能位于敏感目录内')
    datasets = [resolve_path(row['data'], scope.root) for row in spec.get('datasets', []) if row.get('data')]
    if not path:
        return _files(repo, datasets)

    # A project-relative path may include the declared repository prefix.
    requested = Path(path)
    configured = scope.root / Path(value).expanduser()
    if configured.is_relative_to(scope.root) and (scope.root / requested).is_relative_to(configured):
        requested = (scope.root / requested).relative_to(configured)
    candidate = repo / requested
    if candidate.suffix.lower() not in SOURCE_SUFFIXES or not _allowed(candidate, repo, datasets):
        raise ValueError('只能阅读项目代码目录内的非敏感文本文件')
    target = candidate.resolve()
    if not _allowed(target, repo, datasets) or target.suffix.lower() not in SOURCE_SUFFIXES or not target.is_file():
        raise ValueError('代码文件不存在或不允许读取')

    # Count decoded characters without retaining an entire large text file in memory.
    limit = max(0, int(max_chars))
    chunks = []
    total = 0
    with target.open(encoding='utf-8-sig') as source:
        while chunk := source.read(65536):
            if '\0' in chunk:
                raise ValueError('只能阅读文本代码文件')
            if total < limit:
                chunks.append(chunk[: limit - total])
            total += len(chunk)
    return {
        'path': target.relative_to(repo).as_posix(),
        'content': ''.join(chunks),
        'truncated': total > limit,
        'total_chars': total,
    }
