"""Cursor queries over written source and compiler-resolved binding identities."""

from __future__ import annotations

import ast
import os
from pathlib import Path

from ocotillo import libraries, names
from ocotillo.lang import expand, module
from ocotillo.lang.completion import MAX_ITEMS, offset_at
from ocotillo.lang.read import IncompleteInput, LocatedSourceReader
from ocotillo.lang.source_cache import file_stamp
from ocotillo.lang.source_info import Source


def contains(node, offset):
    return node.start <= offset < node.end or (
        not node.complete and offset == node.end
    )


def chain_at(text, offset):
    """Written ancestry, including partially read lists; no semantic guesses."""
    reader = LocatedSourceReader(text)
    for _ in range(100_000):
        try:
            node = next(reader)
        except IncompleteInput:
            node = reader.partial
            if node is None:
                return ()
        except (StopIteration, SyntaxError, RecursionError, ValueError):
            return ()
        if contains(node, offset):
            chain = [node]
            while len(chain) < 128:
                child = next((child for child in node.children
                              if contains(child, offset)), None)
                if child is None:
                    break
                chain.append(child)
                node = child
            return tuple(chain)
        if node.start > offset or not node.complete:
            return ()
        reader.forget()
    return ()


def parameters(signature):
    """Parse existing display metadata without evaluating default expressions."""
    if signature.startswith("("):
        try:
            form = next(LocatedSourceReader(signature))
        except (StopIteration, SyntaxError, RecursionError, ValueError):
            return ()
        if not form.items:
            return ()
        items = list(form.items[1:])
        keywords = []
        if items and items[-1].opening == "(":
            keywords = [(item.symbol, "keyword") for item in items.pop().items]
        result = [(item.symbol, "positional") for item in items]
        if form.tail is not None:
            result.append((form.tail.symbol, "rest"))
        return tuple((name, kind) for name, kind in result + keywords if name)
    try:
        args = ast.parse("def _" + signature[signature.index("("):] + ":\n    pass").body[0].args
    except (ValueError, SyntaxError, AttributeError, RecursionError):
        return ()
    result = [(arg.arg, "posonly") for arg in args.posonlyargs]
    result += [(arg.arg, "positional") for arg in args.args]
    if args.vararg:
        result.append(("*" + args.vararg.arg, "rest"))
    result += [(arg.arg, "keyword") for arg in args.kwonlyargs]
    if args.kwarg:
        result.append(("**" + args.kwarg.arg, "kwargs"))
    return tuple(result)


def slot_at(items, offset):
    for index, item in enumerate(items):
        if offset <= item.end:
            return index
    return len(items)


def active_parameter(params, form, kind, offset):
    items = form.items
    arguments = items[2:] if kind in ("method", "keyword") else items[1:]
    if kind == "method" and len(items) > 1 and offset <= items[1].end:
        return None
    if kind == "keyword" and arguments and arguments[-1].opening == "(":
        group = arguments[-1]
        if group.start <= offset <= group.end:
            slot = slot_at(group.items, offset)
            index = slot - slot % 2
            if index >= len(group.items):
                return None
            name = group.items[index].symbol
            if name is None:
                return None
            for i, (label, category) in enumerate(params):
                if (category in ("positional", "keyword")
                        and (label == name or label.replace("_", "-") == name)):
                    return i
            return next((i for i, (_, category) in enumerate(params)
                         if category == "kwargs"), None)
        arguments = arguments[:-1]
    slot = slot_at(arguments, offset)
    positional = [i for i, (_, category) in enumerate(params)
                  if category in ("posonly", "positional")]
    if slot < len(positional):
        return positional[slot]
    return next((i for i, (_, category) in enumerate(params)
                 if category == "rest"), None)


