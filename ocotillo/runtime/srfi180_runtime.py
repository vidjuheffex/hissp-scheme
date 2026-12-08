"""Incremental JSON input and output for SRFI 180."""

from __future__ import annotations

import io
import json
import math
import re
from fractions import Fraction
from itertools import batched

from ocotillo.runtime.pairs import Pair, py_to_list

from ocotillo.runtime import ports
from ocotillo.runtime.control_runtime import Parameter
from ocotillo.runtime.symbols import Symbol, string_to_symbol
from ocotillo.runtime.text import Character, string_q


_NULL = string_to_symbol("null")
_ARRAY_START = string_to_symbol("array-start")
_ARRAY_END = string_to_symbol("array-end")
_OBJECT_START = string_to_symbol("object-start")
_OBJECT_END = string_to_symbol("object-end")
_LITERALS = {"t": ("rue", True), "f": ("alse", False), "n": ("ull", _NULL)}
_WHITESPACE = frozenset(" \t\r\n")
_NUMBER_CHARS = frozenset("0123456789eE+-.")
_SURROGATE = re.compile(r"[\ud800-\udfff]")

json_number_of_character_limit = Parameter(math.inf)
json_nesting_depth_limit = Parameter(math.inf)


class JsonError(Exception):
    """A malformed JSON text, event, or Scheme representation."""


class _LimitError(JsonError):
    """A configured resource limit was exceeded while reading a value."""


def json_error_q(value):
    return isinstance(value, JsonError)


def json_error_reason(error):
    if not json_error_q(error):
        raise TypeError("json-error-reason expected a JSON error")
    return str(error)


def json_null_q(value):
    return value is _NULL


class _Characters:
    """One-character lookahead shared with subsequent reads on the same input."""

    def __init__(self, source):
        self.source = ports.current_input_port() if source is None else source
        self.generator = callable(self.source)
        if not self.generator and not (
            ports.textual_port_q(self.source) and ports.input_port_q(self.source)
        ):
            raise TypeError("expected a textual input port or character generator")

    def take(self):
        try:
            if self.generator:
                pending = ports._take_pending(self.source, 1)
                if pending is not None:
                    return pending
                ch = self.source()
            else:
                ch = ports.read_char(self.source)
        except UnicodeDecodeError as error:
            raise JsonError("invalid text encoding in JSON input") from error
        if ch is ports.EOF:
            return ch
        if not isinstance(ch, Character):
            raise JsonError("expected one character from JSON input")
        return ch.value

    def peek(self):
        ch = self.take()
        if ch is not ports.EOF:
            ports._push_back(self.source, ch)
        return ch


class _Reader:
    """Read one JSON value, optionally bounded by a record delimiter."""

    def __init__(self, chars, delimiter=None):
        self.chars = chars
        self.delimiter = delimiter
        self.finished = False
        self.count = 0
        self.character_limit = json_number_of_character_limit()
        self.depth_limit = json_nesting_depth_limit()

    def take(self):
        if self.finished:
            return ports.EOF
        ch = self.chars.take()
        if ch is ports.EOF or ch == self.delimiter:
            self.finished = True
            return ports.EOF
        if self.count >= self.character_limit:
            raise _LimitError("JSON character limit exceeded")
        self.count += 1
        return ch

    def nonspace(self):
        ch = self.take()
        while ch in _WHITESPACE:
            ch = self.take()
        return ch

    def string(self):
        token = ['"']
        while True:
            ch = self.take()
            if ch is ports.EOF:
                raise JsonError("unterminated JSON string")
            token.append(ch)
            if ch == '"':
                break
            if ch == "\\":
                ch = self.take()
                if ch is ports.EOF:
                    raise JsonError("unterminated JSON escape")
                token.append(ch)
        try:
            value = json.loads("".join(token))
        except json.JSONDecodeError as error:
            raise JsonError(error.msg) from error
        return _unicode_string(value)

    def scalar(self, ch):
        if ch == '"':
            return self.string()
        if ch in _LITERALS:
            suffix, value = _LITERALS[ch]
            for expected in suffix:
                if self.take() != expected:
                    raise JsonError("invalid JSON literal")
            return value
        if ch in _NUMBER_CHARS:
            token = [ch]
            while self.chars.peek() in _NUMBER_CHARS:
                token.append(self.take())
            try:
                value = json.loads("".join(token))
            except ValueError as error:
                raise JsonError("invalid JSON number") from error
            if isinstance(value, float) and not math.isfinite(value):
                raise JsonError("JSON number exceeds the finite numeric range")
            return value
        raise JsonError("expected a JSON value")


def _unicode_string(value):
    if _SURROGATE.search(value):
        raise JsonError("unpaired surrogate in JSON string")
    return value


