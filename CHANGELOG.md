# Changelog

Changes to Ocotillo that a user would notice, newest first. The layout follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the numbers follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

While the version is 0.x, a change that breaks existing programs raises the
minor number and anything else raises the patch number.

## [Unreleased]

## [0.7.0] - 2026-12-12

### Added

- Add the `ocotillo lsp` stdio language server. Share the real
  Scheme compiler's lexical binding and macro expansion rules with source
  analysis, including hygienic occurrence tracking, hover, definition and
  implementation navigation, document references and highlights, diagnostics,
  expression/import completion and signature help. Resolve source-visible
  Python APIs and conservative receiver types without importing workspace
  modules or executing application code. Run analysis in a bounded worker.
  See [editor setup and limitations](docs/lsp.md).

## [0.6.2] - 2026-12-11

### Fixed

- Decode URL-encoded form fields from bytes in WHATWG order: split fields,
  replace plus signs, percent-decode, then decode UTF-8. Preserve characters
  split between literal and escaped bytes, including a literal BOM.

## [0.6.1] - 2026-12-11

### Fixed

- Validate native Fetch HTTP/1.1 response framing, including identical
  repeated Content-Length values, invalid lengths and transfer codings,
  chunk delimiters and complete trailers. Normalize received header values.
  Extend the portable Fetch suite with raw HTTP framing regressions.

## [0.6.0] - 2026-12-11

### Documentation

- Correct the R7RS-large progress table to track the published edition
  ballots, including the implemented `(scheme charset)` and `(scheme text)`
  libraries, and distinguish edition selections from final standard conformance.

### Added

- Complete the server-side Fetch streaming contract: non-consuming readiness,
  interim response handling, bounded gzip/deflate decoding, and validation of
  multipart media types and boundaries. Add a standalone portable test suite.

- Add Fetch deadline and combined cancellation signals
  (`abort-signal-timeout`, `abort-signal-any`, `timeout-error?`).
  Preserve cancellation causes across redirects, clones and body reads.

- Implement SRFI 275 URI, IRI, path, normalization and utility libraries,
  with persistent updates, strict UTF-8 percent encoding and RFC 3986/3987
  parsing and resolution.

- Add SRFI 48 intermediate format strings, sharing a formatter with SRFI 28
  while preserving the basic library's directive set.

- Implement SRFI 152's reduced string library and SRFI 135 immutable texts,
  including `(srfi 135 texts)` and the adopted `(scheme text)` facade.
  Both use shared Unicode string algorithms; R7RS-small bindings are unchanged.

- Implement SRFI 14 character sets and the adopted `(scheme charset)` library,
  using compact immutable Unicode ranges and functional linear updates.

- Add `(ocotillo keywords)` with first-class `apply/kw` for Scheme keyword
  association lists and native Python mappings. Re-export the keyword forms
  and `apply/kw` from `(scheme python)`.

### Changed

- **Breaking:** `fetch` and `make-request` now accept a single optional
  association list of named options rather than positional options.
  Requests retain explicit configuration; per-call options take precedence.
  Add `headers-contains?` and enforce the generated multipart Content-Type.

- Use WHATWG URL for Fetch parsing, serialization, redirect resolution and
  origin checks. Preserve the canonical request target across native transports.
  **Breaking:** request URLs follow WHATWG serialization, including fragments,
  omitted default ports, numeric IPv4 and encoded dot-segment normalization.
  Public SRFI 275 behavior is unchanged.

- Restore the ordinary `**` keyword in SRFI 177. **Breaking:** replace
  `(call/kw proc arg ... (** options))` with
  `(apply/kw proc arg ... options)` from `(ocotillo keywords)` or `(scheme python)`.

## [0.5.12] - 2026-12-11

### Fixed

- Initialize each SRFI 18 thread with its own exception handler instead of
  inheriting the creator's handlers. Preserve creation-time parameter
  bindings and deliver uncaught exceptions to joining threads.

## [0.5.11] - 2026-12-11

### Changed

- License Ocotillo's original code under MIT instead of Apache-2.0.
  Preserve third-party notices and the licenses of previous releases.

## [0.5.10] - 2026-12-11

### Added

- Add optional timeouts and fallback values to `await` and `touch`.
  Timing out does not cancel the future.

## [0.5.9] - 2026-12-11

### Fixed

- Inherit active parameter bindings when creating SRFI 18 threads, including
  eager and lazy futures. Do not rerun parameter conversion procedures.

## [0.5.8] - 2026-12-11

### Fixed

- Make `await-all` explicitly reject zero or multiple values per future,
  rather than relying on implementation-specific `let-values` arity errors.

## [0.5.7] - 2026-12-11

### Added

- Add optional eager or lazy scheduling to futures. Eager remains the default;
  lazy futures start on demand, and polling never starts them. `await-all`
  starts all lazy inputs before collecting results in order.

## [0.5.6] - 2026-12-11

### Added

