"""The Scheme reader.

One reader serves source files, the REPL, `include`, `load`, and the `read`
procedure of `(scheme read)`. It parses one external representation at a time
and stops right after it, so a caller can evaluate each form before reading
the next, and `read` mixes freely with `read-char`, `peek-char`, and
`read-line` on the same port.

The data are the values `quote` gives: lists are `Pair` chains ending in `()`,
symbols are interned `Symbol`s, vectors are Python lists, bytevectors are
`bytearray`, characters are `Character`, and `#t` and `#f` are `True` and
`False`. A string is a `MutableString` from `read`, as R7RS asks of a fresh
datum, and an immutable `str` from source, where it's a literal.

Supported syntax beyond plain data: the `#'`, `'`, `` ` ``, `,`, and `,@`
abbreviations, `;` and nested `#| |#` comments, `#;` datum comments, `|...|`
symbols, datum labels (`#0=` and `#0#`), and the `#!fold-case` and
`#!no-fold-case` directives, which apply to the port or text for later reads.

Python interop needs nothing from the reader but symbols: `module..name`,
`.method`, and `object.attribute` are ordinary identifiers here, and the
expander gives them their meaning (see `ocotillo.lang.syntax`).

Read errors raise `SyntaxError`, which satisfies `read-error?`. Text that ends
inside a datum raises `IncompleteInput`, so a REPL can ask for another line.
A source reader also records the offset where each list began, for error
messages and for the line numbers of compiled code.
"""

from __future__ import annotations

import re
import weakref
from bisect import bisect_right
from dataclasses import dataclass

from ocotillo import HOMOGENEOUS_VECTOR_TAGS
from ocotillo.runtime.numeric_syntax import string_to_number
from ocotillo.runtime.pairs import Pair
from ocotillo.runtime.ports import EOF, _input, _push_back, _read
from ocotillo.runtime.symbols import Symbol, string_to_symbol
from ocotillo.runtime.text import MutableString, parse_character

_DELIMITERS = frozenset(' \t\n\r\f\v()";|')
_WHITESPACE = frozenset(" \t\n\r\f\v")
_STRING_ESCAPES = {
    "a": "\a",
    "b": "\b",
    "t": "\t",
    "n": "\n",
    "r": "\r",
    '"': '"',
    "\\": "\\",
    "|": "|",
}
_ABBREVIATIONS = {
    "'": string_to_symbol("quote"),
    "`": string_to_symbol("quasiquote"),
    ",": string_to_symbol("unquote"),
    ",@": string_to_symbol("unquote-splicing"),
}

_fold_case_ports = weakref.WeakKeyDictionary()
_fold_case_unweakrefable = {}


class IncompleteInput(SyntaxError):
    """The text ended inside a datum; more input could complete it."""


def _fold_case_q(port):
    try:
        return _fold_case_ports.get(port, False)
    except TypeError:
        return _fold_case_unweakrefable.get(id(port), (None, False))[1]


def _set_fold_case(port, fold):
    try:
        _fold_case_ports[port] = fold
    except TypeError:
        _fold_case_unweakrefable[id(port)] = (port, fold)


class _Dot:
    pass


class _Close:
    pass


_DOT = _Dot()
_CLOSE = _Close()


class _Placeholder:
    __slots__ = ("label",)

    def __init__(self, label):
        self.label = label


# ---------------------------------------------------------------------------
# Character sources
# ---------------------------------------------------------------------------


class _PortSource:
    """Characters of a textual input port, sharing its pushback buffer."""

    __slots__ = ("port",)

    # A port that ends inside a datum has no more to give.
    incomplete = SyntaxError

    def __init__(self, port):
        self.port = port

    def next(self):
        return _read(self.port, 1)

    def push_back(self, char):
        _push_back(self.port, char)

    def offset(self):
        return None

    def fold_case(self):
        return _fold_case_q(self.port)

    def set_fold_case(self, fold):
        _set_fold_case(self.port, fold)

    def location(self, offset):
        return None