def _events(reader):
    """Yield a single value's events with one stack entry per open container."""
    containers = []
    state = "value"
    while containers or state != "after":
        ch = reader.nonspace()
        if ch is ports.EOF and not containers:
            return
        if containers and ch == containers[-1] and state in ("first", "after"):
            containers.pop()
            yield _ARRAY_END if ch == "]" else _OBJECT_END
            state = "after"
        elif state == "after":
            if ch != ",":
                raise JsonError("expected a comma or the end of the JSON container")
            state = "key" if containers[-1] == "}" else "value"
        elif state == "key" or (state == "first" and containers[-1] == "}"):
            if ch != '"':
                raise JsonError("expected a string for a JSON object key")
            yield reader.string()
            if reader.nonspace() != ":":
                raise JsonError("expected a colon after the JSON object key")
            state = "value"
        elif ch in ("[", "{"):
            if len(containers) >= reader.depth_limit:
                raise _LimitError("JSON nesting depth limit exceeded")
            containers.append("]" if ch == "[" else "}")
            yield _ARRAY_START if ch == "[" else _OBJECT_START
            state = "first"
        else:
            yield reader.scalar(ch)
            state = "after"


def _generator(iterator):
    def generate():
        return next(iterator, ports.EOF)

    return generate


def json_generator(source=None):
    """Return a nullary Scheme generator for the next JSON text's events."""
    return _generator(_events(_Reader(_Characters(source))))


def _fold(events, proc, array_start, array_end, object_start, object_end, seed):
    parents = []
    for event in events:
        if event is _ARRAY_START or event is _OBJECT_START:
            parents.append(seed)
            seed = array_start(seed) if event is _ARRAY_START else object_start(seed)
        elif event is _ARRAY_END or event is _OBJECT_END:
            value = array_end(seed) if event is _ARRAY_END else object_end(seed)
            seed = proc(value, parents.pop())
        else:
            seed = proc(event, seed)
    return seed


def json_fold(
    proc, array_start, array_end, object_start, object_end, seed, source=None
):
    """Fold one JSON value, giving each open container its own seed."""
    return _fold(
        _events(_Reader(_Characters(source))),
        proc,
        array_start,
        array_end,
        object_start,
        object_end,
        seed,
    )


def _read_value(reader):
    def collect(value, items):
        if items is ports.EOF:
            return value
        items.append(value)
        return items

    def object_end(items):
        return py_to_list(
            Pair(string_to_symbol(key), value) for key, value in batched(items, 2)
        )

    return _fold(
        _events(reader),
        collect,
        lambda _: [],
        lambda items: items,
        lambda _: [],
        object_end,
        ports.EOF,
    )


def json_read(source=None):
    """Read one Scheme value, or EOF when the input contains only whitespace."""
    return _read_value(_Reader(_Characters(source)))


def _scheme_json_value(value):
    """Convert a decoded value, including nulls and strings inside vectors."""
    if value is None:
        return _NULL
    if type(value) is list:
        for index, item in enumerate(value):
            value[index] = _scheme_json_value(item)
    elif type(value) is str:
        return _unicode_string(value)
    elif type(value) is float and not math.isfinite(value):
        raise JsonError("JSON number exceeds the finite numeric range")
    return value


def _object_from_pairs(pairs):
    result = ()
    for key, value in reversed(pairs):
        entry = Pair(string_to_symbol(_unicode_string(key)), _scheme_json_value(value))
        result = Pair(entry, result)
    return result


def read_json_body(text):
    """Decode a complete Fetch body with the SRFI-180 representation and limits."""
    if (
        json_number_of_character_limit() == math.inf
        and json_nesting_depth_limit() == math.inf
    ):
        try:
            return _scheme_json_value(json.loads(text, object_pairs_hook=_object_from_pairs))
        except (ValueError, JsonError, RecursionError):
            # The iterative reader handles deep documents and supplies the same
            # Scheme diagnostics for malformed text as it does for streams.
            pass

    with io.StringIO(text) as port:
        value = json_read(port)
        if value is ports.EOF:
            raise JsonError("empty JSON response body")
        chars = _Characters(port)
        ch = chars.take()
        while ch in _WHITESPACE:
            ch = chars.take()
        if ch is not ports.EOF:
            raise JsonError("extra data after JSON response")
        return value


