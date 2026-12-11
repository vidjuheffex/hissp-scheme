"""Default Unicode word boundaries and title casing (UAX #29, Unicode §3.13).

Python supplies Unicode case mappings, but str.title() uses different word
boundaries (for example, it capitalizes after an apostrophe). Use the pinned
UCD word-break properties and the default word-boundary rules instead.
"""

from bisect import bisect_right
from unicodedata import category, unidata_version

from ocotillo.runtime._word_break_data import PROPERTIES, TABLES

(
    OTHER, CR, LF, NEWLINE, EXTEND, FORMAT, ZWJ, SPACE, ALETTER,
    HEBREW, NUMERIC, KATAKANA, EXTENDNUMLET, MIDLETTER, MIDNUM,
    MIDNUMLET, SINGLE_QUOTE, DOUBLE_QUOTE, RI,
) = range(len(PROPERTIES))

_NEWLINES = frozenset((CR, LF, NEWLINE))
_IGNORE = frozenset((EXTEND, FORMAT, ZWJ))
_LETTERS = frozenset((ALETTER, HEBREW))
_LETTER_MIDDLE = frozenset((MIDLETTER, MIDNUMLET, SINGLE_QUOTE))
_NUMBER_MIDDLE = frozenset((MIDNUM, MIDNUMLET, SINGLE_QUOTE))
_WORD = _LETTERS | {NUMERIC, KATAKANA}

# CPython 3.12, 3.13 and 3.14 have exact matching tables. On an
# unsupported Unicode database version, select the nearest older table.
def _version_key(version):
    return tuple(map(int, version.split(".")))


_version = max((v for v in TABLES if _version_key(v) <= _version_key(unidata_version)),
               key=_version_key, default=min(TABLES, key=_version_key))
_RANGES, _PICTOGRAPHIC = TABLES[_version]
_STARTS = tuple(lo for lo, _, _ in _RANGES)


def _property(char):
    code = ord(char)
    i = bisect_right(_STARTS, code) - 1
    if i >= 0:
        _, end, prop = _RANGES[i]
        if code < end:
            return prop
    return OTHER


def _pictographic(char):
    return bool(bisect_right(_PICTOGRAPHIC, ord(char)) % 2)


def _neighbors(properties):
    """Find adjacent non-ignored characters and RI runs in linear time."""
    n = len(properties)
    before, after, runs = [-1] * n, [n] * n, [0] * n
    last = -1
    count = 0
    for i, prop in enumerate(properties):
        before[i] = last
        if prop not in _IGNORE:
            count = count + 1 if prop == RI else 0
            last = i
        runs[i] = count
    next_ = n
    for i in range(n - 1, -1, -1):
        after[i] = next_
        if properties[i] not in _IGNORE:
            next_ = i
    return before, after, runs


def word_boundaries(text):
    """Yield the positions of default Unicode word breaks, including both ends."""
    yield 0
    if not text:
        return
    p = [_property(c) for c in text]
    before, after, runs = _neighbors(p)
    n = len(p)
    for i in range(1, n):
        raw_left, right = p[i - 1], p[i]
        # WB3, WB3a, WB3b, WB3c and WB3d use immediate neighbors.
        if raw_left == CR and right == LF:
            continue
        if raw_left in _NEWLINES or right in _NEWLINES:
            yield i
            continue
        if raw_left == ZWJ and _pictographic(text[i]):
            continue
        if raw_left == SPACE and right == SPACE:
            continue
        # WB4: ignore combining marks and format characters except at the
        # start of a region or immediately following a newline.
        if right in _IGNORE:
            continue
        left_i = before[i]
        if left_i < 0 or p[left_i] in _NEWLINES:
            yield i
            continue
        left = p[left_i]
        prev_i, next_i = before[left_i], after[i]
        prev = p[prev_i] if prev_i >= 0 else OTHER
        next_ = p[next_i] if next_i < n else OTHER
        # WB5--WB7c: letters and in-word punctuation.
        if left in _LETTERS and right in _LETTERS:
            continue
        if left in _LETTERS and right in _LETTER_MIDDLE and next_ in _LETTERS:
            continue
        if prev in _LETTERS and left in _LETTER_MIDDLE and right in _LETTERS:
            continue
        if left == HEBREW and right == SINGLE_QUOTE:
            continue
        if left == HEBREW and right == DOUBLE_QUOTE and next_ == HEBREW:
            continue
        if prev == HEBREW and left == DOUBLE_QUOTE and right == HEBREW:
            continue
        # WB8--WB12: digits, letters, and internal numeric punctuation.
        if ((left == NUMERIC and right in _LETTERS | {NUMERIC})
                or (left in _LETTERS and right == NUMERIC)):
            continue
        if prev == NUMERIC and left in _NUMBER_MIDDLE and right == NUMERIC:
            continue
        if left == NUMERIC and right in _NUMBER_MIDDLE and next_ == NUMERIC:
            continue
        # WB13--WB13b: Katakana and connector characters.
        if left == KATAKANA and right == KATAKANA:
            continue
        if left in _WORD | {EXTENDNUMLET} and right == EXTENDNUMLET:
            continue
        if left == EXTENDNUMLET and right in _WORD:
            continue
        # WB15/WB16: pair regional indicators.
        if left == RI and right == RI and runs[left_i] % 2:
            continue
        yield i
    yield n


def _cased(char):
    return char.islower() or char.isupper() or category(char) == "Lt"


def titlecase(text):
    """Apply the locale-independent full Unicode default titlecase mapping."""
    # Use full-string lowercase to retain context-sensitive mappings, notably
    # Greek final sigma. Context-neutral per-character mappings have the same
    # length as their context-sensitive counterparts (Final_Sigma).
    lower = text.lower()
    boundaries = iter(word_boundaries(text))
    start = next(boundaries)
    offset = 0
    result = []
    for end in boundaries:
        seen_cased = False
        for char in text[start:end]:
            length = len(char.lower())
            if seen_cased:
                result.append(lower[offset:offset + length])
            elif _cased(char):
                result.append(char.title())
                seen_cased = True
            else:
                result.append(char)
            offset += length
        start = end
    return "".join(result)