class _TextSource:
    """Characters of a source text, with the line and column of any offset."""

    __slots__ = ("text", "index", "filename", "_fold_case", "_line_starts")

    incomplete = IncompleteInput

    def __init__(self, text, filename=None, fold_case=False):
        self.text = text
        self.index = 0
        self.filename = filename
        self._fold_case = fold_case
        self._line_starts = None

    def next(self):
        index = self.index
        if index >= len(self.text):
            return ""
        self.index = index + 1
        return self.text[index]

    def push_back(self, char):
        self.index -= len(char)

    def offset(self):
        return self.index

    def fold_case(self):
        return self._fold_case

    def set_fold_case(self, fold):
        self._fold_case = fold

    def location(self, offset):
        """One-based line and column of a character offset."""
        starts = self._line_starts
        if starts is None:
            starts = self._line_starts = [0, *(m.end() for m in re.finditer("\n", self.text))]
        line = bisect_right(starts, offset)
        return line, offset - starts[line - 1] + 1

    def line_text(self, line):
        self.location(0)
        starts = self._line_starts
        end = starts[line] if line < len(starts) else len(self.text)
        return self.text[starts[line - 1] : end]


# ---------------------------------------------------------------------------
# The reader
# ---------------------------------------------------------------------------


class _Reader:
    def __init__(self, source, *, mutable_strings, positions=None):
        self.source = source
        self.next = source.next
        self.push_back = source.push_back
        self.fold_case = source.fold_case()
        # Tells the tokens that keep their case where case is folded.
        self.keep_case = None
        self.mutable_strings = mutable_strings
        self.positions = positions
        self.labels = {}

    # Errors ---------------------------------------------------------------

    def error(self, message, error=SyntaxError):
        message = f"read: {message}"
        offset = self.source.offset()
        if offset is None:
            return error(message)
        offset = max(0, min(offset, len(self.source.text)) - 1)
        line, column = self.source.location(offset)
        return error(
            message, (self.source.filename, line, column, self.source.line_text(line))
        )

    def end_of_file(self, what):
        return self.error(f"end of file inside {what}", self.source.incomplete)

    # Characters -----------------------------------------------------------

    def peek(self):
        char = self.next()
        if char:
            self.push_back(char)
        return char

    def expect(self, what):
        char = self.next()
        if not char:
            raise self.end_of_file(what)
        return char

    # Atmosphere -----------------------------------------------------------

    def skip_line_comment(self):
        while True:
            char = self.next()
            if not char or char == "\n":
                return

    def skip_block_comment(self):
        depth = 1
        previous = ""
        while depth:
            char = self.expect("#| comment")
            if previous == "|" and char == "#":
                depth -= 1
                char = ""
            elif previous == "#" and char == "|":
                depth += 1
                char = ""
            previous = char

    # Tokens ---------------------------------------------------------------

    def token(self, start=""):
        chars = [start]
        while True:
            char = self.next()
            if not char:
                break
            if char in _DELIMITERS:
                self.push_back(char)
                break
            chars.append(char)
        return "".join(chars)

    def escaped_text(self, quote, what):
        chars = []
        while True:
            char = self.expect(what)
            if char == quote:
                return "".join(chars)
            if char != "\\":
                chars.append(char)
                continue
            char = self.expect(what)
            if char in _STRING_ESCAPES:
                chars.append(_STRING_ESCAPES[char])
            elif char in "xX":
                digits = []
                while (char := self.expect(what)) != ";":
                    digits.append(char)
                try:
                    chars.append(chr(int("".join(digits), 16)))
                except (ValueError, OverflowError):
                    raise self.error(
                        f"bad hex escape \\x{''.join(digits)}; in {what}"
                    ) from None
            elif char in " \t\n\r":
                self.line_continuation(char, what)
            else:
                raise self.error(f"unknown escape \\{char} in {what}")

    def line_continuation(self, char, what):
        while char in " \t":
            char = self.expect(what)
        if char == "\r" and self.peek() == "\n":
            char = self.next()
        if char not in "\r\n":
            raise self.error(f"backslash before non-newline in {what}")
        while (char := self.peek()) and char in " \t":
            self.next()

    # Data -----------------------------------------------------------------

    def datum(self):
        """Read the next datum; the end of the text is the EOF object."""

        item = self.item()
        if item is _CLOSE:
            raise self.error("unexpected )")
        if item is _DOT:
            raise self.error("unexpected .")
        return item

    def required_datum(self, what):
        item = self.datum()
        if item is EOF:
            raise self.end_of_file(what)
        return item

    def item(self):
        while True:
            char = self.next()
            if not char:
                return EOF
            if char in _WHITESPACE:
                continue
            if char == ";":
                self.skip_line_comment()
                continue
            result = self._item(char)
            if result is not None:
                return result

    def _item(self, char):
        """Read from the first non-atmosphere character of an item."""
        if char == "#":
            return self.hash_syntax()
        if char == "(":
            return self.list_tail()
        if char == ")":
            return _CLOSE
        if char == '"':
            text = self.escaped_text('"', "string")
            return MutableString(text) if self.mutable_strings else text
        if char == "|":
            return string_to_symbol(self.escaped_text("|", "|symbol|"))
        if char in "'`,":
            start = self.source.offset()
            if char == "," and self.peek() == "@":
                self.next()
                char = ",@"
            datum = self.required_datum(char)
            return self.located(Pair(_ABBREVIATIONS[char], Pair(datum, ())), start)
        return self.atom(self.token(char))

    def located(self, pair, start):
        if self.positions is not None and start is not None:
            self.positions[id(pair)] = start - 1
        return pair

    def atom(self, token):
        if token == ".":
            return _DOT
        number = string_to_number(token)
        if number is not False:
            return number
        if self.fold_case and not (self.keep_case is not None and self.keep_case(token)):
            token = token.casefold()
        return string_to_symbol(token)

    def close_incomplete_list(self, opening):
        # Normal read/compile behavior is unchanged.
        return False

    def list_tail(self):
        start = self.source.offset()
        items = []
        tail = ()
        while True:
            item = self.item()
            if item is EOF:
                if self.close_incomplete_list(start):
                    break
                raise self.end_of_file("list")
            if item is _CLOSE:
                break
            if item is _DOT:
                if not items:
                    raise self.error(". at the start of a list")
                tail = self.required_datum("dotted list")
                closing = self.item()
                if closing is EOF:
                    raise self.end_of_file("dotted list")
                if closing is not _CLOSE:
                    raise self.error("expected ) after dotted tail")
                break
            items.append(item)
        result = tail
        for item in reversed(items):
            result = Pair(item, result)
        if items:
            self.located(result, start)
        return result

    def sequence(self, what):
        if self.next() != "(":
            raise self.error(f"expected ( after {what}")
        items = []
        while True:
            item = self.item()
            if item is EOF:
                raise self.end_of_file(f"{what}(...)")
            if item is _CLOSE:
                return items
            if item is _DOT:
                raise self.error(f"unexpected . in {what}(...)")
            items.append(item)

    def hash_syntax(self):
        """Datum after `#`, or None for comments and directives."""

        start = self.source.offset()
        char = self.expect("# syntax")
        if char == "'":
            datum = self.required_datum("syntax abbreviation")
            return self.located(Pair(string_to_symbol("syntax"), Pair(datum, ())), start)
        if char == "|":
            self.skip_block_comment()
            return None
        if char == ";":
            self.required_datum("#; comment")
            return None
        if char == "!":
            directive = self.token()
            if directive == "fold-case":
                self.fold_case = True
            elif directive == "no-fold-case":
                self.fold_case = False
            else:
                raise self.error(f"unknown directive #!{directive}")
            self.source.set_fold_case(self.fold_case)
            return None
        if char == "(":
            self.push_back(char)
            return self.sequence("#")
        if char == "\\":
            return self.character()
        if char.isdigit():
            return self.label(char)
        token = self.token(char)
        lowered = token.lower()
        if lowered in ("t", "true"):
            return True
        if lowered in ("f", "false"):
            return False
        if lowered == "u8":
            items = self.sequence("#u8")
            if not all(type(item) is int and 0 <= item <= 255 for item in items):
                raise self.error("#u8(...) elements must be bytes (0-255)")
            return bytearray(items)
        if lowered in HOMOGENEOUS_VECTOR_TAGS:
            from ocotillo.runtime.srfi160_runtime import from_elements

            try:
                return from_elements(lowered, self.sequence("#" + lowered))
            except (ValueError, TypeError, OverflowError) as error:
                raise self.error(
                    f"#{lowered}(...) contains an invalid element: {error}"
                ) from error
        number = string_to_number("#" + token)
        if number is not False:
            return number
        raise self.error(f"bad # syntax #{token}")

    def character(self):
        first = self.expect("character")
        name = first if first in _DELIMITERS else self.token(first)
        try:
            return parse_character(name, fold_case=self.fold_case)
        except SyntaxError as error:
            raise self.error(str(error)) from None

    def label(self, digit):
        digits = [digit]
        while (char := self.expect("datum label")).isdigit():
            digits.append(char)
        label = int("".join(digits))
        if char == "#":
            if label not in self.labels:
                raise self.error(f"undefined datum label #{label}#")
            return self.labels[label]
        if char != "=":
            raise self.error(f"bad datum label #{label}{char}")
        placeholder = _Placeholder(label)
        self.labels[label] = placeholder
        datum = self.required_datum(f"#{label}=")
        if datum is placeholder:
            raise self.error(f"datum label #{label}= refers only to itself")
        self.labels[label] = datum
        _patch(datum, placeholder, datum)
        return datum


