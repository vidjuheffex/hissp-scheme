"""Scheme that compiles to Python.

`run` runs a program from a file, and `repl` starts the interactive REPL.
`Session` compiles and runs Scheme source in a module's globals,
`transpile_scheme_file` compiles a source file to a Python module, and
`main_module` makes a fresh `__main__` for a program.

Importing this package lets Python's `import` find Scheme libraries: the
bundled ones, as `scheme_base` and `srfi1`, and a program's own. See
`ocotillo.libraries`.
"""

from __future__ import annotations

from pathlib import Path

# The one place the version is written. `pyproject.toml` reads it from here.
__version__ = "0.5.12"

HOMOGENEOUS_VECTOR_TAGS = (
    "s8", "u8", "s16", "u16", "s32", "u32", "s64", "u64", "f32", "f64", "c64", "c128",
)


def package_dir() -> Path:
    """Return the root package directory containing bundled sources."""

    return Path(__file__).parent


def scheme_source_dir() -> Path:
    """Return the directory containing bundled `(scheme ...)` sources."""

    return package_dir() / "scheme"


def srfi_source_dir() -> Path:
    """Return the directory containing bundled `(srfi ...)` sources."""

    return package_dir() / "srfi"


def core_library_files() -> tuple[Path, ...]:
    """Return the bundled libraries' sources, each after the ones it imports.

    Nothing needs this list to use them: a library is compiled when it's
    first imported. It's here for a program that compiles them itself.
    """

    return libraries.bundled_in_dependency_order()


def __getattr__(name):
    # The compiler imports this package, so its names are looked up on demand.
    if name in ("Session", "main_module", "transpile_scheme_file"):
        from ocotillo.lang import module

        return getattr(module, name)
    if name in ("run", "repl"):
        from ocotillo import cli

        return getattr(cli, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


from ocotillo import libraries  # noqa: E402

libraries.install()
