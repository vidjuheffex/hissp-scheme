"""SRFI 177 keyword arguments and Ocotillo dynamic keyword application.

A `call/kw` form passes each keyword under the name the source wrote, munged
into a Python identifier (`sort-keys` is `sort__keys`). A procedure made by
`lambda/kw` takes its keywords under those names. A Python procedure takes
them under Python spellings (`sort_keys`), so a call that isn't to a Scheme
keyword procedure translates them.
"""

from __future__ import annotations

from ocotillo import names
from ocotillo.runtime.pairs import Pair, list_to_py
from ocotillo.runtime.symbols import Symbol


def scheme_keyword_procedure(function):
    """Mark a procedure whose keyword parameters use Scheme binding names."""
    function.__scheme_keyword_procedure__ = True
    return function


def keyword_target(function, spellings):
    """Adapt explicit Scheme keywords when calling a Python procedure."""
    if getattr(function, "__scheme_keyword_procedure__", False) is True:
        return function
    aliases = dict(spellings)

    def call(*args, **keywords):
        translated = {}
        for name, value in keywords.items():
            key = aliases.get(name, name)
            if key in translated:
                raise TypeError(f"duplicate Python keyword: {key}")
            translated[key] = value
        return function(*args, **translated)

    return call


def apply_kw(function, *arguments):
    """Call with positional arguments and a final alist or Python mapping.

    Alist keys are Scheme symbols. Mapping keys are native Python strings:
    they pass unchanged to Python functions, or name Scheme keywords by their
    source spelling when calling a Scheme keyword procedure.
    """
    if not arguments:
        raise TypeError("apply/kw requires a final keyword association list or mapping")
    *positional, options = arguments
    scheme = getattr(function, "__scheme_keyword_procedure__", False) is True
    if isinstance(options, Pair) or (type(options) is tuple and not options):
        keywords = {}
        for entry in list_to_py(options)[0]:
            if not isinstance(entry, Pair) or not isinstance(entry.car, Symbol):
                raise TypeError("apply/kw expects (symbol . value) keyword entries")
            name = entry.car.name
            key = names.munge(name) if scheme else name.replace("-", "_")
            if key in keywords:
                raise TypeError(f"duplicate apply/kw keyword: {name}")
            keywords[key] = entry.cdr
    elif scheme:
        # Python validates the mapping protocol and string keys just as it
        # does for ** at a native call. Scheme's spelling is reversible.
        keywords = {
            names.munge(str(key)): value for key, value in dict(**options).items()
        }
    else:
        return function(*positional, **options)
    return function(*positional, **keywords)
