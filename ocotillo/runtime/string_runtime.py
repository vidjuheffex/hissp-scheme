"""String and character procedures for `(scheme base)` and `(scheme char)`."""

from __future__ import annotations

from ocotillo.runtime.pairs import list_to_py, py_to_list
from ocotillo.runtime.text import (
    Character,
    MutableString,
    char_q as char_q,
    char_text,
    string_q,
    string_text,
)


def _mutable(value, who):
    if not isinstance(value, MutableString):
        raise TypeError(f"{who} expected a mutable string, got {value!r}")
    return value


def _range(value, start, end, who):
    stop = len(value) if end is None else end
    if (
        type(start) is not int
        or type(stop) is not int
        or not 0 <= start <= stop <= len(value)
    ):
        raise IndexError(
            f"{who}: invalid range [{start}, {stop}) for length {len(value)}"
        )
    return start, stop


# Strings


def make_string(count, char=Character("\0")):
    if type(count) is not int or count < 0:
        raise ValueError("make-string expected a non-negative integer length")
    return MutableString(char_text(char, "make-string") * count)


def string(*chars):
    return MutableString("".join(char_text(char, "string") for char in chars))


def string_length(value):
    if not string_q(value):
        raise TypeError(f"string-length expected a string, got {value!r}")
    return len(value)


def string_ref(value, index):
    if type(index) is not int or not 0 <= index < string_length(value):
        raise IndexError(f"string-ref: index {index!r} out of range")
    if isinstance(value, MutableString):
        return value.character_at(index)
    return Character(value[index])


def string_set_bang(value, index, char):
    target = _mutable(value, "string-set!")
    if type(index) is not int or not 0 <= index < len(target):
        raise IndexError(f"string-set!: index {index!r} out of range")
    target.replace_range(index, index + 1, char_text(char, "string-set!"))
    return False


def string_copy_bang(to, at, source, start=0, end=None):
    target = _mutable(to, "string-copy!")
    # Snapshot the source before writing so overlapping ranges copy correctly.
    text = string_text(source, "string-copy!")
    start, end = _range(text, start, end, "string-copy!")
    if type(at) is not int or not 0 <= at <= len(target) - (end - start):
        raise IndexError("string-copy!: source range does not fit in destination")
    target.replace_range(at, at + end - start, text[start:end])
    return False


def string_fill_bang(value, fill, start=0, end=None):
    target = _mutable(value, "string-fill!")
    start, end = _range(target, start, end, "string-fill!")
    target.replace_range(start, end, char_text(fill, "string-fill!") * (end - start))
    return False


def _slice(value, start, end, who):
    text = string_text(value, who)
    start, end = _range(text, start, end, who)
    return text[start:end]


def substring(value, start, end):
    return MutableString(_slice(value, start, end, "substring"))


def string_copy(value, start=0, end=None):
    return MutableString(_slice(value, start, end, "string-copy"))


def string_append(*strings):
    return MutableString(
        "".join(string_text(value, "string-append") for value in strings)
    )


def string_to_list(value, start=0, end=None):
    return py_to_list(map(Character, _slice(value, start, end, "string->list")))


def list_to_string(chars):
    return MutableString(
        "".join(char_text(char, "list->string") for char in list_to_py(chars)[0])
    )


def string_to_vector(value, start=0, end=None):
    return list(map(Character, _slice(value, start, end, "string->vector")))


def vector_to_string(vector, start=0, end=None):
    start, end = _range(vector, start, end, "vector->string")
    return MutableString(
        "".join(char_text(char, "vector->string") for char in vector[start:end])
    )


def _character_rows(values, who):
    return zip(*(map(Character, string_text(value, who)) for value in values))


def string_map(procedure, value, *more):
    rows = _character_rows((value, *more), "string-map")
    return MutableString(
        "".join(char_text(procedure(*chars), "string-map") for chars in rows)
    )