def _patch(datum, placeholder, value):
    """Replace `placeholder` with `value` throughout `datum`'s structure."""

    seen = set()
    stack = [datum]
    while stack:
        node = stack.pop()
        if id(node) in seen:
            continue
        seen.add(id(node))
        if node.__class__ is Pair:
            if node.car is placeholder:
                node.car = value
            else:
                stack.append(node.car)
            if node.cdr is placeholder:
                node.cdr = value
            else:
                stack.append(node.cdr)
        elif node.__class__ is list:
            for index, item in enumerate(node):
                if item is placeholder:
                    node[index] = value
                else:
                    stack.append(item)


def reference(index):
    """What a part given to `linked` has where the part of that index goes."""
    return _Placeholder(index)


def linked(datum, *parts):
    """The value of a literal that has a datum label in it. Compiled code calls this.

    `parts` are the pairs and vectors that the literal has more than once,
    newly built, and `datum` is the literal. Each has `reference(index)`
    where it has one of `parts`, and this puts the part there.
    """
    stack = [datum, *parts]
    while stack:
        node = stack.pop()
        if node.__class__ is Pair:
            item = node.car
            if item.__class__ is _Placeholder:
                node.car = parts[item.label]
            elif item.__class__ is Pair or item.__class__ is list:
                stack.append(item)
            item = node.cdr
            if item.__class__ is _Placeholder:
                node.cdr = parts[item.label]
            elif item.__class__ is Pair or item.__class__ is list:
                stack.append(item)
        elif node.__class__ is list:
            for index, item in enumerate(node):
                if item.__class__ is _Placeholder:
                    node[index] = parts[item.label]
                elif item.__class__ is Pair or item.__class__ is list:
                    stack.append(item)
    return parts[datum.label] if datum.__class__ is _Placeholder else datum


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------


