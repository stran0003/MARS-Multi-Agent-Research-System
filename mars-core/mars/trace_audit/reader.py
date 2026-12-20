"""Read bounded run artifacts in place. Never follow links or payload-supplied paths."""

import json
import os
import re
import stat
from pathlib import Path

from .context_audit import unique_fields
from .replay_fields import unpack

MIB = 1024**2


def unsafe_link(info):
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)


class Reader:
    """Only known filenames and validated direct children are eligible. No paths from payloads."""

    def __init__(self, root):
        root = Path(root).absolute()
        if ".." in root.parts or root.drive.startswith("\\\\"):
            raise ValueError("请选择本地运行目录")
        for path in (*reversed(root.parents), root):
            info = path.lstat()
            if unsafe_link(info) or not stat.S_ISDIR(info.st_mode):
                raise ValueError("运行目录不能使用链接")
        self.root = root
        self.remaining = 24 * MIB
        self.warnings = set()
        self.count = 0

    def permitted(self, path, *, directory=False):
        try:
            current = self.root
            parts = path.relative_to(self.root).parts
            if not parts or ".." in parts:
                return False
            for part in parts:
                current = current / part
                info = current.lstat()
                if unsafe_link(info):
                    self.warnings.add("已跳过链接")
                    return False
            if directory:
                return stat.S_ISDIR(info.st_mode)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink > 1:
                self.warnings.add("已跳过链接或特殊文件")
                return False
            return True
        except FileNotFoundError:
            return False
        except (OSError, ValueError):
            self.warnings.add("部分产物不可读")
            return False

    def dirs(self, parent, pattern):
        path = self.root / parent
        if not self.permitted(path, directory=True):
            return []
        found = []
        try:
            with os.scandir(path) as entries:
                for i, entry in enumerate(entries):
                    if i >= 512 or len(found) >= 64:
                        self.warnings.add("目录数量超限")
                        break
                    if re.fullmatch(pattern, entry.name) and self.permitted(Path(entry.path), directory=True):
                        found.append(path / entry.name)
        except OSError:
            self.warnings.add("部分目录不可读")
        return sorted(found, key=lambda p: (len(p.name), p.name))

    def read(self, name, limit=2 * MIB):
        path = self.root / name
        if not self.permitted(path):
            return ""
        self.count += 1
        try:
            size = path.lstat().st_size
            if self.count > 2000 or size > min(limit, self.remaining):
                self.warnings.add("回放大小达到上限，已跳过部分产物")
                return ""
            with path.open("rb") as stream:
                raw = stream.read(size + 1)
            self.remaining -= len(raw)
            if len(raw) != size:
                self.warnings.add("产物正在变化，请刷新")
                return ""
            return raw.decode("utf-8-sig")
        except (OSError, UnicodeError):
            self.warnings.add("部分产物不可读")
            return ""

    def load(self, name):
        raw = self.read(name)
        if raw:
            try:
                return json.loads(raw, object_pairs_hook=unique_fields)
            except (ValueError, RecursionError):
                self.warnings.add("部分 JSON 产物无法解析")
        return None

    def collection(self, name, limit=512):
        """Do not infer uniqueness from the prefix of a longer list."""
        raw = self.load(name)
        if not isinstance(raw, list):
            return []
        if len(raw) > limit:
            self.warnings.add("索引条目超限，已跳过关联")
            return []
        return [v for v in raw if isinstance(v, dict)]

    def log(self):
        for i, line in enumerate(self.read("events.jsonl", 8 * MIB).splitlines()):
            if i >= 4000:
                self.warnings.add("回放仅保留前 4000 个日志行")
                break
            if not line.strip():
                continue
            data = unpack(line) if len(line) <= 256 * 1024 else {}
            if data:
                yield i, data
            else:
                self.warnings.add("日志包含未写完或损坏的事件")
