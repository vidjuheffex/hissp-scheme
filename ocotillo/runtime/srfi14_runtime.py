"""SRFI 14 character sets over Ocotillo's Unicode scalar values.

Sorted half-open interval boundaries keep small, sparse sets and the full
Unicode universe compact. All sets are immutable: the linear-update (!)
procedures return their results without changing their arguments.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from heapq import merge
from itertools import groupby
from operator import itemgetter
from sys import hash_info
import unicodedata

from ocotillo.runtime._srfi14_unicode import OTHER_ALPHABETIC
from ocotillo.runtime.control_runtime import values
from ocotillo.runtime.pairs import list_to_py, py_to_list
from ocotillo.runtime.text import Character, MutableString, char_text, string_q, string_text


@dataclass(frozen=True, slots=True, eq=False)
class CharSet:
    """Alternating inclusive starts and exclusive ends of disjoint ranges."""

    boundaries: tuple[int, ...]


EMPTY = CharSet(())
FULL = CharSet((0, 0xD800, 0xE000, 0x110000))
ASCII = CharSet((0, 128))
ISO_CONTROL = CharSet((0, 32, 127, 160))
HEX_DIGIT = CharSet((48, 58, 65, 71, 97, 103))
WHITESPACE = CharSet((
    0x9, 0xE, 0x20, 0x21, 0x85, 0x86, 0xA0, 0xA1, 0x1680, 0x1681,
    0x2000, 0x200B, 0x2028, 0x202A, 0x202F, 0x2030, 0x205F, 0x2060,
    0x3000, 0x3001,
))
_END = -1


def char_set_q(obj):
    return isinstance(obj, CharSet)


def _bounds(cs):
    if not char_set_q(cs):
        raise TypeError("expected a character set")
    return cs.boundaries


def _code(char):
    return ord(char_text(char, "character set"))


def _append_code(bounds, code):
    if bounds and bounds[-1] == code:
        bounds[-1] = code + 1
    else:
        bounds.extend((code, code + 1))


def _from_sorted(codes):
    bounds = []
    for code in codes:
        _append_code(bounds, code)
    return CharSet(tuple(bounds))


def _from_codes(codes):
    return _from_sorted(sorted(set(codes)))


def _codes(cs):
    bounds = _bounds(cs)
    return (
        code
        for lo, hi in zip(bounds[::2], bounds[1::2])
        for code in range(lo, hi)
    )


def _chars(cs):
    return (Character(chr(code)) for code in _codes(cs))


def _combine(left, right, operation):
    """Sweep both boundary lists, emitting a boundary only on a state change."""
    a, b = _bounds(left), _bounds(right)
    events = merge(((n, 1) for n in a), ((n, 2) for n in b))
    state = 0
    selected = False
    result = []
    for point, group in groupby(events, key=itemgetter(0)):
        for _, flag in group:
            state ^= flag
        included = operation(bool(state & 1), bool(state & 2))
        if included != selected:
            result.append(point)
            selected = included
    return CharSet(tuple(result))


def char_set_copy(cs):
    return CharSet(_bounds(cs))


def char_set(*chars):
    return _from_codes(_code(char) for char in chars)


def char_set_eq(*sets):
    bounds = [_bounds(cs) for cs in sets]
    return all(a == b for a, b in zip(bounds, bounds[1:]))


def char_set_le(*sets):
    for cs in sets:
        _bounds(cs)
    return all(not char_set_difference(a, b).boundaries for a, b in zip(sets, sets[1:]))


def char_set_hash(cs, bound=0):
    if type(bound) is not int or bound < 0:
        raise ValueError("char-set-hash requires a nonnegative exact integer bound")
    return hash(_bounds(cs)) % (bound or hash_info.modulus)


def char_set_size(cs):
    bounds = _bounds(cs)
    return sum(hi - lo for lo, hi in zip(bounds[::2], bounds[1::2]))


def char_set_contains_q(cs, char):
    return bool(bisect_right(_bounds(cs), _code(char)) % 2)


def char_set_cursor(cs):
    bounds = _bounds(cs)
    return bounds[0] if bounds else _END


def end_of_char_set_q(cursor):
    return type(cursor) is int and cursor == _END


def _cursor_index(cs, cursor):
    bounds = _bounds(cs)
    if type(cursor) is not int or cursor < 0:
        raise ValueError("invalid character set cursor")
    index = bisect_right(bounds, cursor)
    if not index % 2:
        raise ValueError("cursor does not index a character in this set")
    return bounds, index


def char_set_ref(cs, cursor):
    _cursor_index(cs, cursor)
    return Character(chr(cursor))


def char_set_cursor_next(cs, cursor):
    bounds, index = _cursor_index(cs, cursor)
    if cursor + 1 < bounds[index]:
        return cursor + 1
    return bounds[index + 1] if index + 1 < len(bounds) else _END


def _require_procedures(*procedures):
    if not all(callable(proc) for proc in procedures):
        raise TypeError("expected a procedure")


def char_set_fold(kons, knil, cs):
    _require_procedures(kons)
    for char in _chars(cs):
        knil = kons(char, knil)
    return knil


def char_set_unfold(p, f, g, seed, base_cs=EMPTY):
    _require_procedures(p, f, g)
    _bounds(base_cs)
    result = set()
    while p(seed) is False:
        result.add(_code(f(seed)))
        seed = g(seed)
    return char_set_union(base_cs, _from_sorted(sorted(result)))


def char_set_unfold_bang(p, f, g, seed, base_cs):
    return char_set_unfold(p, f, g, seed, base_cs)


def char_set_for_each(proc, cs):
    _require_procedures(proc)
    for char in _chars(cs):
        proc(char)


def char_set_map(proc, cs):
    _require_procedures(proc)
    return _from_codes(_code(proc(char)) for char in _chars(cs))


def list_to_char_set(chars, base_cs=EMPTY):
    _bounds(base_cs)
    return char_set_union(base_cs, char_set(*list_to_py(chars)[0]))


def list_to_char_set_bang(chars, base_cs):
    return list_to_char_set(chars, base_cs)


def string_to_char_set(s, base_cs=EMPTY):
    _bounds(base_cs)
    # Python imports can supply strings containing surrogates; reject those
    # just as integer->char rejects them.
    chars = string_text(s, "string->char-set")
    return char_set_union(base_cs, _from_codes(_code(Character(c)) for c in chars))


def string_to_char_set_bang(s, base_cs):
    return string_to_char_set(s, base_cs)


def char_set_filter(pred, cs, base_cs=EMPTY):
    _require_procedures(pred)
    _bounds(base_cs)
    result = _from_sorted(
        code for code in _codes(cs) if pred(Character(chr(code))) is not False
    )
    return char_set_union(base_cs, result)


def char_set_filter_bang(pred, cs, base_cs):
    return char_set_filter(pred, cs, base_cs)


def ucs_range_to_char_set(lower, upper, error=False, base_cs=EMPTY):
    """Use the same scalar-value universe as integer->char and char-set:full."""
    _bounds(base_cs)
    if type(lower) is not int or type(upper) is not int or not 0 <= lower <= upper:
        raise ValueError("expected exact nonnegative ordered UCS range endpoints")
    if lower == upper:
        return char_set_copy(base_cs)
    # Treat representable but presently unassigned scalars as characters,
    # as Guile does. Surrogates and values above the Unicode range are not
    # characters in Ocotillo.
    invalid = upper > 0x110000 or (lower < 0xE000 and upper > 0xD800)
    if error is not False and invalid:
        raise ValueError("UCS range contains values outside the Unicode scalar universe")
    bounded = char_set_intersection(CharSet((lower, upper)), FULL)
    return char_set_union(base_cs, bounded)


def ucs_range_to_char_set_bang(lower, upper, error, base_cs):
    return ucs_range_to_char_set(lower, upper, error, base_cs)


def to_char_set(obj):
    if char_set_q(obj):
        return obj
    if string_q(obj):
        return string_to_char_set(obj)
    return char_set(obj)


def char_set_to_list(cs):
    return py_to_list(_chars(cs))


def char_set_to_string(cs):
    return MutableString("".join(chr(code) for code in _codes(cs)))


def char_set_count(pred, cs):
    _require_procedures(pred)
    return sum(pred(char) is not False for char in _chars(cs))


def char_set_every(pred, cs):
    _require_procedures(pred)
    return all(pred(char) is not False for char in _chars(cs))


def char_set_any(pred, cs):
    _require_procedures(pred)
    for char in _chars(cs):
        result = pred(char)
        if result is not False:
            return result
    return False


def char_set_adjoin(cs, *chars):
    return char_set_union(cs, char_set(*chars))


def char_set_delete(cs, *chars):
    return char_set_difference(cs, char_set(*chars))


def char_set_union(*sets):
    result = EMPTY
    for cs in sets:
        result = _combine(result, cs, lambda a, b: a or b)
    return char_set_copy(result)


def char_set_intersection(*sets):
    result = FULL
    for cs in sets:
        result = _combine(result, cs, lambda a, b: a and b)
    return char_set_copy(result)


def char_set_difference(first, *rest):
    result = char_set_copy(first)
    for cs in rest:
        result = _combine(result, cs, lambda a, b: a and not b)
    return result


def char_set_xor(*sets):
    result = EMPTY
    for cs in sets:
        result = _combine(result, cs, lambda a, b: a != b)
    return char_set_copy(result)


def char_set_complement(cs):
    return char_set_difference(FULL, cs)


def char_set_diff_intersection(first, *rest):
    other = char_set_union(*rest)
    return values(char_set_difference(first, other), char_set_intersection(first, other))


def char_set_union_bang(first, *rest):
    return char_set_union(first, *rest)


def char_set_intersection_bang(first, *rest):
    return char_set_intersection(first, *rest)


def char_set_xor_bang(first, *rest):
    return char_set_xor(first, *rest)


def char_set_diff_intersection_bang(first, second, *rest):
    return char_set_diff_intersection(first, second, *rest)


def _unicode_sets():
    """Use the modern Unicode definitions in SRFI 14's 2019 addendum."""
    names = ("lower_case", "upper_case", "title_case", "letter", "digit",
             "graphic", "punctuation", "symbol", "blank")
    bounds = {name: [] for name in names}
    version = unicodedata.unidata_version
    # All supported CPython releases have an exact matching table. For a
    # different host Unicode version use the closest available earlier table
    # (or the oldest table), excluding currently unassigned code points.
    versions = sorted(OTHER_ALPHABETIC, key=lambda v: tuple(map(int, v.split("."))))
    numeric = tuple(map(int, version.split(".")))
    table = next(
        (v for v in reversed(versions) if tuple(map(int, v.split("."))) <= numeric),
        versions[0],
    )
    other = OTHER_ALPHABETIC[table]
    category = unicodedata.category
    for code in range(0x110000):
        char = chr(code)
        cat = category(char)
        if cat in ("Cn", "Cs", "Co"):
            continue
        lower, upper = char.islower(), char.isupper()
        if lower:
            _append_code(bounds["lower_case"], code)
        if upper:
            _append_code(bounds["upper_case"], code)
        if cat == "Lt":
            _append_code(bounds["title_case"], code)
        if (lower or upper or cat.startswith("L") or cat == "Nl"
                or bisect_right(other, code) % 2):
            _append_code(bounds["letter"], code)
        if cat == "Nd":
            _append_code(bounds["digit"], code)
        if cat[0] in "LMNPS":
            _append_code(bounds["graphic"], code)
        if cat.startswith("P"):
            _append_code(bounds["punctuation"], code)
        if cat.startswith("S"):
            _append_code(bounds["symbol"], code)
        if cat == "Zs" or code == 9:
            _append_code(bounds["blank"], code)
    return {name: CharSet(tuple(ranges)) for name, ranges in bounds.items()}


_categories = _unicode_sets()
LOWER_CASE = _categories["lower_case"]
UPPER_CASE = _categories["upper_case"]
TITLE_CASE = _categories["title_case"]
LETTER = _categories["letter"]
DIGIT = _categories["digit"]
GRAPHIC = _categories["graphic"]
PUNCTUATION = _categories["punctuation"]
SYMBOL = _categories["symbol"]
BLANK = _categories["blank"]
LETTER_DIGIT = char_set_union(LETTER, DIGIT)
PRINTING = char_set_union(GRAPHIC, WHITESPACE)
