"""Immutable paths for SRFI 275, with percent escapes distinct from delimiters."""

from __future__ import annotations

from dataclasses import dataclass

from ocotillo.runtime.pairs import list_to_py, py_to_list
from ocotillo.runtime.srfi275_components import PATH, PATH_SEGMENT, component, contains, fail
from ocotillo.runtime.text import MutableString, string_q, string_text


@dataclass(frozen=True, slots=True)
class Path:
    absolute: bool
    segments: tuple[str, ...]


def make_path(absolute, segments):
    segments = tuple(segments)
    # A lone slash has no segments. Avoid a second internal spelling for "/".
    if segments == ("",):
        segments = ()
    return Path(absolute, segments)


def path_q(value):
    return isinstance(value, Path)


def require_path(value, who):
    if not path_q(value):
        fail(who, "not a path", value)
    return value


def relative_path_q(value):
    return path_q(value) and not value.absolute


def absolute_path_q(value):
    return path_q(value) and value.absolute


def empty_path_q(value):
    return relative_path_q(value) and not value.segments


def rfc3987_path_rootless_q(value):
    return relative_path_q(value) and bool(value.segments and value.segments[0])


def rfc3987_path_noscheme_q(value):
    return rfc3987_path_rootless_q(value) and ":" not in value.segments[0]


def rfc3987_path_abempty_q(value):
    return absolute_path_q(value) or empty_path_q(value)


def rfc3987_path_absolute_q(value):
    return absolute_path_q(value) and bool(value.segments and value.segments[0])


def empty_path():
    return Path(False, ())


def empty_absolute_path():
    return Path(True, ())


def serialize_path(path):
    return ("/" if path.absolute else "") + "/".join(path.segments)


def path_to_string(path):
    return MutableString(serialize_path(require_path(path, "path->string")))


def path_string_q(value):
    return path_q(value) or (string_q(value) and all(contains(PATH, c) for c in str(value)))


def parse_path(text, allowed=PATH_SEGMENT, *, strict=False, who="string->path", offset=0):
    absolute = text.startswith("/")
    raw = text[1:] if absolute else text
    if not raw:
        return make_path(absolute, ())
    pos = offset + int(absolute)
    segments = []
    for s in raw.split("/"):
        segments.append(component(s, allowed, who, encode=not strict, offset=pos))
        pos += len(s) + 1
    return make_path(absolute, segments)


def string_to_path(value):
    return parse_path(string_text(value, "string->path"))


def string_to_relative_path(value, noscheme=False):
    path = parse_path(string_text(value, "string->relative-path"), who="string->relative-path")
    if path.absolute:
        fail("string->relative-path", "leading slash", value)
    if noscheme is not False and path.segments and ":" in path.segments[0]:
        return Path(False, (".", *path.segments))
    return path


def string_to_absolute_path(value, nonempty=False):
    path = parse_path(string_text(value, "string->absolute-path"), who="string->absolute-path")
    if not path.absolute or (nonempty is not False and path.segments and not path.segments[0]):
        fail("string->absolute-path", "invalid absolute path shape", value)
    return path


def _list_path(values, absolute, option, who):
    segments = tuple(component(string_text(s, who), PATH_SEGMENT, who, encode=True)
                     for s in values)
    if segments and not segments[0] and (not absolute or option is not False):
        fail(who, "empty initial segment", values[0], 0)
    if not absolute and option is not False and segments and ":" in segments[0]:
        segments = (".", *segments)
    return make_path(absolute, segments)


def list_to_relative_path(items, noscheme=False):
    return _list_path(list_to_py(items)[0], False, noscheme, "list->relative-path")


def list_to_absolute_path(items, nonempty=False):
    return _list_path(list_to_py(items)[0], True, nonempty, "list->absolute-path")


def path_segments(path):
    return py_to_list(map(MutableString, require_path(path, "path-segments").segments))


def path_length(path):
    return len(require_path(path, "path-length").segments)


def check_index(path, k, who):
    require_path(path, who)
    if type(k) is not int or not 0 <= k < len(path.segments):
        fail(who, "invalid path index", k, path)


def path_ref(path, k):
    check_index(path, k, "path-ref")
    return MutableString(path.segments[k])


def path_update(path, k, value):
    check_index(path, k, "path-update")
    segment = component(string_text(value, "path-update"), PATH_SEGMENT, "path-update", encode=True)
    segments = (*path.segments[:k], segment, *path.segments[k + 1:])
    if not path.absolute and not segments[0]:
        fail("path-update", "empty initial segment", value, k, path)
    return make_path(path.absolute, segments)


def path_eq(*paths):
    for path in paths:
        require_path(path, "path=?")
    return all(a == b for a, b in zip(paths, paths[1:]))


def merge_paths(base, path, base_has_authority=False):
    require_path(base, "merge-paths")
    require_path(path, "merge-paths")
    if empty_path_q(base):
        return make_path(True, path.segments) if base_has_authority is not False else path
    return make_path(base.absolute, (*base.segments[:-1], *path.segments))


def build_path(*args):
    if not args:
        return empty_path()
    base, *segments = args
    if path_q(base):
        if empty_path_q(base):
            return _list_path(segments, False, False, "build-path")
        suffix = tuple(component(string_text(s, "build-path"), PATH_SEGMENT,
                                 "build-path", encode=True) for s in segments)
        combined = (*base.segments[:-1], *suffix)
        if not base.absolute and combined and not combined[0]:
            fail("build-path", "empty initial segment", args)
        return make_path(base.absolute, combined)
    return _list_path(args, False, False, "build-path")


def remove_dot_segments(path):
    require_path(path, "remove-dot-segments")
    segments = []
    trailing = False
    for segment in path.segments:
        if segment == ".":
            trailing = True
        elif segment == "..":
            if segments:
                segments.pop()
            trailing = True
        else:
            segments.append(segment)
            trailing = False
    if trailing:
        segments.append("")
    if not path.absolute and len(segments) > 1 and not segments[0]:
        return make_path(True, segments[1:])
    return make_path(path.absolute, segments)
