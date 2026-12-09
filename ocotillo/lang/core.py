"""The core syntax, as a library that `(scheme base)` imports and re-exports.

    (import ocotillo.lang.core)

The bindings are the `Special` objects that the expander recognizes by
identity, so a module can import them under any names. With them come the
two procedures that make a transformer for a syntax definition.
"""

from __future__ import annotations

from types import SimpleNamespace

from ocotillo import names
from ocotillo.lang.expand import CORE, declaration_module, er_macro_transformer, make_variable_transformer

# Imported values: Scheme spelling -> value. Imported macros: Scheme spelling
# -> `_macro_` name.
__scheme_exports__ = {
    "declaration-module": declaration_module,
    "er-macro-transformer": er_macro_transformer,
    "make-variable-transformer": make_variable_transformer,
}
__scheme_macros__ = {name: names.munge(name) for name in CORE}
_macro_ = SimpleNamespace(**{names.munge(name): form for name, form in CORE.items()})