def read(port=None):
    """R7RS `read`: the next datum from a textual input port, or the EOF object."""
    return _Reader(_PortSource(_input(port, "read")), mutable_strings=True).datum()


_INTERPRETER_LINE = re.compile(r"#![ /][^\n]*")


@dataclass(frozen=True, slots=True, eq=False)
class Occurrence:
    """One written datum, with half-open character offsets.

    The datum still uses the ordinary reader's representation. In particular
    all occurrences of a symbol still have the same interned Symbol object.
    Children are written occurrences, not edges of the possibly cyclic datum
    graph. An abbreviation has its written operand, not a fabricated keyword.
    """

    datum: object
    start: int
    end: int
    opening: str
    children: tuple[Occurrence, ...] = ()
    complete: bool = True

    @property
    def symbol(self):
        if self.opening != "#" and not self.children and isinstance(self.datum, Symbol):
            return self.datum.name
        return None

    @property
    def items(self):
        if self.opening != "(":
            return ()
        result = []
        for child in self.children:
            if child.datum is _DOT or child.datum is _CLOSE:
                break
            result.append(child)
        return tuple(result)

    @property
    def tail(self):
        for i, child in enumerate(self.children[:-1]):
            if child.datum is _DOT:
                tail = self.children[i + 1]
                return None if tail.datum is _CLOSE else tail
        return None