def signature_help(request, *, source_cache=None):
    from ocotillo.lang.analysis import ProjectAnalysis
    from ocotillo.lang import ir

    project = ProjectAnalysis(
        request["path"], text=request.get("text"), overlays=request.get("overlays"),
        library_path=request.get("library_path", ()), source_cache=source_cache,
        signature=True,
    )
    path = str(project.path)
    source = project.sources.get(path)
    result = None
    if source is not None:
        offset = offset_at(source, request["signatureHelp"])
        for form in reversed(chain_at(source.text, offset)):
            sites = project.call_sites.get(form.start, ())
            if form.opening != "(" or len(sites) != 1:
                continue
            head_start, head_end, kind = next(iter(sites))
            if offset < head_end:
                continue
            keys = {event.key for event in project.occurrences
                    if event.span.file == path and event.span.start == head_start
                    and event.span.end == head_end and event.role == "reference"}
            if len(keys) != 1:
                break
            key = next(iter(keys))
            if key in project.receiver_types.invalid or (
                    type(key) is ir.Variable and key.assigned):
                break
            binding = project.describe(key)
            if binding is None or binding["status"] != "resolved":
                break
            effective = binding
            while effective.get("implementation") is not None:
                effective = effective["implementation"]
            signature = binding["signature"]
            if not signature or effective["kind"] not in ("procedure", "class"):
                break
            params = parameters(signature)
            entry = {"label": signature, "parameters": [{"label": name} for name, _ in params]}
            if binding["documentation"]:
                entry["documentation"] = {"kind": "plaintext",
                                          "value": binding["documentation"][:4000]}
            result = {"signatures": [entry], "activeSignature": 0}
            active = active_parameter(params, form, kind, offset)
            if active is not None:
                result["activeParameter"] = active
            break
    return {"signatureHelp": result, "stamps": project.stamps | project.python.stamps}


def library_declaration(project, path):
    """Read only a bounded prefix; the actual reader recognizes the declaration."""
    path = path.resolve()
    stamp = file_stamp(path)
    if stamp is None:
        return None
    project.stamps[str(path)] = stamp
    try:
        with path.open(encoding="utf-8") as stream:
            text = stream.read(16_384)
        if file_stamp(path) != stamp:
            return None
        reader = LocatedSourceReader(text, str(path))
        try:
            form = next(reader)
        except IncompleteInput:
            form = reader.partial
        if (form is None or len(form.items) < 2
                or form.items[0].symbol != "define-library"
                or not form.items[1].complete):
            return None
        spec = expand.import_spec(form.items[1].datum)
        if not isinstance(spec, tuple) or not spec:
            return None
        found = libraries.find(spec, configuration=project.configuration)
        if found.path is not None and found.path.resolve() == path:
            return spec
    except (OSError, UnicodeError, StopIteration, SyntaxError, ValueError,
            TypeError, RecursionError):
        pass
    return None


def library_names(project):
    """Bounded source discovery. Never run an installed library-path provider."""
    paths = list(libraries.bundled_libraries().values())
    roots = (*project.configuration.library_path, *project.configuration.package_path)
    pending = [(root, 0) for root in reversed(roots)]
    seen = set()
    count = 0
    truncated = False
    while pending and count < 8192 and len(paths) < 512:
        directory, depth = pending.pop()
        directory = directory.resolve()
        if directory in seen:
            continue
        seen.add(directory)
        project.stamps[str(directory)] = file_stamp(directory)
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    count += 1
                    if count > 8192 or len(paths) >= 512:
                        truncated = True
                        break
                    if entry.name.startswith(".") or entry.name in (
                            "__pycache__", "node_modules", "build", "dist"):
                        continue
                    if entry.name.endswith(".sld") and entry.is_file():
                        paths.append(Path(entry.path))
                    elif depth < 8 and entry.is_dir(follow_symlinks=False):
                        pending.append((Path(entry.path), depth + 1))
        except OSError:
            continue
    truncated |= bool(pending)
    found = set()
    for path in paths:
        project.step()
        spec = library_declaration(project, path)
        if spec is not None:
            found.add(spec)
    return found, truncated


def python_module_names(project, prefix):
    """Top-level source-visible Python names, without importing them."""
    found = {name for name in ("math", "builtins") if name.startswith(prefix)}
    count = 0
    for root in project.python.roots[:32]:
        project.stamps[str(root)] = file_stamp(root)
        try:
            with os.scandir(root) as entries:
                for entry in entries:
                    count += 1
                    if count > 4096:
                        return found, True
                    if not entry.name.startswith(prefix):
                        continue
                    path = Path(entry.path)
                    if path.suffix in (".py", ".pyi") and entry.is_file():
                        name = path.stem
                    elif entry.is_dir() and any(
                            (path / init).is_file() for init in ("__init__.py", "__init__.pyi")):
                        name = entry.name
                    else:
                        continue
                    if name.isidentifier() and not name.startswith("_"):
                        found.add(name)
        except OSError:
            continue
    return found, False


def display_part(part):
    return names.demunge(part) if isinstance(part, str) else str(part)


def library_label(spec):
    return "(" + " ".join(map(display_part, spec)) + ")"


