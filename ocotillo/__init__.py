"""Scheme that compiles to Python.

`Session` compiles and runs Scheme source in a module's globals,
`transpile_scheme_file` compiles a source file to a Python module, and
`main_module` makes a fresh `__main__` for a program. The rest of this module
locates the bundled libraries.
"""

from __future__ import annotations

from importlib import resources
from pathlib import Path

# The one place the version is written. `pyproject.toml` reads it from here.
__version__ = "0.1.0"

HOMOGENEOUS_VECTOR_TAGS = (
    "s8", "u8", "s16", "u16", "s32", "u32", "s64", "u64", "f32", "f64", "c64", "c128",
)
CORE_LIBRARY_PATHS = (
    ("scheme", "scheme_pairs.sld"),
    ("scheme", "scheme_base.sld"),
    ("scheme", "scheme_inexact.sld"),
    ("scheme", "scheme_complex.sld"),
    ("scheme", "scheme_lazy.sld"),
    ("scheme", "scheme_case_lambda.sld"),
    ("scheme", "scheme_process_context.sld"),
    ("scheme", "scheme_time.sld"),
    ("scheme", "scheme_cxr.sld"),
    ("scheme", "scheme_write.sld"),
    ("scheme", "scheme_read.sld"),
    ("scheme", "scheme_load.sld"),
    ("scheme", "scheme_repl.sld"),
    ("scheme", "scheme_char.sld"),
    ("srfi", "srfi1.sld"),
    ("srfi", "srfi18.sld"),
    ("concurrency", "concurrency_futures.sld"),
    ("srfi", "srfi27.sld"),
    ("srfi", "srfi28.sld"),
    ("srfi", "srfi64.sld"),
    ("srfi", "srfi69.sld"),
    ("srfi", "srfi128.sld"),
    ("srfi", "srfi132.sld"),
    ("srfi", "srfi151.sld"),
    ("scheme", "scheme_python.sld"),
    ("scheme", "scheme_file.sld"),
    ("scheme", "scheme_eval.sld"),
    ("scheme", "scheme_r5rs.sld"),
    ("srfi", "srfi160_base.sld"),
    *(("srfi", f"srfi160_{tag}.sld") for tag in HOMOGENEOUS_VECTOR_TAGS),
    ("srfi", "srfi170.sld"),
    ("srfi", "srfi177.sld"),
    ("srfi", "srfi180.sld"),
    ("srfi", "srfi192.sld"),
    ("net", "net_fetch.sld"),
    ("srfi", "srfi215.sld"),
)


def package_dir() -> Path:
    """Return the root package directory containing bundled sources."""

    return Path(str(resources.files(__name__)))


def scheme_source_dir() -> Path:
    """Return the directory containing bundled `(scheme ...)` sources."""

    return package_dir() / "scheme"


def srfi_source_dir() -> Path:
    """Return the directory containing bundled `(srfi ...)` sources."""

    return package_dir() / "srfi"


def core_library_files() -> tuple[Path, ...]:
    """Return core libraries in dependency order for transpilation."""

    base = package_dir()
    return tuple(base / folder / name for folder, name in CORE_LIBRARY_PATHS)


def __getattr__(name):
    # The compiler imports this package, so its names are looked up on demand.
    if name in ("Session", "main_module", "transpile_scheme_file"):
        from ocotillo.lang import module

        return getattr(module, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
