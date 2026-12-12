"""Bounded cache of read-only source input for editor analysis.

Entries are selected by file, reader options and exact source text. The
cache never holds a ModuleEnv, macro transformer, IR, or semantic binding
index. Every expansion creates fresh lexical environments. The caller may
only reuse reader graphs while no program or user transformer can mutate
them (the source-only analysis driver meets that restriction).
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass


def file_stamp(path):
    try:
        info = path.stat()
    except OSError:
        return None
    return [info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns, info.st_size]


@dataclass(slots=True)
class CachedSource:
    text: str
    data: object


class SourceCache:
    def __init__(self, *, max_entries=128, max_chars=4_000_000):
        self.max_entries = max_entries
        self.max_chars = max_chars
        self.entries = OrderedDict()
        self.chars = 0
        self.hits = 0
        self.misses = 0

    def get(self, key, text):
        entry = self.entries.get(key)
        if entry is not None and entry.text == text:
            self.entries.move_to_end(key)
            self.hits += 1
            return entry.data
        self.misses += 1
        return None

    def put(self, key, text, data):
        old = self.entries.pop(key, None)
        if old is not None:
            self.chars -= len(old.text)
        if len(text) > self.max_chars or self.max_entries < 1:
            return
        self.entries[key] = CachedSource(text, data)
        self.chars += len(text)
        while len(self.entries) > self.max_entries or self.chars > self.max_chars:
            _, old = self.entries.popitem(last=False)
            self.chars -= len(old.text)
