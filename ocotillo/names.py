"""Scheme identifier spelling.

A Scheme variable is a Python variable, and Python's names are letters,
digits and underscores. So a name is spelled this way in Python:

- A name that's already a Python name is that name: `x`, `double_sided`,
  `__file__`, `Entity`.
- A hyphen between two letters or digits is two underscores: `count-down` is
  `count__down`.
- Any other character is a word for it between `_Z` and `_`: `null?` is
  `null_Zq_`, `set-car!` is `set__car_Zbang_`, `list->vector` is
  `list_Zto_vector`, and `*` is `_Zstar_`. A character that has no word is
  its code point in hexadecimal: `a,b` is `a_Zx2c_b`.
- A dot stays a dot in a symbol, which is how the parts of `object.attribute`
  are told apart. In the name of a variable it's `_Zdot_`.
- A Python keyword gets a prefix as a variable: `if` is `_Z_kw_if`.

No two names are spelled the same, so a spelling always reads back as the name
it came from. A name that would read back as another, such as `count__down`
or `null_Zq_` written out in Scheme source, has every underscore in it spelled
`_Zu_`: `count_Zu__Zu_down`.

The names this compiler makes for itself start with `_Z_`, which no Scheme
name is spelled with.
"""

from __future__ import annotations

import keyword
import re
import unicodedata
from functools import lru_cache

# What the compiler's own names start with.
PRIVATE = "_Z_"
KEYWORD_PREFIX = PRIVATE + "kw_"
# The variable of a top-level definition that a macro template introduced.
INTRODUCED_PREFIX = PRIVATE + "syntax_rules_"
# The name the compiler gives a local variable whose own name is taken.
LET_PREFIX = PRIVATE + "let_"

# The words for characters, and for the pairs of them that names are full of.
_WORDS = {
    "->": "to",
    "<=": "le",
    ">=": "ge",
    "-": "minus",
    "?": "q",
    "!": "bang",
    "*": "star",
    "+": "plus",
    "/": "slash",
    "<": "lt",
    ">": "gt",
    "=": "eq",
    "%": "percent",
    "&": "and",
    "$": "dollar",
    "@": "at",
    "^": "caret",
    "~": "tilde",
    ":": "colon",
    "#": "hash",
    " ": "space",
    "'": "quote",
    '"': "dquote",
    "|": "bar",
    "\\": "backslash",
    "_": "u",
    ".": "dot",
}
_PAIRS = frozenset(text for text in _WORDS if len(text) == 2)
# The name with no characters, which is no Python name.
_EMPTY = "empty"
_TEXTS = {word: text for text, word in _WORDS.items()} | {_EMPTY: ""}

# A dot in the name of a variable.
DOT = f"_Z{_WORDS['.']}_"

# What a spelling is read back by: a word, or the two underscores of a hyphen.
_SPELLED = re.compile(r"_Z([a-z0-9]+)_|(?<=[^\W_])__(?=[^\W_])")


def _word(text):
    word = _WORDS.get(text)
    if word is None:
        word = f"x{ord(text):x}"
    return f"_Z{word}_"


def _read(match):
    word = match.group(1)
    if word is None:
        return "-"
    text = _TEXTS.get(word)
    if text is not None:
        return text
    if word[0] == "x":
        try:
            return chr(int(word[1:], 16))
        except (ValueError, OverflowError):
            pass
    # Not a word: the name has this text in it.
    return match.group()


def _part(part, strict):
    """One dot-separated part of a name, spelled as a Python name.

    `strict` spells out every hyphen and underscore, so that what's left of
    the name can't be read as a spelling.
    """
    # Python reads the names in its source normalized. A name that isn't has
    # its characters spelled out, and stays the name it is.
    letters = part.isascii() or unicodedata.is_normalized("NFKC", part)

    def kept(char):
        if char == "_":
            return not strict
        if char.isascii():
            return char.isalnum()
        return letters and ("a" + char).isidentifier()

    spelled = []
    count = len(part)
    index = 0
    # Whether the character before this one is a letter or digit, kept as it is.
    after_letter = False
    while index < count:
        char = part[index]
        letter = False
        if kept(char):
            # A name can't start with a digit.
            letter = char.isalnum() and (index > 0 or char.isidentifier())
            spelled.append(char if index or char.isidentifier() else _word(char))
        elif (
            char == "-"
            and not strict
            and after_letter
            and index + 1 < count
            and part[index + 1].isalnum()
            and kept(part[index + 1])
        ):
            spelled.append("__")
        elif part[index : index + 2] in _PAIRS:
            spelled.append(_word(part[index : index + 2]))
            index += 1
        else:
            spelled.append(_word(char))
        after_letter = letter
        index += 1
    return "".join(spelled)


@lru_cache(maxsize=1 << 16)
def munge_symbol(source: str) -> str:
    """A name as a symbol's text: spelled as Python names, with its dots kept."""
    if not source:
        return f"_Z{_EMPTY}_"
    text = ".".join(_part(part, False) for part in source.split("."))
    if _faithful(text, source):
        return text
    return ".".join(_part(part, True) for part in source.split("."))


def _faithful(text, source):
    """Whether `text` reads back as `source`, as a symbol and as a variable."""
    name = rename_keyword(text)
    return (
        # Only a keyword's variable starts like one of the compiler's names.
        (keyword.iskeyword(text) or not name.startswith(PRIVATE))
        and demunge_symbol(text) == source
        and restore_keyword(name) == text
    )


@lru_cache(maxsize=1 << 16)
def demunge_symbol(text: str) -> str:
    """The name that a symbol's text spells."""
    return _SPELLED.sub(_read, text)


# ---------------------------------------------------------------------------
# Variable names
# ---------------------------------------------------------------------------


def rename_keyword(symbol: str) -> str:
    """The Python name of the variable that a symbol's text names.

    That's the text, unless Python can't have a variable of that name: a
    keyword gets a prefix, and a dot is spelled out.
    """

    if keyword.iskeyword(symbol):
        return KEYWORD_PREFIX + symbol
    if "." in symbol:
        return symbol.replace(".", DOT)
    return symbol


def _dotted(match):
    return "." if match.group(1) == _WORDS["."] else match.group()


def restore_keyword(name: str) -> str:
    """The symbol's text that names the Python variable `name`."""
    if name.startswith(KEYWORD_PREFIX):
        return name[len(KEYWORD_PREFIX) :]
    if DOT in name:
        return _SPELLED.sub(_dotted, name)
    return name


def munge(name: str) -> str:
    """Scheme source spelling to the Python identifier used for the binding."""

    return rename_keyword(munge_symbol(name))


def demunge(symbol: str) -> str:
    """Python identifier for a Scheme binding back to its source spelling."""

    return demunge_symbol(restore_keyword(symbol))
