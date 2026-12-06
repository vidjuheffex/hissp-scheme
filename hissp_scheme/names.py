"""Scheme identifier spelling.

Hissp munges Scheme names like `list->vector` into Python identifiers, but it
leaves Python keywords alone, and `return(x)` isn't valid Python. Scheme source
renames keyword identifiers with a prefix instead. A few keywords stay as they
are because they name Scheme syntax (`if`, `lambda`, ...) or Python constants.
"""

from __future__ import annotations

import keyword

import hissp

KEYWORD_PREFIX = "_Qzkw_"
TEMPLATE_PREFIX = "_Qzsyntax_ref_"


def template_identifier(serial: int, module: str, name: str) -> str:
    """Make a fresh Python identifier that retains a template's module location."""
    # Modules can have dotted names. Keep the origin in the identifier itself
    # so a transpiled macro can generate another macro in a later process.
    return f"{TEMPLATE_PREFIX}{serial}_{module.encode().hex()}_{name}"


def template_origin(symbol: str) -> tuple[str, str] | None:
    """Return a fresh template identifier's defining module and source name."""
    if isinstance(symbol, str) and symbol.startswith(TEMPLATE_PREFIX):
        serial, sep, rest = symbol[len(TEMPLATE_PREFIX):].partition("_")
        module, _, name = rest.partition("_")
        if sep and serial.isdecimal() and name.isidentifier():
            try:
                return bytes.fromhex(module).decode(), name
            except ValueError:
                pass
    return None


# Keywords that stay unrenamed: macro names, `cond`/`case` `else`, and Python
# constants used in library code.
UNRENAMED_KEYWORDS = frozenset(
    {"if", "lambda", "import", "raise", "and", "or", "else", "True", "False", "None"}
)


# Munged names of the `(scheme base)` procedures whose calls compile to Python
# expressions (see `hissp_scheme.macro.primitives`).
INTEGRATED_PRIMITIVES = frozenset(
    {
        "QzPLUS_",
        "QzH_",
        "QzSTAR_",
        "QzEQ_",
        "QzLT_",
        "QzGT_",
        "QzLT_QzEQ_",
        "QzGT_QzEQ_",
        "vectorQzH_ref",
        "vectorQzH_setQzBANG_",
    }
)


def rename_keyword(symbol: str) -> str:
    """Rename an already-munged symbol if it's a Python keyword."""

    if keyword.iskeyword(symbol) and symbol not in UNRENAMED_KEYWORDS:
        return KEYWORD_PREFIX + symbol
    return symbol


def restore_keyword(symbol: str) -> str:
    if symbol.startswith(KEYWORD_PREFIX):
        return symbol[len(KEYWORD_PREFIX) :]
    return symbol


def munge(name: str) -> str:
    """Scheme source spelling to the Python identifier used for the binding."""

    return rename_keyword(hissp.munge(name))


def demunge(symbol: str) -> str:
    """Python identifier for a Scheme binding back to its source spelling."""

    return hissp.demunge(restore_keyword(symbol))
