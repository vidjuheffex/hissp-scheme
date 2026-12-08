"""Runtime procedures for (scheme load) and (scheme repl)."""

from pathlib import Path

from ocotillo.lang.module import (
    InteractionEnvironment,
    InteractionProcedure,
    evaluate_scheme_file,
)
from ocotillo.runtime.string_runtime import string_q


@InteractionProcedure
def interaction_environment(default: InteractionEnvironment) -> InteractionEnvironment:
    """Return the environment specifier for the importing module or REPL."""
    return default


_OMITTED = object()


@InteractionProcedure
def load(default: InteractionEnvironment, filename: str, environment=_OMITTED) -> None:
    """Evaluate a UTF-8 Scheme source file in the selected top-level environment."""
    if not string_q(filename):
        raise TypeError("load expected a filename string")
    if environment is _OMITTED:
        environment = default
    elif not isinstance(environment, InteractionEnvironment):
        raise TypeError("load expected an environment specifier")
    evaluate_scheme_file(Path(filename), environment.bindings)
