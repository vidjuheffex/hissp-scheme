"""Compiler-backed identifier completion for a single editor position.

Replace the token in a temporary source copy with a unique identifier.
The source reader can close unfinished lists at EOF. The compiler's binding
observer records the actual lexical environment at the probe. No separate
implementation of lexical scope, import transformations, or macro hygiene.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

from ocotillo import names
from ocotillo.lang import expand
from ocotillo.lang.read import _DELIMITERS
from ocotillo.lang.source_cache import file_stamp
from ocotillo.lang.source_info import Source
from ocotillo.lang.syntax import (
    Env, WrittenIdentifier, interop, lookup, module_of, plain_identifier_q, root,
)
from ocotillo.runtime.symbols import string_to_symbol

MAX_ITEMS = 200
_BOUNDARIES = _DELIMITERS | frozenset(("'", chr(96), ","))


def offset_at(source, position):
    """Translate a UTF-16 LSP position into a Python character offset."""
    line, character = position["line"], position["character"]
    if (type(line) is not int or type(character) is not int
            or not 0 <= line < len(source.starts) or character < 0):
        raise ValueError("invalid completion position")
    start = source.starts[line]
    end = source.starts[line + 1] - 1 if line + 1 < len(source.starts) else len(source.text)
    if end > start and source.text[end - 1] == "\r":
        end -= 1
    units = 0
    for index in range(start, end):
        if units == character:
            return index
        units += 2 if ord(source.text[index]) > 0xffff else 1
        if units > character:
            raise ValueError("completion position splits a UTF-16 surrogate pair")
    if units == character:
        return end
    raise ValueError("completion position is outside its line")


def lsp_position(source, offset):
    line, _ = source.position(offset)
    prefix = source.text[source.starts[line - 1]:offset]
    return {"line": line - 1, "character": len(prefix.encode("utf-16-le")) // 2}


def token_range(text, offset):
    # Delimiters come from the actual reader. Abbreviations are also
    # boundaries. An escaped identifier must not be mistaken for a plain
    # token: the probe must retain precisely this range through the reader.
    start = end = offset
    while start > 0 and text[start - 1] not in _BOUNDARIES:
        start -= 1
    while end < len(text) and text[end] not in _BOUNDARIES:
        end += 1
    return start, end


def ordinary_label(label):
    return (bool(label) and label != "." and not label.startswith("#")
            and not any(char in _BOUNDARIES for char in label))


def module_labels(home):
    # Exclude generated names and metadata-module internals. The real
    # compiler supplies these sets, including import-transformed names.
    for name in home.defined.keys() | home.origins.keys() | home.macros.keys():
        if not name.startswith(names.PRIVATE) or name.startswith(names.KEYWORD_PREFIX):
            yield names.demunge(name)
    yield from (root(identifier).name for identifier in home.boot)


def labels_at(env):
    frame = env
    while type(frame) is Env:
        # Macro-introduced aliases aren't names the caller can type.
        for identifier in frame.bindings:
            if plain_identifier_q(identifier):
                yield root(identifier).name
        frame = frame.parent
    yield from module_labels(module_of(env))


@dataclass
class Probe:
    file: str
    start: int
    prefix: str
    marker: str
    candidates: dict | None = None
    blocked: bool = False
    import_specs: list = field(default_factory=list)

    def observe_import(self, project, spec):
        span = project.span_of(spec)
        if span is not None and span.file == self.file and span.start <= self.start < span.end:
            self.import_specs.append(spec)

    def matches(self, identifier, span):
        return (span.file == self.file and span.start == self.start
                and span.end == self.start + len(self.marker)
                and root(identifier).name == self.marker)

    def observe(self, project, identifier, role, env):
        if role == "definition" or type(identifier) is not WrittenIdentifier:
            self.blocked = True
            return
        if self.blocked:
            return
        home = module_of(env)
        dot_syntax = home.binds(expand.DOT_SYNTAX)
        available = {}

        if dot_syntax and ".." in self.prefix:
            # Explicit module and source-resolvable class namespaces only.
            # Do not infer receiver types or execute Python attributes.
            mod, _, prefix = self.prefix.partition("..")
            path, dot, prefix = prefix.rpartition(".")
            if mod and not mod.startswith(".") and (not dot or (
                    path and all(part.isidentifier() for part in path.split(".")))):
                spelling = str(string_to_symbol(mod))
                record = project.python.namespace(spelling, path)
                if record is not None:
                    table, public = record
                    attributes = table if prefix.startswith("_") else public
                    for name in attributes:
                        project.step()
                        if name.startswith(prefix) and name.isidentifier():
                            attribute = path + dot + name
                            label = mod + ".." + attribute
                            available[label] = ("python", spelling, attribute)
        else:
            for label in set(labels_at(env)):
                project.step()
                if (label == self.marker or not label.startswith(self.prefix)
                        or not ordinary_label(label)):
                    continue
                symbol = string_to_symbol(label)
                if dot_syntax and interop(str(symbol)) is not None:
                    continue
                binding = lookup(symbol, env)
                available[label] = project.key_for(binding)

        self.offer(available)

    def observe_method(self, project, identifier, receiver):
        if type(identifier) is not WrittenIdentifier:
            self.blocked = True
            return
        if self.blocked:
            return
        prefix = self.prefix[1:]
        available = {}
        for name in project.python.receiver_method_names(receiver):
            project.step()
            if (not name.isidentifier() or not name.startswith(prefix)
                    or (name.startswith("_") and not prefix.startswith("_"))):
                continue
            key = project.method_key(receiver, name)
            if key is not None:
                available["." + name] = key
        self.offer(available)

    def offer(self, available):
        if self.candidates is None:
            self.candidates = available
        else:
            # A macro may duplicate the source occurrence into different
            # lexical contexts. Keep only the same bindings in all contexts.
            self.candidates = {
                label: key for label, key in self.candidates.items()
                if label in available and available[label] == key
            }

    def items(self, project, range_):
        if self.blocked or self.candidates is None:
            return []
        labels = sorted(self.candidates)
        result = []
        for label in labels[:MAX_ITEMS]:
            binding = project.describe(self.candidates[label])
            if binding is None:
                continue
            effective = binding
            while effective.get("implementation") is not None:
                effective = effective["implementation"]
            kind = {
                "syntax": 14, "procedure": 3, "class": 7,
                "module": 9, "variable": 6,
            }.get(binding["kind"])
            if kind is None:
                kind = {"procedure": 3, "class": 7, "module": 9}.get(effective["kind"], 6)
            signature = binding["signature"]
            detail = signature or ("local binding" if binding["scope"] == "local"
                                   else binding["origin"])
            if binding["status"] != "resolved":
                detail += f" ({binding['status']})"
            item = {
                "label": label, "kind": kind, "detail": detail[:1000],
                "textEdit": {"range": range_, "newText": label},
            }
            if binding["documentation"]:
                item["documentation"] = {
                    "kind": "plaintext", "value": binding["documentation"][:4000],
                }
            result.append(item)
        return result


def complete(request, *, source_cache=None):
    from ocotillo.lang.analysis import ProjectAnalysis

    path = Path(request["path"]).resolve()
    text = request.get("text")
    stamp = file_stamp(path)
    if text is None:
        if not path.is_file() or stamp is None or stamp[-1] > 2_000_000:
            raise ValueError("completion source unavailable or too large")
        with path.open(encoding="utf-8") as stream:
            text = stream.read(2_000_001)
        if file_stamp(path) != stamp:
            raise ValueError("source changed during completion")
    if len(text) > 2_000_000:
        raise ValueError("completion source exceeds size limit")

    original = Source(path, text)
    offset = offset_at(original, request["completion"])
    start, end = token_range(text, offset)
    prefix = text[start:offset]
    # Method completion needs a syntactically real dot-method head so
    # the compiler expands its receiver normally. Outside dot-syntax this
    # remains an ordinary Scheme identifier, as the written prefix would.
    lead = "." if prefix.startswith(".") and "." not in prefix[1:] else ""
    marker = lead + "ocotillo-completion-probe-" + uuid4().hex
    while marker in text:
        marker = lead + "ocotillo-completion-probe-" + uuid4().hex
    # Numeric components of a library name can be completed. Numeric
    # expressions elsewhere still never get identifier suggestions.
    numeric = bool(prefix and prefix[0].isdigit())
    if prefix.startswith("#") or text[start:end].startswith("#"):
        return {"completion": {"isIncomplete": False, "items": []},
                "stamps": {str(path): stamp}}

    probe = Probe(str(path), start, prefix, marker)
    synthetic = text[:start] + marker + text[end:]
    project = ProjectAnalysis(
        path, text=synthetic, overlays=request.get("overlays"),
        library_path=request.get("library_path", ()), source_cache=source_cache,
        completion=probe,
    )
    range_ = {"start": lsp_position(original, start), "end": lsp_position(original, end)}
    from ocotillo.lang.editor_queries import complete_import

    imported = complete_import(project, probe, range_)
    if imported is not None:
        return {"completion": imported,
                "stamps": project.stamps | project.python.stamps | {str(path): stamp}}
    items = [] if numeric else probe.items(project, range_)
    # Describing candidates can discover more Python source dependencies.
    stamps = project.stamps | project.python.stamps
    stamps[str(path)] = stamp
    return {
        "completion": {
            "isIncomplete": (not project.complete or
                             len(probe.candidates or ()) > MAX_ITEMS),
            "items": items,
        },
        "stamps": stamps,
    }
