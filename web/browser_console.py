"""Browser REPL and session-local package installers exported by (web repl)."""

import sys

from ocotillo import __version__
from ocotillo.lang.module import install_import
from ocotillo.lang.read import IncompleteInput
from ocotillo.console import create_console
from ocotillo.runtime.text import string_q
from ocotillo.runtime.printer import write_string
from ocotillo.runtime.symbols import string_to_symbol
from scheme_packages import PackageSession
from ocotillo.runtime.pairs import py_to_list


# Each Web Worker owns one console. Drain its requests between top-level forms
# so the next import can resolve the installed module during macro expansion.
_requirements: list[tuple[str, str]] = []
_scheme = None


def _scheme_packages():
    global _scheme
    if _scheme is None:
        _scheme = PackageSession()
    return _scheme


def install_python_package(requirement: str) -> None:
    """Request a Python package for the current browser session."""
    if not string_q(requirement) or not requirement.strip():
        raise ValueError("install-python-package expects a nonempty requirement string")
    _requirements.append(("python", str(requirement)))


def install_scheme_package(package):
    """Request an Akku package by its printed name or a quoted library name."""
    _requirements.append(("scheme", _package_name(package)))


def _package_name(package):
    return str(package).strip() if string_q(package) else write_string(package)


def available_scheme_packages():
    """Return the names accepted by install-scheme-package in this release."""
    return py_to_list(sorted(_scheme_packages().catalog))


def scheme_package_libraries(package):
    """List the Scheme import names verified for a browser package."""
    name = _package_name(package)
    if name not in _scheme_packages().catalog:
        raise ValueError(f"unknown Scheme package: {name}")
    return py_to_list([
        py_to_list([int(p) if p.isdecimal() else string_to_symbol(p)
                    for p in path.removesuffix(".sld").split("/")])
        for path in _scheme_packages().catalog[name]["libraries"]
    ])


async def _install_requested() -> bool:
    """Install this form's requirements, reporting the first failure to the REPL."""
    for kind, requirement in _requirements:
        print(f"Installing {requirement}…", flush=True)
        try:
            if kind == "scheme":
                await _scheme_packages().install(requirement)
            else:
                from pyodide_js import loadPackage
                await loadPackage("micropip")
                import micropip
                await micropip.install(requirement)
        except Exception as error:
            print(f"Could not install {requirement}: {error}", file=sys.stderr)
            return False
    _requirements.clear()
    return True


def start_console():
    """Return an async push function for the worker's persistent console."""
    console = create_console()
    install_import(console.locals, ("web", "repl"))
    print(f"Ocotillo {__version__}", flush=True)

    async def push(source: str) -> bool:
        console.buffer.append(source)
        try:
            with console.compiled_forms("\n".join(console.buffer), console.filename) as forms:
                for code in forms:
                    exec(code, console.locals)
                    if _requirements and not await _install_requested():
                        break
        except IncompleteInput:
            return True
        finally:
            _requirements.clear()
        console.resetbuffer()
        return False

    return push
