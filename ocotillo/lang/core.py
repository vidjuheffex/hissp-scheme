"""The core syntax, as a library that `(scheme base)` imports and re-exports.

    (import ocotillo.lang.core)

The bindings are the `Special` objects that the expander recognizes by
identity, so a module can import them under any names.
"""

from __future__ import annotations

from types import SimpleNamespace

from ocotillo import names
from ocotillo.lang.expand import CORE

# Imported values: none. Imported macros: Scheme spelling -> `_macro_` name.
__scheme_exports__ = {}
__scheme_macros__ = {name: names.munge(name) for name in CORE}
_macro_ = SimpleNamespace(**{names.munge(name): form for name, form in CORE.items()})
