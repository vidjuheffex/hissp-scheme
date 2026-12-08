"""Runtime procedures for (scheme eval) and the R5RS environment specifiers."""

from __future__ import annotations

import itertools

from ocotillo import names
from ocotillo.lang.expand import import_spec
from ocotillo.lang.module import (
    INTERACTION_ENVIRONMENT as _INTERACTION_ENVIRONMENT,
    InteractionEnvironment,
    Session,
    install_import,
)

_serial = itertools.count(1)

# The syntactic bindings of R5RS, which are all `null-environment` has.
_R5RS_SYNTAX = (
    "define", "lambda", "if", "set!", "begin", "let", "let*", "letrec",
    "do", "cond", "case", "and", "or", "quote", "quasiquote", "delay", "define-syntax",
    "let-syntax", "letrec-syntax", "syntax-rules", "else", "=>", "...", "_",
)


def _new_environment():
    """A specifier for new bindings, which have `import` and nothing else.

    The bindings are a module's globals without the module: nothing refers to
    an environment by name, so it lasts as long as its specifier or a
    procedure made in it, and no longer.
    """
    env = {"__name__": f"_ocotillo_environment_{next(_serial)}"}
    specifier = InteractionEnvironment(env)
    # `(interaction-environment)` evaluated in the environment is the environment.
    env[_INTERACTION_ENVIRONMENT] = specifier
    return specifier


def environment(*import_sets):
    """A new environment with the bindings of the import sets."""
    specifier = _new_environment()
    if import_sets:
        install_import(specifier.bindings, *map(import_spec, import_sets))
    return specifier


def _require_version(version, procedure):
    if type(version) is not int or version != 5:
        raise ValueError(f"{procedure} supports version 5, got {version!r}")


def scheme_report_environment(version):
    """A new environment with the bindings of `(scheme r5rs)`."""
    _require_version(version, "scheme-report-environment")
    specifier = _new_environment()
    install_import(specifier.bindings, ("scheme", "r5rs"))
    return specifier


def null_environment(version):
    """A new environment with the syntactic bindings of `(scheme r5rs)`."""
    _require_version(version, "null-environment")
    specifier = _new_environment()
    install_import(
        specifier.bindings, ("only", ("scheme", "r5rs"), *map(names.munge, _R5RS_SYNTAX))
    )
    return specifier


def eval(expression, environment):
    """Evaluate the expression or definition `expression` in `environment`."""
    if not isinstance(environment, InteractionEnvironment):
        raise TypeError("eval expected an environment specifier")
    env = environment.bindings
    return Session(env, filename=env.get("__file__")).evaluate(expression)