- Generate a searchable Scheme library reference and publish the existing guides
  alongside the browser REPL, with a Docs link and the same visual styling.

## [0.5.5] - 2026-12-11

### Fixed

- Remove a stale Scheme library source that prevented the browser build.

## [0.5.4] - 2026-12-11

### Added

- Add adopted `(scheme generator)` (SRFI 158), `(scheme list-queue)` (SRFI 117),
  and `(scheme bytevector)` (R6RS bytevectors with the adopted R7RS-small
  `bytevector-copy!` order), with focused Scheme and export tests. Availability
  does not imply full conformance.
- Add `(scheme string)` to the not-yet-implemented R7RS-large status table.

## [0.5.3] - 2026-12-10

### Changed

- Add a Red, Tangerine, and Yellow implementation-progress table to the README.

## [0.5.2] - 2026-12-10

### Added

- Implement adopted R7RS-large `(scheme box)` (SRFI 111) and `(scheme division)` (SRFI 141) libraries.

## [0.5.1] - 2026-12-10

### Added

- Add R7RS-large facades for lists, comparators, sorting, bitwise operations,
  ordinary vectors, and SRFI 160 numeric vectors.
- Implement SRFI 133 ordinary vectors and the `(scheme vector)` library.

### Fixed

- Correct SRFI 1 exports and improve SRFI 132 sorting/selection, SRFI 151
  bit-field reversal, and SRFI 158 accumulator EOF handling.

## [0.5.0] - 2026-12-09

### Added

- Release tooling under `uv run release` for patch, minor, and major version
  bumps. It promotes changelog notes, updates `ocotillo.__version__`, commits,
  tags, and can skip pushing with `--no-push`.
- GitHub Release creation in the tag-triggered release workflow, alongside the
  existing PyPI publish.
- Add "ocotillo.library_paths" to import providers and document its usage for scheme libraries.

## [0.4.0] - 2026-12-09

### Added

- Completed `(srfi 211 low-level)` with syntax templates (`syntax` and
  `#'template`), syntax unwrapping, identifier predicates and comparison,
  and fresh identifier generation. A one-argument procedure can now serve
  as a low-level transformer, including with `make-variable-transformer`.

### Changed

- Both the low-level and explicit-renaming libraries export `identifier?`.
  The low-level predicate recognizes syntax identifiers, while the
  explicit-renaming predicate also accepts symbols. When importing both
  libraries, use `only`, `rename`, or `prefix` to select the intended binding.

## [0.3.2] - 2026-12-09

### Added

- Explicit-renaming macros can call `(declaration-module)` to get the calling
  module's name for a top-level declaration, or `#f` for a lexical declaration.

## [0.3.1] - 2026-12-08

### Fixed

- Imported library variables now follow assignments in their defining library,
  including changes to exported procedures when a library is reloaded.
- Writing a cyclic record terminates, including when an error message prints
  a record that contains itself.

## [0.3.0] - 2026-12-08

The minor number goes up because the procedure of an
`er-macro-transformer` macro is now given identifiers where it was given
symbols. "Changed" below says what to write instead.

### Added

- `(srfi 139)`, syntax parameters: `define-syntax-parameter` and
  `syntax-parameterize`. A macro can give its user a keyword, such as
  `return`, that means something only inside the macro's body.
