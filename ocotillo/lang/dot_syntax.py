"""The binding `(scheme python)` exports as `dot-syntax`.

    (import ocotillo.lang.dot_syntax)

A library imports this module to write Python access with dots without
importing `(scheme python)`, which is how the bundled libraries have it.
See `ocotillo.lang.expand.DOT_SYNTAX`.
"""

from __future__ import annotations

from types import SimpleNamespace

from ocotillo import names
from ocotillo.lang.expand import DOT_SYNTAX

# Imported values: none. Imported macros: Scheme spelling -> `_macro_` name.
__scheme_exports__ = {}
__scheme_macros__ = {DOT_SYNTAX.name: names.munge(DOT_SYNTAX.name)}
_macro_ = SimpleNamespace(**{names.munge(DOT_SYNTAX.name): DOT_SYNTAX})