class _LocatedReader(_Reader):
    """Collect written occurrences without changing any Scheme values."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.occurrences = []

    def _item(self, char):
        start = self.source.offset() - 1
        outer = self.occurrences
        children = self.occurrences = []
        try:
            datum = super()._item(char)
        except IncompleteInput:
            # Keep the written ancestry of unfinished abbreviations too.
            # A partial quoted list must not become an executable-looking
            # expression for editor queries.
            if char in ("(", "'", "`", ","):
                outer.append(Occurrence(None, start, self.source.offset(), char,
                                        tuple(children), complete=False))
            raise
        finally:
            self.occurrences = outer
        # Commented datums and directives never become written expressions.
        if datum is not None:
            outer.append(Occurrence(datum, start, self.source.offset(), char,
                                    tuple(children)))
        return datum


class SourceReader:
    """Iterate over the data of a source text, one read per step.

    `positions` maps the `id` of each list read to the offset of its opening
    parenthesis. An entry is good while its list is alive, so `forget` drops
    them once a form has been compiled.
    """

    _reader_type = _Reader

    def __init__(self, text, filename=None, *, fold_case=False, keep_case=None):
        # A leading interpreter line isn't Scheme. Blank it, keeping line numbers.
        if match := _INTERPRETER_LINE.match(text):
            text = " " * match.end() + text[match.end() :]
        self.filename = filename
        self.positions = {}
        self._source = _TextSource(text, filename, fold_case)
        self._reader = self._reader_type(
            self._source, mutable_strings=False, positions=self.positions
        )
        self._reader.keep_case = keep_case

    def __iter__(self):
        return self

    def __next__(self):
        datum = self._reader.datum()
        if datum is EOF:
            raise StopIteration
        return datum

    def location(self, datum):
        """One-based (line, column) where a list read from this text began, or None."""
        offset = self.positions.get(id(datum))
        return None if offset is None else self._source.location(offset)

    def position(self, offset):
        """One-based (line, column) of an offset in the text."""
        return self._source.location(offset)

    def line(self, number):
        """The text of a line, for an error message."""
        return self._source.line_text(number)

    def forget(self):
        self.positions.clear()


class _SyntaxReader(_Reader):
    """Read compiler syntax with individual identifier and list occurrences."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.ranges = {}
        self.close_budget = 0
        self.recovered_lists = []

    def close_incomplete_list(self, opening):
        if self.close_budget <= 0:
            return False
        self.close_budget -= 1
        self.recovered_lists.append(opening - 1)
        return True

    def _item(self, char):
        from ocotillo.lang.syntax import SourceSpan, WrittenIdentifier

        start = self.source.offset() - 1
        datum = super()._item(char)
        if (type(datum) is Symbol and char != "#") or type(datum) is Pair:
            line, column = self.source.location(start)
            span = SourceSpan(self.source.filename, start, self.source.offset(), line, column)
            if type(datum) is Symbol:
                return WrittenIdentifier(datum, span)
            self.ranges.setdefault(id(datum), (datum, span))
        return datum


class SyntaxSourceReader(SourceReader):
    """Opt-in compiler input; not an alternative Scheme datum reader."""

    _reader_type = _SyntaxReader

    def __init__(self, text, filename=None, *, fold_case=False, keep_case=None,
                 close_lists=0, recover_delimiters=False):
        super().__init__(text, filename, fold_case=fold_case, keep_case=keep_case)
        self._reader.close_budget = close_lists
        self.recover_delimiters = recover_delimiters
        self.read_errors = []

    def __next__(self):
        if not self.recover_delimiters:
            return super().__next__()
        # item() returns a delimiter sentinel only at the outer read
        # boundary. A nested malformed datum still raises normally.
        while True:
            datum = self._reader.item()
            if datum is EOF:
                raise StopIteration
            if datum is _CLOSE or datum is _DOT:
                self.read_errors.append(self._reader.error(
                    "unexpected )" if datum is _CLOSE else "unexpected ."
                ))
                # Bound error recovery even for a long run of bad tokens.
                if len(self.read_errors) >= 64:
                    raise self.read_errors[-1]
                continue
            return datum

    @property
    def recovered_lists(self):
        return self._reader.recovered_lists

    @property
    def ranges(self):
        return self._reader.ranges


class LocatedSourceReader(SourceReader):
    """Yield written occurrences instead of bare datums, for source tools.

    On IncompleteInput, partial is the unfinished written form, if any, containing
    the complete occurrences already read. The error still propagates.
    """

    _reader_type = _LocatedReader

    @property
    def partial(self):
        return next((node for node in self._reader.occurrences if not node.complete), None)

    def __next__(self):
        self._reader.occurrences.clear()
        super().__next__()
        return self._reader.occurrences[-1]


def read_source(text, filename=None, *, fold_case=False, keep_case=None):
    """Every datum of a source text.

    Where case is folded, `keep_case` tells the tokens that keep theirs.
    """
    return list(SourceReader(text, filename, fold_case=fold_case, keep_case=keep_case))