def simple_item(label, detail, range_, kind=9):
    return {"label": label, "kind": kind, "detail": detail,
            "textEdit": {"range": range_, "newText": label}}


def library_items(project, spec, marker, prefix, range_):
    known, truncated = library_names(project)
    result = {}
    if spec == marker:
        for library in known:
            label = library_label(library)
            if label[1:].startswith(prefix):
                result[label] = simple_item(label, "Scheme library", range_)
        python, partial = python_module_names(project, prefix)
        truncated |= partial
        for name in python:
            result[name] = simple_item(name, "Python module (source)", range_)
    elif isinstance(spec, tuple) and spec.count(marker) == 1:
        index = spec.index(marker)
        before, after = spec[:index], spec[index + 1:]
        for library in sorted(known, key=library_label):
            if (len(library) <= index or library[:index] != before
                    or (after and library[index + 1:] != after)):
                continue
            label = display_part(library[index])
            if label.startswith(prefix):
                result.setdefault(label, simple_item(label, library_label(library), range_))
        if index == 0 and not after:
            for name in ("only", "except", "prefix", "rename"):
                if name.startswith(prefix):
                    result.setdefault(name, simple_item(name, "Import set operator", range_, 14))
    return result, truncated


def has_marker(spec, marker):
    if isinstance(spec, tuple):
        return any(has_marker(item, marker) for item in spec)
    return spec == marker


def import_items(project, probe, spec, marker, range_):
    """Use the actual import planner for nested only/except/prefix/rename sets."""
    if not isinstance(spec, tuple) or not spec:
        return library_items(project, spec, marker, probe.prefix, range_)
    operator = names.restore_keyword(spec[0]) if isinstance(spec[0], str) else None
    if operator not in ("only", "except", "prefix", "rename"):
        return library_items(project, spec, marker, probe.prefix, range_)
    if len(spec) < 2:
        return {}, False
    if has_marker(spec[1], marker):
        return import_items(project, probe, spec[1], marker, range_)
    if operator in ("only", "except") and marker in spec[2:]:
        excluded = set(name for name in spec[2:] if isinstance(name, str) and name != marker)
    elif operator == "rename" and any(
            isinstance(clause, tuple) and clause and clause[0] == marker
            for clause in spec[2:]):
        excluded = {clause[0] for clause in spec[2:] if isinstance(clause, tuple)
                    and clause and isinstance(clause[0], str) and clause[0] != marker}
    else:
        return {}, False
    try:
        values, macros, _ = module._import_plan(spec[1], origins=True, provider=project.provider)
    except (SyntaxError, ImportError, NameError, OSError, ValueError, TypeError):
        return {}, True
    candidates = {}
    for name, (_, origin) in values.items():
        label = names.demunge(name)
        if label.startswith(probe.prefix) and label not in {names.demunge(n) for n in excluded}:
            candidates[label] = project.origin_key(*origin)
    for name, macro in macros.items():
        label = names.demunge(name)
        if label.startswith(probe.prefix) and label not in {names.demunge(n) for n in excluded}:
            candidates[label] = macro
    probe.candidates = candidates
    return {item["label"]: item for item in probe.items(project, range_)}, len(candidates) > MAX_ITEMS


def complete_import(project, probe, range_):
    if not probe.import_specs:
        return None
    # A bare file may not have imported the quote binding yet. The compiler
    # then treats the reader's quote expansion as an unresolved call. An
    # editor should not suggest imports inside a written quote abbreviation
    # even in that incomplete program. Preserve the reader's written intent.
    source = project.sources.get(probe.file)
    if source is not None and any(
            node.opening == "'" for node in chain_at(source.text, probe.start)):
        return {"isIncomplete": False, "items": []}
    from ocotillo.runtime.symbols import string_to_symbol

    marker = str(string_to_symbol(probe.marker))
    result = None
    truncated = False
    for datum in probe.import_specs:
        try:
            spec = expand.import_spec(datum)
        except (SyntaxError, ValueError, RecursionError):
            continue
        if not has_marker(spec, marker):
            continue
        items, partial = import_items(project, probe, spec, marker, range_)
        truncated |= partial
        result = items if result is None else {
            label: item for label, item in result.items() if items.get(label) == item
        }
    if result is None:
        return None
    labels = sorted(result)
    return {"isIncomplete": truncated or len(labels) > MAX_ITEMS,
            "items": [result[label] for label in labels[:MAX_ITEMS]]}
