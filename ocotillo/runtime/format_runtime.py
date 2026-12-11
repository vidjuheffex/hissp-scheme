"""Shared SRFI 28 and SRFI 48 format-string interpreter."""

from __future__ import annotations

import math
import re
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
from fractions import Fraction

from ocotillo.runtime.base_runtime import number_q, number_to_string
from ocotillo.runtime.exact_complex import ExactComplex
from ocotillo.runtime.pairs import Pair, list_to_py
from ocotillo.runtime.ports import current_output_port, output_port_q, textual_port_q
from ocotillo.runtime.ports import write_string as port_write
from ocotillo.runtime.printer import (
    _datum_labels,
    display_string,
    write_shared_string,
    write_string,
)
from ocotillo.runtime.text import MutableString, char_text, string_q, string_text

_FIXED = re.compile(r"([0-9]+)(?:,([0-9]+))?[fF]")
_RADIX = {"d": 10, "x": 16, "o": 8, "b": 2}
_LITERAL = {"~": "~", "%": "\n", "t": "\t", "_": " "}
_MISSING = object()

_HELP = """(format [port] format-string [obj ...])
-- Unicode text; port is #t, #f or a textual output port.
~a  Display an object.
~s  Write an object.
~w  Write with shared structure.
~d  Decimal number.
~x  Hexadecimal number.
~o  Octal number.
~b  Binary number.
~c  Write a character.
~y  Pretty-print a list.
~?  Recursively format a template and a list of arguments.
~k  Alias for ~?.
~f  Format a number or string without a minimum width.
~wF  Left-pad a number or string to width w.
~w,dF  Left-pad and use d fractional digits for numbers.
~~  Literal tilde.
~t  Tab.
~%  Newline.
~&  Freshline.
~_  Space.
~h  This help.
"""


def _number(value, radix=10):
    return str(number_to_string(value, radix))


def _fixed_real(value, digits):
    if digits is None and isinstance(value, (int, Fraction)):
        return _number(value)
    value = float(value)
    if not math.isfinite(value):
        return _number(value)

    # Round the shortest decimal spelling of the inexact value, rather
    # than exposing binary floating-point representation artifacts.
    decimal = Decimal(str(value))
    magnitude = abs(value)
    scientific = magnitude >= 1e11 or 0 < magnitude < 1e-3
    with localcontext() as context:
        context.rounding = ROUND_HALF_EVEN
        if scientific:
            if digits is None:
                mantissa, exponent = format(decimal.normalize(), "e").split("e")
            else:
                mantissa, exponent = format(decimal, f".{digits}e").split("e")
                if digits == 0:
                    mantissa += "."
            return f"{mantissa}e{int(exponent)}"
        if digits is None:
            result = format(decimal, "f")
            return result if "." in result else result + ".0"
        result = format(decimal, f".{digits}f")
        return result if digits else result + "."


def _fixed(value, width, digits):
    if string_q(value):
        result = string_text(value, "format ~f")
    elif not number_q(value):
        raise TypeError("format ~f requires a number or string")
    elif isinstance(value, (complex, ExactComplex)):
        real = _fixed_real(value.real, digits)
        if value.imag == 0:
            result = real
        else:
            imag = _fixed_real(value.imag, digits)
            result = real + ("" if imag.startswith(("+", "-")) else "+") + imag + "i"
    else:
        result = _fixed_real(value, digits)
    return result.rjust(width)


def _pretty(value):
    """Wrap long ordinary lists at datum boundaries, preserving shared data."""
    if not isinstance(value, Pair) or _datum_labels(value, shared=True):
        return write_shared_string(value)
    flat = write_string(value)
    if len(flat) <= 80:
        return flat
    items, tail = list_to_py(value, require_proper=False)
    parts = [write_string(item) for item in items]
    if tail != ():
        parts.append(". " + write_string(tail))
    lines = ["(" + parts[0]]
    for part in parts[1:]:
        if len(lines[-1]) + len(part) + 2 > 80:
            lines.append("  " + part)
        else:
            lines[-1] += " " + part
    lines[-1] += ")"
    return "\n".join(lines)


def _render(template, args, *, extended):
    """Render with an explicit stack for nested indirection and linear output."""
    chunks = []
    last_newline = False

    def emit(text):
        nonlocal last_newline
        if text:
            chunks.append(text)
            last_newline = text.endswith("\n")

    def consume(arguments, directive):
        value = next(arguments, _MISSING)
        if value is _MISSING:
            raise ValueError(f"not enough arguments for format directive ~{directive}")
        return value

    def frame(template, args):
        return string_text(template, "format"), iter(args), 0

    stack = [frame(template, args)]
    while stack:
        text, arguments, i = stack.pop()
        if i >= len(text):
            if next(arguments, _MISSING) is not _MISSING:
                raise ValueError("too many arguments for format string")
            continue
        tilde = text.find("~", i)
        if tilde < 0:
            emit(text[i:])
            stack.append((text, arguments, len(text)))
            continue
        emit(text[i:tilde])
        i = tilde + 1
        if i == len(text):
            if not extended:
                raise ValueError("format string ends after ~")
            emit("~")
            stack.append((text, arguments, i))
            continue
        directive = text[i]
        i += 1
        if extended:
            directive = directive.lower()
        nested_frame = None

        if directive == "a":
            emit(display_string(consume(arguments, directive)))
        elif directive == "s":
            emit(write_string(consume(arguments, directive)))
        elif directive in ("~", "%"):
            emit(_LITERAL[directive])
        elif not extended:
            raise ValueError(f"unsupported SRFI-28 format directive: ~{directive}")
        elif directive == "w":
            emit(write_shared_string(consume(arguments, directive)))
        elif directive in _RADIX:
            emit(_number(consume(arguments, directive), _RADIX[directive]))
        elif directive == "c":
            emit(char_text(consume(arguments, directive), "format ~c"))
        elif directive == "y":
            emit(_pretty(consume(arguments, directive)))
        elif directive in ("?", "k"):
            nested = consume(arguments, directive)
            nested_args = consume(arguments, directive)
            nested_frame = frame(nested, list_to_py(nested_args)[0])
        elif directive == "f":
            emit(_fixed(consume(arguments, directive), 0, None))
        elif directive in "0123456789":
            match = _FIXED.match(text, i - 1)
            if match is None:
                raise ValueError("invalid fixed-point format directive")
            width, digits = match.groups()
            i = match.end()
            emit(_fixed(consume(arguments, match.group()), int(width),
                        None if digits is None else int(digits)))
        elif directive in _LITERAL:
            emit(_LITERAL[directive])
        elif directive == "&":
            if not last_newline:
                emit("\n")
        elif directive == "h":
            emit(_HELP)
        else:
            raise ValueError(f"unsupported SRFI-48 format directive: ~{directive}")

        stack.append((text, arguments, i))
        if nested_frame is not None:
            stack.append(nested_frame)

    return MutableString("".join(chunks))


def format_basic(template, *args):
    """SRFI 28: format a string with ~a, ~s, ~%, and ~~."""
    return _render(template, args, extended=False)


def format_intermediate(first, *args):
    """SRFI 48: format to a string, current output port, or explicit port."""
    if string_q(first):
        return _render(first, args, extended=True)
    if not args:
        raise TypeError("format requires a format string after the port")
    template, *objects = args
    if first is False:
        return _render(template, objects, extended=True)
    port = current_output_port() if first is True else first
    if not output_port_q(port) or not textual_port_q(port):
        raise TypeError("format requires a textual output port or boolean")
    return port_write(_render(template, objects, extended=True), port)
