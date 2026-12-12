"""The `ocotillo` command, and the functions it calls.

    ocotillo                          start the REPL
    ocotillo FILE [ARG ...]           run a program
    ocotillo build ENTRY ... -o DIR   compile ahead what programs import
    ocotillo lsp                     start the language server
    ocotillo dap                     start the debug adapter (requires debugpy)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ocotillo import __version__, libraries


def run(path, argv=None, *, library_path=(), build_dir=None, prebuilt=None,
        source_libraries=False):
    """Run the Scheme program in a file as `__main__`.

    `argv` is the rest of the program's command line, after its own name. Its
    libraries are looked for beside it and in the project around it, after
    the directories of `library_path`. They're compiled into `build_dir`, or
    into the project's `.scheme-build` or the user's cache directory. With
    `prebuilt`, they're loaded from that directory as `ocotillo build` left
    them, without a look at their sources.
    With source_libraries, compile libraries directly from source without reading
    or writing their generated Python caches, retaining Scheme code locations.
    """
    from ocotillo.lang.module import Session, main_module

    file = Path(path).resolve(strict=True)
    source = file.read_text("utf8")
    libraries.discover(
        file, library_path=library_path, build_dir=build_dir,
        prebuilt=prebuilt, source_libraries=source_libraries,
    )
    module = main_module()
    module.__file__ = str(file)
    # As for a Python script, modules beside the program can be imported.
    sys.path.insert(0, str(file.parent))
    sys.argv = [str(path), *(argv or ())]
    Session(
        vars(module), filename=str(file), source_locations=source_libraries,
    ).run(source)


def repl(*, library_path=(), build_dir=None, import_base=True, show_python=False):
    """Start the interactive REPL, in the project around the working directory."""
    from ocotillo.console import interact

    interact(
        library_path=library_path,
        build_dir=build_dir,
        import_base=import_base,
        show_python=show_python,
    )


def build(entries, output, *, library_path=(), build_dir=None):
    """Compile into `output` every library that the entries import.

    An entry is a program, which is read and not run, or a library's source
    file. A program run with `output` as its `prebuilt` directory then starts
    without compiling them. Returns the files written.
    """
    entries = [Path(entry).resolve(strict=True) for entry in entries]
    # The first entry says which project this is. The libraries beside the
    # others are found as well.
    beside = [entry.parent for entry in entries[1:]]
    libraries.discover(entries[0], library_path=[*library_path, *beside], build_dir=build_dir)
    return libraries.build(entries, output)


def _shared_options(parser):
    parser.add_argument(
        "--library-path", action="append", type=Path, default=[], metavar="DIR",
        help="look for libraries in DIR before the program's own directories (repeatable)",
    )
    parser.add_argument(
        "--build-dir", type=Path, metavar="DIR",
        help="keep compiled libraries in DIR (default: .scheme-build in the project, "
        "or the user's cache directory outside one)",
    )


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["build"]:
        return _build(argv[1:])
    if argv[:1] == ["lsp"]:
        from ocotillo.lsp.server import main as lsp_main

        return lsp_main(argv[1:])
    if argv[:1] == ["dap"]:
        return _dap(argv[1:])
    parser = argparse.ArgumentParser(
        prog="ocotillo",
        usage="%(prog)s [options] [FILE [ARG ...]]\n       %(prog)s build ENTRY ... -o DIR\n       %(prog)s lsp\n       %(prog)s dap",
        description="Run a Scheme program, or start the REPL without one.",
        epilog="`ocotillo build --help` describes compiling a program's libraries ahead.",
    )
    parser.add_argument("--version", action="version", version=f"Ocotillo {__version__}")
    _shared_options(parser)
    parser.add_argument(
        "--no-base", action="store_true", help="start the REPL without importing (scheme base)"
    )
    parser.add_argument(
        "--show-python", action="store_true",
        help="in the REPL, print the Python each form compiles to before running it",
    )
    parser.add_argument(
        "--source-libraries", action="store_true",
        help="compile libraries from source without using their caches (for debugging)",
    )
    parser.add_argument("file", nargs="?", metavar="FILE", help="the program to run")
    parser.add_argument(
        "args", nargs=argparse.REMAINDER, metavar="ARG", help="the program's command line"
    )
    args = parser.parse_args(argv)
    try:
        if args.file is None:
            if args.source_libraries:
                parser.error("--source-libraries requires a program")
            repl(
                library_path=args.library_path,
                build_dir=args.build_dir,
                import_base=not args.no_base,
                show_python=args.show_python,
            )
        elif args.no_base or args.show_python:
            parser.error("--no-base and --show-python are for the REPL")
        elif not Path(args.file).is_file():
            parser.error(f"can't open {args.file}")
        else:
            run(args.file, args.args, library_path=args.library_path, build_dir=args.build_dir,
                source_libraries=args.source_libraries)
    except libraries.Error as error:
        parser.error(str(error))
    return 0


def _build(argv):
    parser = argparse.ArgumentParser(
        prog="ocotillo build",
        description="Compile the libraries that programs import into a directory, "
        "for a run that is to start without compiling them. Set OCOTILLO_PREBUILT "
        "to the directory for that run.",
    )
    parser.add_argument(
        "entries", nargs="+", type=Path, metavar="ENTRY",
        help="a program, which isn't run, or a library's source file",
    )
    parser.add_argument(
        "-o", "--output", required=True, type=Path, metavar="DIR",
        help="the directory to write the compiled libraries to",
    )
    _shared_options(parser)
    args = parser.parse_args(argv)
    for entry in args.entries:
        if not entry.is_file():
            parser.error(f"can't open {entry}")
    try:
        build(args.entries, args.output, library_path=args.library_path, build_dir=args.build_dir)
    except libraries.Error as error:
        parser.error(str(error))
    return 0


def _dap(argv):
    """Serve DAP over stdio using the optional Python debug adapter."""
    import importlib.util
    import runpy

    parser = argparse.ArgumentParser(
        prog="ocotillo dap",
        description="Start the debugpy adapter over standard input and output.",
    )
    parser.parse_args(argv)
    if importlib.util.find_spec("debugpy") is None:
        parser.error("debugpy is required; install it into Ocotillo's Python environment")
    # Run the same entry point as python -m debugpy.adapter. Don't parse the
    # Scheme program in this process, and don't write anything to stdout.
    saved = sys.argv
    sys.argv = ["debugpy.adapter"]
    try:
        runpy.run_module("debugpy.adapter", run_name="__main__", alter_sys=True)
    finally:
        sys.argv = saved
    return 0
