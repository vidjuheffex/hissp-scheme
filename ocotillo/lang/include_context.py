"""Bounded discovery of literal top-level include owners for editor buffers.

A source fragment has no independent lexical environment. Discover written
include declarations, then let the real compiler expand the selected owner.
Do not evaluate cond-expand branches, user macros, or library initializers
during discovery, and never guess between different possible owners.
"""

from __future__ import annotations

import os
from pathlib import Path

from ocotillo.lang import expand
from ocotillo.lang.read import SourceReader
from ocotillo.lang.source_cache import file_stamp

MAX_FILES = 512
MAX_ENTRIES = 8192
MAX_BYTES = 24 * 1024 * 1024
MAX_FILE = 2_000_000
MAX_DEPTH = 8
SKIP = frozenset({"__pycache__", "node_modules", "build", "dist", "venv"})


def operator(form):
    if type(form) is expand.Pair and expand.identifier_q(form.car):
        return expand.root(form.car).name
    return None


def declarations(forms, step, *, inside_library=False):
    """Inspect only written top-level declarations, not arbitrary data."""
    pending = [(form, inside_library, 0) for form in reversed(forms)]
    while pending:
        step()
        form, in_library, depth = pending.pop()
        head = operator(form)
        if head is None:
            continue
        yield head, form, in_library
        if depth >= 64:
            continue
        if head == "define-library" and not in_library:
            items = expand.list_items(form.cdr, head)
            pending.extend((child, True, depth + 1) for child in reversed(items[1:]))
        elif head == "begin":
            items = expand.list_items(form.cdr, head)
            pending.extend((child, in_library, depth + 1) for child in reversed(items))


def explicit_context(forms, step):
    """A standalone import or library declaration is not an inferred fragment."""
    try:
        return any(head in ("import", "define-library")
                   for head, _, _ in declarations(forms, step))
    except SyntaxError:
        return False


def include_count(text, owner, target, step):
    """Count direct literal includes in a source module with its own context."""
    # A fast prefilter for ordinary written filenames. Escaped filenames and
    # macro-generated includes are outside this discovery contract.
    if target.name not in text or "include" not in text.lower():
        return 0
    count = 0
    context = False
    try:
        reader = SourceReader(text, str(owner))
        for top in reader:
            for head, form, _ in declarations((top,), step):
                if head in ("import", "define-library"):
                    context = True
                elif head in ("include", "include-ci"):
                    for value in expand.list_items(form.cdr, head):
                        if type(value) is str:
                            try:
                                path = (owner.parent / value).resolve()
                            except (OSError, RuntimeError, ValueError):
                                continue
                            if path == target:
                                count += 1
            reader.forget()
    except (SyntaxError, RecursionError, ValueError, UnicodeError):
        # A malformed file may be a candidate, but the selected owner will
        # still be checked by the actual compiler. Never infer a count from
        # a substring or a comment.
        return count if context else 0
    return count if context else 0


def discover(project):
    """Return (unique direct owner or None, ambiguity/limit reason or None).

    Stamp search directories and candidate files, including non-matches,
    so a new owner or an edited include declaration invalidates the result.
    Restrict traversal to the project/source search roots, with hard bounds.
    """
    target = project.path
    roots = tuple(dict.fromkeys((target.parent, *project.configuration.library_path)))
    pending = [(root, 0) for root in reversed(roots)]
    seen_dirs = set()
    seen_files = {target}
    entries = 0
    total_bytes = 0
    owners = []
    limited = False

    def inspect(path):
        nonlocal total_bytes, limited
        path = path.resolve()
        if path in seen_files:
            return
        if len(seen_files) > MAX_FILES:
            limited = True
            return
        seen_files.add(path)
        project.step()
        stamp = file_stamp(path)
        project.stamps[str(path)] = stamp
        if str(path) in project.overlays:
            text = project.overlays[str(path)]
            size = len(text)
        else:
            if stamp is None:
                return
            size = stamp[-1]
            if size > MAX_FILE or total_bytes + size > MAX_BYTES:
                limited = True
                return
            try:
                with path.open(encoding="utf-8") as stream:
                    text = stream.read(MAX_FILE + 1)
            except (OSError, UnicodeError):
                limited = True
                return
            if file_stamp(path) != stamp:
                limited = True
                return
        total_bytes += size
        if len(text) > MAX_FILE or total_bytes > MAX_BYTES:
            limited = True
            return
        count = include_count(text, path, target, project.step)
        if count:
            owners.append((path, count))

    # An open, newly created owner can participate even before it is saved.
    for file in project.overlays:
        path = Path(file)
        if path.suffix in (".scm", ".sld") and any(
                path.is_relative_to(root) for root in roots):
            inspect(path)
    while pending and not limited:
        directory, depth = pending.pop()
        directory = directory.resolve()
        if directory in seen_dirs:
            continue
        seen_dirs.add(directory)
        project.stamps[str(directory)] = file_stamp(directory)
        try:
            with os.scandir(directory) as listing:
                for entry in listing:
                    entries += 1
                    if entries > MAX_ENTRIES:
                        limited = True
                        break
                    if entry.name.startswith(".") or entry.name in SKIP:
                        continue
                    path = Path(entry.path)
                    if path.suffix in (".scm", ".sld") and entry.is_file():
                        inspect(path)
                    elif entry.is_dir(follow_symlinks=False):
                        if depth < MAX_DEPTH:
                            pending.append((path, depth + 1))
                        else:
                            limited = True
                    if limited:
                        break
        except OSError:
            # A missing configured directory may appear later; its absent
            # stamp is tracked. Existing unreadable directories are uncertain.
            if project.stamps[str(directory)] is not None:
                limited = True
    if len(owners) > 1 or any(count > 1 for _, count in owners):
        return None, "Source fragment has multiple include contexts; open an enclosing source file."
    if limited:
        return None, "Include context search exceeded its limits; open the enclosing source file."
    if owners:
        return owners[0][0], None
    return None, None