def _records(chars, delimiter):
    """Parse complete frames and resynchronize malformed RFC 7464 records at RS."""
    sequence = delimiter == "\x1e"

    def skip_to_delimiter():
        while (ch := chars.take()) is not ports.EOF and ch != delimiter:
            pass

    if sequence:
        skip_to_delimiter()
    while chars.peek() is not ports.EOF:
        reader = _Reader(chars, delimiter)
        try:
            value = _read_value(reader)
            if value is ports.EOF:
                raise JsonError("empty JSON record")
            trailing = reader.take()
            if (
                sequence
                and trailing is ports.EOF
                and (value is _NULL or isinstance(value, (bool, int, float)))
            ):
                raise JsonError("possibly truncated JSON sequence literal")
            while trailing in _WHITESPACE:
                trailing = reader.take()
            if trailing is not ports.EOF:
                raise JsonError("extra data after JSON record")
        except _LimitError:
            raise
        except JsonError:
            if not sequence:
                raise
            if not reader.finished:
                skip_to_delimiter()
        else:
            yield value


def json_lines_read(source=None):
    """Generate one Scheme value per JSON line."""
    return _generator(_records(_Characters(source), "\n"))


def json_sequence_read(source=None):
    """Generate the complete values of an RFC 7464 text sequence."""
    return _generator(_records(_Characters(source), "\x1e"))


def _scalar_value(value):
    """Validate a Scheme scalar and return its JSON encoder representation."""
    if value is _NULL:
        return None
    if string_q(value):
        return _unicode_string(str(value))
    if isinstance(value, (bool, int)):
        return value
    if isinstance(value, float) and math.isfinite(value):
        return value
    if isinstance(value, Fraction) and value.denominator == 1:
        return value.numerator
    raise JsonError("expected a JSON string, boolean, null, or finite JSON number")


def json_accumulator(destination):
    """Return a Scheme procedure consuming the same events as json-generator."""
    if callable(destination):
        write = destination
    elif ports.textual_port_q(destination) and ports.output_port_q(destination):
        write = destination.write
    else:
        raise TypeError(
            "expected a textual output port or character/string accumulator"
        )

    # Each frame stores its closing event and number of items so far. For an
    # object, an odd count means a key has been written and needs a value.
    frames = []
    started = False

    def accept(event):
        nonlocal started
        if event is ports.EOF:
            if frames or not started:
                raise JsonError("incomplete JSON event stream")
            return
        if event is _ARRAY_END or event is _OBJECT_END:
            if not frames or frames[-1][0] is not event:
                raise JsonError("mismatched JSON container end")
            if event is _OBJECT_END and frames[-1][1] % 2:
                raise JsonError("missing value for JSON object key")
            frames.pop()
            write("]" if event is _ARRAY_END else "}")
            return

        prefix = ""
        if frames:
            end, count = frames[-1]
            if end is _OBJECT_END and count % 2 == 0 and not string_q(event):
                raise JsonError("expected a string for a JSON object key")
            if end is _OBJECT_END and count % 2:
                prefix = ":"
            elif count:
                prefix = ","
        elif started:
            raise JsonError("extra event after a complete JSON value")

        if event is _ARRAY_START or event is _OBJECT_START:
            text = "[" if event is _ARRAY_START else "{"
        else:
            text = json.dumps(_scalar_value(event), ensure_ascii=False, allow_nan=False)
        write(prefix + text)
        started = True
        if frames:
            frames[-1][1] += 1
        if event is _ARRAY_START or event is _OBJECT_START:
            frames.append([_ARRAY_END if event is _ARRAY_START else _OBJECT_END, 0])

    return accept


def _object_items(alist):
    try:
        for entry in alist:
            if not isinstance(entry, Pair) or not isinstance(entry.car, Symbol):
                raise JsonError("expected an association list with symbol keys")
            yield entry.car.name
            yield entry.cdr
    except ValueError as error:
        raise JsonError("expected a proper, acyclic association list") from error


def _value_events(value):
    """Visit a Scheme value iteratively, rejecting cycles but allowing sharing."""
    frames = []
    active = set()
    while True:
        if isinstance(value, (list, Pair)) or value == ():
            ident = id(value)
            if ident in active:
                raise JsonError("circular JSON value")
            active.add(ident)
            if isinstance(value, list):
                frames.append((iter(value), _ARRAY_END, ident))
                yield _ARRAY_START
            else:
                frames.append((_object_items(value), _OBJECT_END, ident))
                yield _OBJECT_START
        else:
            _scalar_value(value)
            yield value

        while frames:
            items, end, ident = frames[-1]
            try:
                value = next(items)
                break
            except StopIteration:
                frames.pop()
                active.remove(ident)
                yield end
        else:
            return


def json_write(value, destination=None):
    """Validate an entire Scheme value before writing any part of its JSON text."""
    if destination is None:
        destination = ports.current_output_port()
    accept = json_accumulator(destination)
    for _ in _value_events(value):
        pass
    for event in _value_events(value):
        accept(event)
