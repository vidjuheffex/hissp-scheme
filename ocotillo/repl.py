"""Interactive Scheme REPL for the bundled language layer."""

from __future__ import annotations

import argparse
import builtins
import sys
from code import InteractiveConsole
from contextlib import contextmanager, suppress
from pathlib import Path

from ocotillo import __version__, names
from ocotillo.build import DEFAULT_BUILD_DIR, build_core_libraries
from ocotillo.lang.module import Session, main_module
from ocotillo.lang.read import IncompleteInput
from ocotillo.runtime.printer import write_string
from ocotillo.source_libraries import configure_library_path, project_library_path


PS1 = "scm> "
PS2 = "... "
DEFAULT_FILENAME = "<scheme-repl>.scm"


def _sys_ps1() -> str:
    return str(getattr(sys, "ps1", PS1))


def _sys_ps2() -> str:
    return str(getattr(sys, "ps2", PS2))


class SchemeREPL(InteractiveConsole):
    """Read-evaluate-print loop for Scheme source."""

    def __init__(
        self,
        locals: dict[str, object] | None = None,
        filename: str = DEFAULT_FILENAME,
        *,
        show_python: bool = False,
    ) -> None:
        env = {} if locals is None else locals
        super().__init__(env, filename)
        self.session = Session(env, filename=filename)
        self.locals = self.session.env
        self.show_python = show_python

    def runsource(
        self, source: str, filename: str = "<input>", symbol: str = "single"
    ) -> bool:
        try:
            with self.compiled_forms(source, filename, symbol) as forms:
                for code in forms:
                    exec(code, self.locals)
        except IncompleteInput:
            return True
        return False

    @contextmanager
    def compiled_forms(self, source: str, filename: str, symbol: str = "single"):
        """Yield code one form at a time, with REPL output and error reporting.

        Callers execute each form before requesting the next. Imports and
        macros can depend on what the previous form did.
        """
        self.locals["__file__"] = filename
        # The whole submission is read before any of it runs. Input that ends
        # inside a datum here is retried with another line. The same error
        # later comes from the program, from `read` or an included file.
        try:
            units = self.session.units(source, filename, symbol)
        except IncompleteInput:
            raise
        except SyntaxError:
            self.showsyntaxerror()
            units = ()
        previous_hook = sys.displayhook
        sys.displayhook = _scheme_displayhook
        try:
            yield self._compile_forms(units)
        except SyntaxError:
            self.showsyntaxerror()
        except SystemExit:
            raise
        except BaseException:
            self.showtraceback()
        finally:
            sys.displayhook = previous_hook

    def _compile_forms(self, units):
        for unit in units:
            if self.show_python and unit.python:
                print(
                    _sys_ps1(),
                    unit.python.replace("\n", f"\n{_sys_ps2()}"),
                    sep="",
                    file=sys.stderr,
                )
            yield unit.code

    def showtraceback(self) -> None:
        error = sys.exc_info()[1]
        name = getattr(error, "name", None)
        # Python reports an unbound variable under its munged name.
        if (
            isinstance(error, NameError)
            and isinstance(name, str)
            and error.args == (f"name '{name}' is not defined",)
        ):
            error.args = (f"unbound identifier: {names.demunge(name)}",)
        super().showtraceback()

    def raw_input(self, prompt: str = "") -> str:
        prompt = {sys.ps1: PS1, sys.ps2: PS2}.get(prompt, prompt)
        return super().raw_input(prompt)

    def interact(self, banner: str | None = None, exitmsg: str | None = None) -> None:
        with suppress(ImportError):
            import readline  # noqa: F401

        return super().interact(banner, exitmsg)


def _scheme_displayhook(value: object) -> None:
    """Echo REPL results in Scheme `write` notation."""

    if value is None:
        return
    builtins._ = value
    print(write_string(value))


def create_console(
    locals: dict[str, object] | None = None,
    *,
    import_base: bool = True,
    show_python: bool = False,
) -> SchemeREPL:
    """Create an interactive console once the bundled libraries are on sys.path."""
    if locals is None:
        locals = main_module().__dict__

    locals["__file__"] = DEFAULT_FILENAME
    console = SchemeREPL(locals=locals, filename=DEFAULT_FILENAME, show_python=show_python)
    console.session.bootstrap(import_base=import_base)
    return console


def interact(
    locals: dict[str, object] | None = None,
    *,
    build_dir: Path | str = DEFAULT_BUILD_DIR,
    import_base: bool = True,
    show_python: bool = False,
    library_path=(),
) -> None:
    """Build bundled libraries and start the interactive Scheme REPL."""

    build_path = build_core_libraries(build_dir)
    configure_library_path(project_library_path(library_path))
    console = create_console(locals, import_base=import_base, show_python=show_python)
    base_status = "(scheme base) imported" if import_base else "no libraries imported"
    banner = (
        f"Ocotillo REPL; {base_status}; build cache: {build_path}\nCtrl-D exits."
    )
    console.interact(banner=banner)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Start the Ocotillo REPL.")
    parser.add_argument("--version", action="version", version=f"Ocotillo {__version__}")
    parser.add_argument(
        "--build-dir",
        type=Path,
        default=DEFAULT_BUILD_DIR,
        help=f"generated library cache directory (default: {DEFAULT_BUILD_DIR})",
    )
    parser.add_argument(
        "--library-path", action="append", type=Path, default=[], metavar="DIR",
        help="search DIR for R7RS .sld libraries before the Akku project (repeatable)",
    )
    parser.add_argument(
        "--no-base",
        action="store_true",
        help="start without importing (scheme base)",
    )
    parser.add_argument(
        "--show-python",
        action="store_true",
        help="echo compiled Python before evaluating each input",
    )
    args = parser.parse_args(argv)

    interact(
        build_dir=args.build_dir,
        import_base=not args.no_base,
        show_python=args.show_python,
        library_path=args.library_path,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