def string_for_each(procedure, value, *more):
    for chars in _character_rows((value, *more), "string-for-each"):
        procedure(*chars)


def _comparison(name, compare, key=None):
    def compare_strings(first, second, *rest):
        values = [string_text(item, name) for item in (first, second, *rest)]
        if key is not None:
            values = [key(item) for item in values]
        return all(compare(a, b) for a, b in zip(values, values[1:]))

    compare_strings.__name__ = name
    return compare_strings


def _char_comparison(name, compare, key=None):
    def compare_chars(first, second, *rest):
        values = [char_text(item, name) for item in (first, second, *rest)]
        if key is not None:
            values = [key(item) for item in values]
        return all(compare(a, b) for a, b in zip(values, values[1:]))

    compare_chars.__name__ = name
    return compare_chars


def _eq(a, b):
    return a == b


def _lt(a, b):
    return a < b


def _gt(a, b):
    return a > b


def _le(a, b):
    return a <= b


def _ge(a, b):
    return a >= b


string_eq_q = _comparison("string=?", _eq)
string_lt_q = _comparison("string<?", _lt)
string_gt_q = _comparison("string>?", _gt)
string_le_q = _comparison("string<=?", _le)
string_ge_q = _comparison("string>=?", _ge)

# Characters


def char_to_integer(char):
    return ord(char_text(char, "char->integer"))


def integer_to_char(code):
    return Character(chr(code))


char_eq_q = _char_comparison("char=?", _eq)
char_lt_q = _char_comparison("char<?", _lt)
char_gt_q = _char_comparison("char>?", _gt)
char_le_q = _char_comparison("char<=?", _le)
char_ge_q = _char_comparison("char>=?", _ge)

# `(scheme char)`


def char_alphabetic_q(char):
    return char_text(char, "char-alphabetic?").isalpha()


def char_numeric_q(char):
    return char_text(char, "char-numeric?").isdecimal()


def char_whitespace_q(char):
    return char_text(char, "char-whitespace?").isspace()


def char_upper_case_q(char):
    return char_text(char, "char-upper-case?").isupper()


def char_lower_case_q(char):
    return char_text(char, "char-lower-case?").islower()


def digit_value(char):
    char = char_text(char, "digit-value")
    return int(char) if char.isdecimal() else False


def _single_char(result, original):
    # Case mappings like "ß" -> "SS" aren't single characters; R7RS char
    # procedures return the character unchanged then.
    return Character(result) if len(result) == 1 else original


def char_upcase(char):
    return _single_char(char_text(char, "char-upcase").upper(), char)


def char_downcase(char):
    return _single_char(char_text(char, "char-downcase").lower(), char)


def char_foldcase(char):
    return _single_char(char_text(char, "char-foldcase").casefold(), char)


def string_upcase(value):
    return MutableString(string_text(value, "string-upcase").upper())


def string_downcase(value):
    return MutableString(string_text(value, "string-downcase").lower())


def string_foldcase(value):
    return MutableString(string_text(value, "string-foldcase").casefold())


char_ci_eq_q = _char_comparison("char-ci=?", _eq, str.casefold)
char_ci_lt_q = _char_comparison("char-ci<?", _lt, str.casefold)
char_ci_gt_q = _char_comparison("char-ci>?", _gt, str.casefold)
char_ci_le_q = _char_comparison("char-ci<=?", _le, str.casefold)
char_ci_ge_q = _char_comparison("char-ci>=?", _ge, str.casefold)

string_ci_eq_q = _comparison("string-ci=?", _eq, str.casefold)
string_ci_lt_q = _comparison("string-ci<?", _lt, str.casefold)
string_ci_gt_q = _comparison("string-ci>?", _gt, str.casefold)
string_ci_le_q = _comparison("string-ci<=?", _le, str.casefold)
string_ci_ge_q = _comparison("string-ci>=?", _ge, str.casefold)
