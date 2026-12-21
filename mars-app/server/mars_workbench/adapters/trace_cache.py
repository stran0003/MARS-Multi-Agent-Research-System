"""Bounded, process-local caches for append-only trace artifacts."""

from __future__ import annotations

import json
import re
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from threading import Lock, RLock
from weakref import WeakValueDictionary

from .legacy_artifacts_io import Reader, finite_number

_guard = Lock()
_locks = WeakValueDictionary()


def run_lock(root: Path):
    # Active locks survive eviction. Nested log reads share the same run lock.
    key = root.absolute()
    with _guard:
        return _locks.setdefault(key, RLock())


class LRU:
    def __init__(self, capacity: int):
        self.capacity = capacity
        self.entries = OrderedDict()

    def get(self, key):
        with _guard:
            if key in self.entries:
                self.entries.move_to_end(key)
                return self.entries[key]

    def put(self, key, value):
        with _guard:
            self.entries[key] = value
            self.entries.move_to_end(key)
            if len(self.entries) > self.capacity:
                self.entries.popitem(last=False)


_logs = LRU(32)
_activities = LRU(8192)
indexes = LRU(16)


@dataclass(frozen=True)
class Signature:
    identity: tuple[int, int]
    size: int
    modified: int


def signature(file: Path) -> Signature:
    info = file.stat()
    return Signature((info.st_dev, info.st_ino), info.st_size, info.st_mtime_ns)


@dataclass
class Log:
    stamp: Signature
    offset: int
    lines: int
    records: list[tuple[int, dict]]
    warnings: list[str]
    anchor: bytes


def _unique(pairs) -> dict:
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError('duplicate field')
    return value


def _unfinished(error: Exception) -> bool:
    if isinstance(error, UnicodeDecodeError):
        return error.reason == 'unexpected end of data'
    if not isinstance(error, json.JSONDecodeError):
        return False
    suffix = error.doc[error.pos :]
    return (
        not suffix.strip()
        or error.msg.startswith('Unterminated')
        or any(token.startswith(suffix) for token in ('true', 'false', 'null'))
        or bool(re.fullmatch(r'\\?u[0-9a-fA-F]{0,3}|[eE][+-]?|[-.]', suffix))
    )


def _parse(raw: bytes, name: str, line: int, records: list, warnings: list):
    if not raw.strip():
        return
    try:
        value = json.loads(
            raw.decode('utf-8-sig'),
            object_pairs_hook=_unique,
            parse_float=finite_number,
            parse_constant=finite_number,
        )
        if not isinstance(value, dict):
            warnings.append(f'corrupt_line: {name}:{line}')
            return
        records.append((line, value))
    except (ValueError, RecursionError) as error:
        tail = not raw.endswith(b'\n') and _unfinished(error)
        warnings.append(f'{"incomplete_tail" if tail else "corrupt_line"}: {name}:{line}')


def _extend(file: Path, stamp: Signature, old: Log | None) -> Log:
    offset = lines = 0
    records, warnings = [], []
    anchor = b''
    with file.open('rb') as stream:
        if old and old.stamp.identity == stamp.identity and stamp.size > old.stamp.size:
            # Check a small boundary sample for truncate-and-regrow between polls.
            stream.seek(old.offset - len(old.anchor))
            if stream.read(len(old.anchor)) == old.anchor:
                offset, lines, anchor = old.offset, old.lines, old.anchor
                records, warnings = old.records.copy(), old.warnings.copy()
                # A valid unterminated object is visible, but still provisional.
                if records and records[-1][0] > lines:
                    records.pop()
                if warnings and warnings[-1].endswith(f':{lines + 1}'):
                    warnings.pop()
            else:
                stream.seek(0)
        while offset < stamp.size:
            raw = stream.readline(stamp.size - offset)
            if not raw:
                raise OSError('log truncated during read')
            _parse(raw, file.name, lines + 1, records, warnings)
            if not raw.endswith(b'\n'):
                break
            lines += 1
            offset += len(raw)
            anchor = (anchor + raw[-64:])[-64:]
    return Log(stamp, offset, lines, records, warnings, anchor)


def read_jsonl(reader: Reader, path: Path | str) -> list[tuple[int, dict]]:
    """Return a shared read-only snapshot with physical line numbers."""
    file = reader.root / path
    with run_lock(reader.root):
        if not reader.permitted(file):
            reader.warnings.append(f'missing_file: {file.name}')
            return []
        try:
            key = file.resolve()
            stamp = signature(file)
            log = _logs.get(key)
            if not log or stamp != log.stamp:
                log = _extend(file, stamp, log)
                _logs.put(key, log)
            reader.warnings.extend(log.warnings)
            return log.records
        except OSError:
            reader.warnings.append(f'unreadable_file: {file.name}')
            return []


class TraceReader(Reader):
    """Track referenced artifacts since in-place edits need not touch directory mtimes."""

    def __init__(self, root: Path):
        super().__init__(root)
        self.dependencies = {}

    def load(self, path):
        file = self.root / path
        if not self.permitted(file):
            self.dependencies[file] = None
            return None
        try:
            stamp = signature(file)
        except OSError:
            self.dependencies[file] = None
            return super().load(path)
        self.dependencies[file] = stamp
        if file.parent.name != 'activity':
            return super().load(path)
        entry = _activities.get(file)
        if entry and entry[0] == stamp:
            return entry[1]
        value = super().load(path)
        if value is not None:
            _activities.put(file, (stamp, value))
        return value


def index_stamp(root: Path):
    probe = Reader(root)
    directory = root / 'activity'
    try:
        logs = tuple(signature(root / name) if probe.permitted(name) else None
                     for name in ('events.jsonl', 'llm_calls.jsonl'))
        activity = None
        if probe.permitted(directory, directory=True):
            activity = (directory.stat().st_mtime_ns, sum(1 for _ in directory.iterdir()))
        return logs, activity, tuple(probe.warnings)
    except OSError:
        return None


def valid_dependencies(root: Path, dependencies: dict) -> bool:
    probe = Reader(root)
    try:
        for file, stamp in dependencies.items():
            if not probe.permitted(file):
                if stamp is not None or probe.warnings:
                    return False
            elif signature(file) != stamp:
                return False
        return True
    except OSError:
        return False
