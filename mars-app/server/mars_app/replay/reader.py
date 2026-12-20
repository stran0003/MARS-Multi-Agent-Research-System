"""Bounded, local reads of research artifacts. Never follow a path supplied by a record."""

from __future__ import annotations

import os
import re
import stat
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from mars_app import artifacts

from .fields import unpack

MIB = 1024 * 1024


class Reader:
    def __init__(self, root: Path):
        self.root = root.absolute()
        self.warnings: set[str] = set()
        self.remaining = 32 * MIB
        self.count = 0

    def permitted(self, path: Path, *, directory: bool = False) -> bool:
        """Reject links (including Windows junctions), non-regular files and directory traversal."""
        try:
            relative = path.relative_to(self.root)
            if ".." in relative.parts:
                return False
            current = self.root
            for part in ("", *relative.parts):
                current /= part
                info = current.lstat()
                if (
                    stat.S_ISLNK(info.st_mode)
                    or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                ):
                    self.warnings.add("已跳过链接")
                    return False
            if directory:
                return stat.S_ISDIR(info.st_mode)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                self.warnings.add("已跳过链接或特殊文件")
                return False
            return True
        except FileNotFoundError:
            return False
        except (OSError, ValueError):
            self.warnings.add("部分产物不可读")
            return False

    def dirs(self, parent: str | Path, pattern: str) -> list[Path]:
        path = self.root / parent
        if not self.permitted(path, directory=True):
            return []
        found = []
        try:
            with os.scandir(path) as children:
                for index, entry in enumerate(children):
                    if index >= 1024 or len(found) >= 128:
                        self.warnings.add("目录数量超限，已跳过其余目录")
                        break
                    if re.fullmatch(pattern, entry.name) and self.permitted(Path(entry.path), directory=True):
                        found.append(Path(entry.path))
        except OSError:
            self.warnings.add("部分目录不可读")
        return sorted(found, key=lambda p: (len(p.name), p.name))

    def _reserve(self, path: Path, limit: int) -> bool:
        if not self.permitted(path):
            return False
        try:
            size = path.stat().st_size
        except OSError:
            self.warnings.add("部分产物不可读")
            return False
        if self.count >= 2000 or size > min(limit, self.remaining):
            self.warnings.add("回放大小达到上限，已跳过部分产物")
            return False
        self.count += 1
        self.remaining -= size
        return True

    def load(self, name: str | Path) -> Any:
        path = self.root / name
        if not self._reserve(path, (8 if path.name == "budget.json" else 2) * MIB):
            return None
        missing = object()
        try:
            data = artifacts.read_json(path, missing)
            if data is not missing:
                return data
        except RecursionError:
            pass
        self.warnings.add("部分 JSON 产物无法解析")
        return None

    def collection(self, name: str | Path, limit: int = 512) -> list[dict]:
        """Never infer a unique match from a truncated index."""
        raw = self.load(name)
        if not isinstance(raw, list):
            return []
        if len(raw) > limit:
            self.warnings.add("索引条目超限，已跳过关联")
            return []
        return [item for item in raw if isinstance(item, dict)]

    def events(self) -> Iterator[tuple[int, dict]]:
        path = self.root / "events.jsonl"
        if not self._reserve(path, 8 * MIB):
            return
        try:
            with path.open(encoding="utf-8-sig") as stream:
                for index, line in enumerate(stream):
                    if index >= 10000:
                        self.warnings.add("日志过长，已跳过其余事件")
                        break
                    if not line.strip():
                        continue
                    event = unpack(line) if len(line) <= 256 * 1024 else {}
                    if event:
                        yield index, event
                    else:
                        self.warnings.add("日志包含未写完或损坏的事件")
        except (OSError, UnicodeError):
            self.warnings.add("部分事件不可读")
