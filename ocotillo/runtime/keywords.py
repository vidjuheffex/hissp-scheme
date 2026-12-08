"""Keyword arguments between Scheme and Python (`(srfi 177)`).

A `call/kw` form passes each keyword under the name the source wrote, munged
into a Python identifier (`sort-keys` is `sort__keys`). A procedure made by
`lambda/kw` takes its keywords under those names. A Python procedure takes
them under Python spellings (`sort_keys`), so a call that isn't to a Scheme
keyword procedure translates them.
"""

from __future__ import annotations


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
