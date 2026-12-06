"""Hissp compilation of Scheme variable references."""

from importlib import import_module
from typing import NoReturn

from hissp.compiler import Compiler

from hissp_scheme import names


# Bundled library procedures whose Scheme spelling is also a Python builtin.
LIBRARY_BUILTINS = frozenset(
    {"abs", "any", "filter", "format", "hash", "list", "map", "max", "min", "round", "zip"}
)


def unbound_identifier(name: str) -> NoReturn:
    """Raise the evaluation error for a missing Scheme binding."""
    raise NameError(f"unbound identifier: {name}", name=name)


def _template_location(env, fresh, module, name):
    """Find a macro-introduced global or the free variable in its definition module."""
    while fresh not in env:
        if module != env.get("__name__", "__main__"):
            env = vars(import_module(module))
        fresh = name
        # A macro can generate another transformer whose free reference
        # carries both expansion contexts.
        origin = names.template_origin(fresh)
        if origin is None:
            break
        module, name = origin
    return env, fresh


def read_template_global(env, fresh, module, name):
    """Read the binding selected by a free template reference."""
    namespace, key = _template_location(env, fresh, module, name)
    try:
        return namespace[key]
    except KeyError:
        raise NameError(f"unbound identifier: {names.demunge(key)}", name=key) from None


def set_template_global(env, fresh, module, name, value):
    """Update the same module location a template reference would read."""
    namespace, key = _template_location(env, fresh, module, name)
    namespace[key] = value
    return value


class SchemeCompiler(Compiler):
    """Compile Scheme variable references with their lexical and module bindings."""

    def fragment(self, code: str) -> str:
        """Compile a reference in its Scheme binding environment."""
        if origin := names.template_origin(code):
            module, name = origin
            # A consuming macro may turn the identifier into a parameter.
            # The bare reference also makes Python capture it in closures.
            return (
                f"({code} if {code!r} in __import__('builtins').locals() else "
                f"__import__('hissp_scheme.compiler', fromlist='*').read_template_global("
                f"__import__('builtins').globals(), {code!r}, {module!r}, {name!r}))"
            )
        if code in LIBRARY_BUILTINS:
            # Resolve at evaluation time, including imports made after a
            # procedure was compiled. Keeping the bare reference lets Python
            # capture an enclosing lexical binding and prefer it to a global.
            return (
                f"({code} if {code!r} in __import__('builtins').globals() "
                f"or {code!r} in __import__('builtins').locals() else "
                f"__import__('hissp_scheme.compiler', fromlist='*').unbound_identifier({code!r}))"
            )
        return super().fragment(code)
