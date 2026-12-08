# Changelog

Changes to Ocotillo that a user would notice, newest first. The layout follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the numbers follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

While the version is 0.x, a change that breaks existing programs raises the
minor number and anything else raises the patch number.

## [Unreleased]

## [0.2.1] - 2026-12-08

### Added

- `(srfi 158)`, generators and accumulators. A procedure given to
  `make-coroutine-generator` can call `yield` from anywhere. It runs on a
  thread of its own, in the dynamic environment of the call it is answering.
  [Libraries](docs/libraries.md#srfis) says where the thread shows. An
  import of `(srfi 158)` now finds this library ahead of one installed by
  Akku.

## [0.2.0] - 2026-12-08

Install it, run it: a program's libraries are compiled as it imports them,
so nothing is built first and no program keeps a list of them.

### Added

- The `ocotillo` command. Alone it starts the REPL, and `ocotillo FILE.scm
  ARG ...` runs a program with the rest as its command line.
  `python -m ocotillo` and `uvx ocotillo-scheme` are the same command.
- A program imports the libraries in the `.sld` files beside it. A library
  is compiled the first time it's imported and compiled again only when its
  source, a file it includes, a library it imports, or Ocotillo has changed.
- A `[tool.ocotillo]` table in `pyproject.toml` marks a project, and its
  `library-path` lists the directories of the project's libraries.
- `(world terrain)` can be the file `world_terrain.sld` as well as
  `world/terrain.sld`, and is the Python module `world_terrain`. Python
  imports a project's libraries by name once it has imported `ocotillo`.
- `ocotillo build ENTRY ... -o DIR` compiles the libraries that programs
  import, and a run with `OCOTILLO_PREBUILT=DIR` loads them without their
  sources.
- `ocotillo.run(path, argv)` and `ocotillo.repl()` in Python.
- A license: Ocotillo is released under the Apache License 2.0.

### Changed

- Compiled libraries are kept in `.scheme-build` in the project, or in the
  user's cache directory outside one, and no longer beside the package.
  `--build-dir` and `OCOTILLO_BUILD_DIR` choose another directory.
- A library found on the library path or in an Akku project is cached like a
  bundled one. A traceback through a cached library shows its generated
  Python, where one compiled in the same run shows the Scheme source.
- The REPL looks for libraries in the working directory.
- The REPL's module is `ocotillo.console`, since `ocotillo.repl` is now the
  function that starts it.
- The browser REPL keeps its sessions in tabs on one page. Demos open as tabs
  instead of new browser tabs, and **+** starts another session.
- A browser demo enters its steps one at a time, each followed by its output.
- A browser session starts by printing the Ocotillo version.

### Removed

- The `scheme-repl` and `scheme-test` commands. Use `ocotillo` and
  `python -m ocotillo.test`.
- `ocotillo.build`, with `build_core_libraries`. Nothing has to be called
  before a library is imported.
- `ocotillo.source_libraries` and `ocotillo.CORE_LIBRARY_PATHS`.
  `ocotillo.libraries` finds libraries now, and `ocotillo.core_library_files()`
  still lists the bundled ones.

## [0.1.0] - 2026-12-07

First release.

### Added

- An R7RS Scheme that compiles to Python: a reader, a hygienic macro expander
  (`syntax-rules` and `er-macro-transformer`), and a compiler that emits Python
  source with proper tail calls and Scheme line numbers.
- The R7RS-small libraries, including `(scheme eval)`, `(scheme repl)` and
  `(scheme r5rs)`.
- SRFI 1, 18, 27, 28, 64, 69, 128, 132, 151, 160, 170, 177, 180, 192 and 215.
- `(scheme python)` for calling Python from Scheme, with dot syntax
  (`obj.attr`, `(.method obj)`, `module..name`) in the modules that import it.
- `(net fetch)` and `(concurrency futures)`.
- A Scheme library is a Python module, so Python imports Scheme libraries by
  name. The README documents how Scheme names are spelled in Python.
- The `scheme-repl` and `scheme-test` commands, and a REPL that runs in the
  browser.
- Importing R7RS libraries installed by Akku.
- The feature identifiers `ocotillo` and `ocotillo-0.1.0`, and
  `scheme-repl --version`.

[Unreleased]: https://github.com/vidjuheffex/ocotillo/compare/v0.2.1...HEAD
[0.2.1]: https://github.com/vidjuheffex/ocotillo/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/vidjuheffex/ocotillo/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/vidjuheffex/ocotillo/releases/tag/v0.1.0