- Four of the libraries of SRFI 211, each whole:
  `(srfi 211 explicit-renaming)` with `er-macro-transformer` and
  `identifier?`, `(srfi 211 identifier-syntax)`,
  `(srfi 211 variable-transformer)` with `make-variable-transformer`, and
  `(srfi 211 syntax-parameter)`. A keyword can now stand for an expression
  where it's written alone, and say what `set!` of it does.
  [Libraries](docs/libraries.md#srfis) lists the libraries of the SRFI that
  aren't provided.
- `(srfi 211 low-level)` with `identifier->symbol`, which gives the symbol
  an identifier was written as, and `construct-identifier`, which makes a
  name for whoever wrote another identifier. The rest of what the SRFI
  lists for the library isn't there yet.
- `(srfi 190)`, coroutine generators written as a body:
  `coroutine-generator`, `define-coroutine-generator` and `yield`. They are
  the generators of `(srfi 158)` and run as those do.
- Coroutine generators work in the browser REPL: `make-coroutine-generator`
  and `make-for-each-generator` of `(srfi 158)`, and `(srfi 190)`. The
  procedure runs on a WebAssembly stack of its own there, which needs a
  browser with WebAssembly stack switching (JavaScript Promise
  Integration). Before, the first call raised an error, as it still does in
  a browser without it. [Libraries](docs/libraries.md#srfis) says what
  differs from the desktop.

### Changed

- The keyword of an `er-macro-transformer` macro written alone, such as `k`
  in `(list k)`, is a use of the macro, and the procedure is called with the
  identifier. Before, it was a syntax error, as a `syntax-rules` keyword
  written alone still is.
- `er-macro-transformer` is a procedure, as SRFI 211 has it, and no longer
  syntax. The transformer of a syntax definition can be any expression
  whose value it returned, evaluated while the program is compiled:
  `(define-syntax k (make-my-transformer 1))`. An import of it from
  `ocotillo.lang.core` still works.
- The procedure of `er-macro-transformer` is given the identifiers of its
  form as identifier objects, as SRFI 211 has it, and no longer as symbols.
  `symbol?` is false of one and `(eq? (cadr form) 'else)` is always false:
  use `identifier?`, `(compare (cadr form) (rename 'else))`, and
  `identifier->symbol` of `(srfi 211 low-level)` for the name. A macro that
  only puts the parts of its form in its result is unaffected.
- `rename` takes a whole form as well as a symbol. It renames the symbols
  the procedure wrote and leaves the identifiers of the macro's use as they
  are.
- A symbol that the procedure puts in its result means what it would where
  the macro's keyword was written, which matters when another macro's
  template wrote the keyword: before, such a symbol was looked up in the
  program that used that template.
- A keyword defined with `er-macro-transformer` where the module already
  had a variable of its name is the keyword from then on. Before, the name
  written alone was still the variable.

### Fixed

- A transformer procedure in `let-syntax`, `letrec-syntax` or a body that
  used a local variable of the procedure around it failed with an internal
  `ValueError`. It's a syntax error now that names the variable, since the
  procedure is called while the program is compiled.
- A circular literal in a program, such as `'#0=(a b . #0#)`, is the
  circular list it's written as. Before, compiling it never ended and used
  more and more memory.
- A part of a literal with a datum label is one object wherever the literal
  has it: in `'(#0=(a) #0#)` the two elements are `eq?`. Before, each was a
  list of its own.
- `equal?` returns for circular lists and vectors, as R7RS requires:
  `(equal? '#0=(a b . #0#) '#0=(a b a b . #0#))` is `#t`. Before, it never
  returned for circular lists and raised `RecursionError` for vectors, as
  it did for lists nested some thousands deep, which it now compares.
- A cycle in a program outside a literal is a syntax error, as R7RS has it
  as an error: a form that is a part of itself, such as `#0=(when #t #0#)`,
  a circular list where a form has a list, such as the arguments in
  `(+ . #0=(1 . #0#))`, and a cycle in a `syntax-rules` or
  `identifier-syntax` form, a quasiquote template, a `cond-expand`
  requirement or an import set. Before, compiling one never ended, and most
  used more and more memory.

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

[Unreleased]: https://github.com/vidjuheffex/ocotillo/compare/v0.7.0...HEAD
[0.7.0]: https://github.com/vidjuheffex/ocotillo/compare/v0.6.2...v0.7.0
[0.6.2]: https://github.com/vidjuheffex/ocotillo/compare/v0.6.1...v0.6.2
[0.6.1]: https://github.com/vidjuheffex/ocotillo/compare/v0.6.0...v0.6.1
[0.6.0]: https://github.com/vidjuheffex/ocotillo/compare/v0.5.12...v0.6.0
[0.5.12]: https://github.com/vidjuheffex/ocotillo/compare/v0.5.11...v0.5.12
[0.5.11]: https://github.com/vidjuheffex/ocotillo/compare/v0.5.10...v0.5.11
[0.5.10]: https://github.com/vidjuheffex/ocotillo/compare/v0.5.9...v0.5.10
[0.5.9]: https://github.com/vidjuheffex/ocotillo/compare/v0.5.8...v0.5.9
[0.5.8]: https://github.com/vidjuheffex/ocotillo/compare/v0.5.7...v0.5.8
[0.5.7]: https://github.com/vidjuheffex/ocotillo/compare/v0.5.6...v0.5.7
[0.5.6]: https://github.com/vidjuheffex/ocotillo/compare/v0.5.5...v0.5.6
[0.5.5]: https://github.com/vidjuheffex/ocotillo/compare/v0.5.4...v0.5.5
[0.5.4]: https://github.com/vidjuheffex/ocotillo/compare/v0.5.3...v0.5.4
[0.5.3]: https://github.com/vidjuheffex/ocotillo/compare/v0.5.2...v0.5.3
[0.5.2]: https://github.com/vidjuheffex/ocotillo/compare/v0.5.1...v0.5.2
[0.5.1]: https://github.com/vidjuheffex/ocotillo/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/vidjuheffex/ocotillo/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/vidjuheffex/ocotillo/compare/v0.3.2...v0.4.0
[0.3.2]: https://github.com/vidjuheffex/ocotillo/compare/v0.3.1...v0.3.2
[0.3.1]: https://github.com/vidjuheffex/ocotillo/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/vidjuheffex/ocotillo/compare/v0.2.1...v0.3.0
[0.2.1]: https://github.com/vidjuheffex/ocotillo/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/vidjuheffex/ocotillo/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/vidjuheffex/ocotillo/releases/tag/v0.1.0
