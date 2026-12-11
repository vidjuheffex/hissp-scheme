"""R7RS external representations for `write`, `display`, and REPL output."""

from __future__ import annotations

import math
import re
from fractions import Fraction

from ocotillo.runtime.exact_complex import ExactComplex
from ocotillo.runtime.records import Record, field_slot
from ocotillo.runtime.symbols import Symbol
from ocotillo.runtime.text import CHARACTER_NAMES, Character, MutableString, Text, string_q

_CHARACTER_SPELLINGS = {char: name for name, char in CHARACTER_NAMES.items()}

_STRING_ESCAPES = {
    "\\": "\\\\",
    '"': '\\"',
    "\n": "\\n",
    "\t": "\\t",
    "\r": "\\r",
    "\a": "\\a",
    "\b": "\\b",
    "\0": "\\x0;",
}


def _write_string_literal(value):
    return '"' + "".join(_STRING_ESCAPES.get(char, char) for char in value) + '"'


# R7RS ordinary and peculiar identifiers. Use bars for other spellings,
# including prefixes reserved for signed infinities and NaNs.
_INITIAL = r"(?:[^\W\d_]|[!$%&*/:<=>?^_~])"
_SUBSEQUENT = rf"(?:{_INITIAL}|[0-9+.@-])"
_SIGN_SUBSEQUENT = rf"(?:{_INITIAL}|[+@-])"
_DOT_SUBSEQUENT = rf"(?:{_SIGN_SUBSEQUENT}|\.)"
_BARE_SYMBOL = re.compile(
    rf"(?:{_INITIAL}{_SUBSEQUENT}*|[+-]|[+-]?\.{_DOT_SUBSEQUENT}{_SUBSEQUENT}*"
    rf"|[+-]{_SIGN_SUBSEQUENT}{_SUBSEQUENT}*)"
)
_SIGNED_NUMBER = re.compile(r"^[+-](?:i$|(?:inf|nan)\.0)", re.IGNORECASE)


def _write_symbol(name):
    """Return an identifier spelling that reads back as the same symbol."""
    if _BARE_SYMBOL.fullmatch(name) and not _SIGNED_NUMBER.match(name):
        return name
    escaped = []
    for char in name:
        if char in ("|", "\\"):
            escaped.append("\\" + char)
        elif not char.isprintable():
            escaped.append(_STRING_ESCAPES.get(char, f"\\x{ord(char):x};"))
        else:
            escaped.append(char)
    return "|" + "".join(escaped) + "|"


def _number(value):
    if isinstance(value, (ExactComplex, complex)):
        imag = _number(value.imag)
        separator = "" if imag.startswith(("+", "-")) else "+"
        return _number(value.real) + separator + imag + "i"
    if isinstance(value, Fraction):
        return str(value)
    if isinstance(value, float):
        if math.isnan(value):
            return "+nan.0"
        if math.isinf(value):
            return "+inf.0" if value > 0 else "-inf.0"
        text = repr(value)
        mantissa, marker, exponent = text.partition("e")
        if marker and "." not in mantissa:
            return mantissa + ".0e" + exponent
        return text
    return repr(value)


def _is_pair(value):
    return type(value).__name__ == "Pair" and hasattr(value, "car")


def _parts(value):
    """The data that a pair, a vector or a record holds, or None for anything else."""
    if type(value) is list:
        return value
    if _is_pair(value):
        return (value.car, value.cdr)
    if isinstance(value, Record):
        return [getattr(value, field_slot(field), False) for field in value._scheme_fields]
    return None


def _datum_labels(root, *, shared=False):
    """Assign labels to repeated containers for shared output or cyclic data.

    A record has no external representation to read back, but one that
    holds itself has to be written in finite space like any other datum.
    """
    if _parts(root) is None:
        return {}
    seen = set()
    active = set()
    repeated = {}
    cyclic = False
    stack = [(root, False)]
    while stack:
        value, leaving = stack.pop()
        key = id(value)
        if leaving:
            active.remove(key)
            continue
        if shared and isinstance(value, MutableString):
            if key in seen:
                repeated.setdefault(key, len(repeated))
            seen.add(key)
            continue
        parts = _parts(value)
        if parts is None:
            continue
        if key in seen:
            repeated.setdefault(key, len(repeated))
            cyclic |= key in active
            continue
        seen.add(key)
        active.add(key)
        stack.append((value, True))
        stack.extend((child, False) for child in reversed(parts))
    return repeated if shared or cyclic else {}


def _render(value, display, labels, emitted):
    key = id(value)
    if key in labels:
        label = f"#{labels[key]}"
        if key in emitted:
            return label + "#"
        emitted.add(key)
        return label + "=" + _render_value(value, display, labels, emitted)
    return _render_value(value, display, labels, emitted)


def _render_value(value, display, labels, emitted):
    if value is True:
        return "#t"
    if value is False:
        return "#f"
    if isinstance(value, Symbol):
        return value.name if display else _write_symbol(value.name)
    if isinstance(value, Character):
        char = value.value
        if display:
            return char
        spelling = char if char.isprintable() else f"x{ord(char):x}"
        return "#\\" + _CHARACTER_SPELLINGS.get(char, spelling)
    if isinstance(value, Text):
        return value.value if display else '#<text ' + _write_string_literal(value.value) + '>'
    if string_q(value):
        return str(value) if display else _write_string_literal(str(value))
    if isinstance(value, (int, float, Fraction, complex, ExactComplex)):
        return _number(value)
    if value == ():
        return "()"
    if _is_pair(value):
        return _render_pair(value, display, labels, emitted)
    if type(value) is bytearray:
        return "#u8(" + " ".join(str(byte) for byte in value) + ")"
    if type(value) is list:
        return (
            "#("
            + " ".join(_render(item, display, labels, emitted) for item in value)
            + ")"
        )
    if isinstance(value, Record):
        return _render_record(value, display, labels, emitted)
    return repr(value)


def _render_record(value, display, labels, emitted):
    fields = " ".join(
        f"{field.name}: {_render(getattr(value, field_slot(field), False), display, labels, emitted)}"
        for field in value._scheme_fields
    )
    name = value._scheme_name.strip("<>")
    return f"#<{name} {fields}>" if fields else f"#<{name}>"


def _render_pair(value, display, labels, emitted):
    parts = []
    while _is_pair(value):
        parts.append(_render(value.car, display, labels, emitted))
        value = value.cdr
        if id(value) in labels:
            break
    if value != ():
        parts.extend((".", _render(value, display, labels, emitted)))
    return "(" + " ".join(parts) + ")"


def write_string(value):
    """Return the `write` representation of `value`."""

    return _render(value, False, _datum_labels(value), set())


def display_string(value):
    """Return the `display` representation of `value`."""

    return _render(value, True, _datum_labels(value), set())


def write_shared_string(value):
    return _render(value, False, _datum_labels(value, shared=True), set())


def write_simple_string(value):
    return _render(value, False, {}, set())
