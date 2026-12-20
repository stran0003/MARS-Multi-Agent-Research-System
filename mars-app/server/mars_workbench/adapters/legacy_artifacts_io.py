"""Read only regular files under a selected legacy root. Never follow paths in a record."""

from __future__ import annotations

import json
import math
import re
import stat
from pathlib import Path

import yaml

from ..domain.identity import RoundId


def obj(value) -> dict:
    return value if isinstance(value, dict) else {}


def rows(value) -> list[dict]:
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def text(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def finite_number(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("non-finite number")
    return number


class Reader:
    def __init__(self, run_dir: Path):
        self.root = run_dir.absolute()
        self.warnings: list[str] = []

    def permitted(self, path: Path | str, *, directory: bool = False) -> bool:
        try:
            current = self.root
            relative = (current / path).relative_to(current)
            if ".." in relative.parts:
                return False
            for part in ("", *relative.parts):
                current /= part
                info = current.lstat()
                if (
                    stat.S_ISLNK(info.st_mode)
                    or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                ):
                    self.warnings.append(f"Skipped linked artifact: {current.name}")
                    return False
            if directory:
                return stat.S_ISDIR(info.st_mode)
            if stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                return True
            self.warnings.append(f"Skipped non-regular or shared artifact: {current.name}")
        except FileNotFoundError:
            return False
        except (OSError, ValueError):
            self.warnings.append("Unreadable artifact")
        return False

    def dirs(self, parent: Path | str, pattern: str) -> list[Path]:
        path = self.root / parent
        if not self.permitted(path, directory=True):
            return []
        try:
            return sorted(
                child
                for child in path.iterdir()
                if re.fullmatch(pattern, child.name) and self.permitted(child, directory=True)
            )
        except OSError:
            self.warnings.append(f"Cannot list {path.name}")
            return []

    def rounds(self) -> list[Path]:
        return sorted(self.dirs("step1", r"r(?:0|[1-9][0-9]*)"), key=lambda p: RoundId(p.name))

    def read(self, path: Path | str, limit: int = 32 * 1024 * 1024) -> str:
        if not self.permitted(path):
            return ""
        file = self.root / path
        try:
            with file.open("rb") as stream:
                data = stream.read(limit + 1)
            if len(data) <= limit:
                return data.decode("utf-8-sig")
            self.warnings.append(f"Oversized artifact: {file.name}")
        except (OSError, UnicodeError):
            self.warnings.append(f"Cannot read {file.name}")
        return ""

    def load(self, path: Path | str) -> dict | list | None:
        raw = self.read(path)
        if raw:
            try:
                value = json.loads(raw, parse_float=finite_number, parse_constant=finite_number)
                if isinstance(value, (dict, list)):
                    return value
            except (ValueError, RecursionError):
                pass
            self.warnings.append(f"Invalid artifact: {Path(path).name}")
        return None

    def config(self, path: str) -> dict:
        try:
            return obj(yaml.safe_load(self.read(path, limit=1024 * 1024)))
        except (yaml.YAMLError, ValueError, RecursionError):
            self.warnings.append(f"Invalid configuration: {Path(path).name}")
            return {}
