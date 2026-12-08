"""Scheme symbols.

A `Symbol` is an interned `str` subclass whose value is the name as Python
spells it (`'list->vector` is `Symbol("list_Zto_vector")`, see
`ocotillo.names`), with its dots kept and without the prefix that a
variable named like a Python keyword gets. Scheme-level predicates and
equivalence (`symbol?`, `string?`, `eqv?`, `equal?`) and the printer treat
symbols and strings as distinct types.
"""

from __future__ import annotations

import threading

from ocotillo import names
from ocotillo.runtime.text import string_text

_table: dict[str, "Symbol"] = {}
_lock = threading.Lock()


class Symbol(str):
    __slots__ = ()

    @property
    def name(self):
        """Scheme source spelling of this symbol."""

        return names.demunge_symbol(str(self))

    def __repr__(self):
        return self.name

    def __reduce__(self):
        return (intern, (str(self),))


def intern(munged_name):
    """Return the unique symbol for a munged spelling."""

    symbol = _table.get(munged_name)
    if symbol is None:
        with _lock:
            symbol = _table.setdefault(munged_name, Symbol(munged_name))
    return symbol


def symbol_q(obj):
    return isinstance(obj, Symbol)


def symbol_to_string(symbol):
    if not isinstance(symbol, Symbol):
        raise TypeError(f"symbol->string expected a symbol, got {symbol!r}")
    return symbol.name


def string_to_symbol(string):
    return intern(names.munge_symbol(string_text(string, "string->symbol")))


def symbol_eq_q(first, *rest):
    for symbol in (first, *rest):
        if not isinstance(symbol, Symbol):
            raise TypeError(f"symbol=? expected symbols, got {symbol!r}")
    return all(symbol is first for symbol in rest)
