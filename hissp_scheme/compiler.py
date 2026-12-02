"""Hissp compilation of Scheme variable references."""

from typing import NoReturn

from hissp.compiler import Compiler


# Bundled library procedures whose Scheme spelling is also a Python builtin.
LIBRARY_BUILTINS = frozenset(
    {"abs", "any", "filter", "format", "hash", "list", "map", "max", "min", "round", "zip"}
)


def unbound_identifier(name: str) -> NoReturn:
    """Raise the evaluation error for a missing Scheme binding."""
    raise NameError(f"unbound identifier: {name}", name=name)


class SchemeCompiler(Compiler):
    """Compile Scheme names that overlap with Python builtins."""

    def fragment(self, code: str) -> str:
        """Compile a bare library name using the lexical or module binding."""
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
