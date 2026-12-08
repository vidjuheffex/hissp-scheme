# Changelog

Changes to Ocotillo that a user would notice, newest first. The layout follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the numbers follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

While the version is 0.x, a change that breaks existing programs raises the
minor number and anything else raises the patch number.

## [Unreleased]

### Changed

- The browser REPL keeps its sessions in tabs on one page. Demos open as tabs
  instead of new browser tabs, and **+** starts another session.
- A browser demo enters its steps one at a time, each followed by its output.
- A browser session starts by printing the Ocotillo version.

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

[Unreleased]: https://github.com/vidjuheffex/ocotillo/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/vidjuheffex/ocotillo/releases/tag/v0.1.0
