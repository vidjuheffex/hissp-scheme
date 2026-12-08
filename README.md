<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="web/logo-dark.png">
    <img src="web/logo.png" alt="Ocotillo" width="224">
  </picture>
</p>

# Ocotillo

This package is an R7RS Scheme that compiles to Python. It has its own
reader, hygienic macro expander and compiler, a runtime written in Python,
the R7RS-small libraries, and a set of SRFIs. A Scheme library is a Python
module, so Scheme and Python import each other directly.

[Try Ocotillo in your browser](https://vidjuheffex.github.io/ocotillo/)

Consumer projects depend on this Python package, but Scheme imports stay clean:

```scheme
(import (scheme base)
        (srfi 64))
```

There is no extra bundle namespace in Scheme source.

## Installing

Ocotillo is installed from a release tag on GitHub. The distribution is named
`ocotillo-scheme` and the Python package it installs is `ocotillo`. In a
`uv` project:

```toml
[project]
dependencies = ["ocotillo-scheme"]

[tool.uv.sources]
ocotillo-scheme = { git = "https://github.com/vidjuheffex/ocotillo", tag = "v0.1.0" }
```

## Versions

Releases follow [Semantic Versioning](https://semver.org), and
[CHANGELOG.md](CHANGELOG.md) lists what changed in each. While the version is
0.x, a change that breaks existing programs raises the minor number (0.1 to
0.2) and anything else raises the patch number.

`scheme-repl --version` prints the version, Python reads it as
`ocotillo.__version__`, and Scheme sees it as a feature identifier, so
`(cond-expand (ocotillo-0.1.0 ...))` selects code for one release.

The number is written once, as `__version__` in `ocotillo/__init__.py`. To
make a release, change it there, move the "Unreleased" notes in the changelog
under a heading for the new version, commit, and tag the commit `vX.Y.Z`.

## Running Tests

```sh
make test
```

`make test` runs the local Scheme suites, the pinned Chibi cases, and the Python
regression tests. To run just the Scheme and Chibi suites, use `uv run scheme-test`.
The [Chibi exclusion guide](tests/chibi/README.md#why-some-upstream-cases-are-excluded)
explains which upstream cases are omitted and why.

To run the focused [Fetch and futures](docs/fetch.md) suites, transport tests, and 100%
coverage check for both libraries and the Fetch runtime, run
`uv run --with coverage python tests/cover_fetch_futures.py`.

## REPL

```sh
uv run scheme-repl
```

The REPL caches the bundled libraries in `.scheme-build`. Later launches reuse
them when the compiler, source files, includes, and generated modules still match.
It then imports `(scheme base)` and evaluates Scheme forms interactively. Use `--no-base` to
start with only `import` and `define-library`, or `--show-python` to echo compiled
Python before each form is evaluated.

### Native REPL with Akku

Akku handles package selection, version locking, and installation for a project.
The native Ocotillo REPL can import the R7RS source libraries Akku installs.
From an Akku project with Ocotillo on your path, install SRFI 8 and start the REPL.

```sh
akku install '(srfi 8)'
scheme-repl
```

```scheme
(import (srfi 8))
(receive (a b) (values 19 23) (+ a b)) ; => 42
```

The REPL uses the activated project (`AKKU_ENV`) or finds the nearest ancestor's
`.akku/lib`. You can also pass `--library-path DIR` more than once, or use
`R7RS_PATH`. Explicit directories come first among external sources. Bundled
libraries retain their usual bindings. Source imports follow symlinks, resolve
relative includes, and load dependencies and macros on demand.

Compatibility is per library. The source must use R7RS forms and imports that
Ocotillo implements. R6RS libraries, shared-library FFI extensions, and
branches requiring another implementation need a port. Akku's upstream
implementation scanner has no Ocotillo target. [Akku manual](https://akkuscm.org/docs/manpage.html)

### Browser REPL

The browser runs the same console in a Pyodide WebAssembly worker. Press
**Enter** to evaluate a form or **Shift + Enter** to insert a newline. An
unfinished form gets a continuation prompt. Definitions and files last for
the session. **Restart** interrupts running code and starts a fresh session. On a demo page it reruns the setup and restores the example.
The editor supplies Scheme forms. Reads from the default input port return EOF.

The page opens with an empty prompt. Its demo strip opens separate REPLs for
Scheme packages, Python packages, pattern macros, and lazy streams. Each demo runs its setup,
shows the result, and leaves an expression to edit.

The browser preloads `(web repl)`. Paste these forms together to install an
Akku-indexed Scheme package, import its macro, and use it in the current tab.

```scheme
(available-scheme-packages)              ; package names accepted by the installer
(scheme-package-libraries '(srfi 8))     ; => ((srfi 8))
(install-scheme-package '(srfi 8))
(import (srfi 8))
(receive (a b) (values 19 23) (+ a b))   ; => 42
```

The installer also accepts a printed package name such as `"(srfi 8)"`.
It fetches the pinned release and its dependencies from the Pages site, checks
their SHA-256 digests, and makes their libraries available together. Restart
starts a fresh package session. The catalog lists the libraries that
imported in Pyodide when the snapshot was made, which checked their
initialization and macro expansion during loading. CI doesn't import them
again: a package that isn't R7RS fails where it's imported or used.
Individual procedures may have additional host requirements.

Use `install-python-package` for Python packages on PyPI.

```scheme
(install-python-package "humanize")
(import (only humanize intcomma))
(intcomma 1234567)  ; => "1,234,567"
```

Use the installer as a top-level form. The REPL waits before compiling the
next form, and an installation error stops the submission. The first install
loads micropip on demand. Packages need a pure-Python or compatible Pyodide
wheel and are installed for the current tab's session.

Build and serve the page locally with Node 24 and uv.

```sh
npm ci --prefix web
UV_PROJECT_ENVIRONMENT=web/.venv uv run --python 3.12 --locked python web/build.py
python3 -m http.server 8765 --bind 127.0.0.1 --directory web/dist
```

Open `http://127.0.0.1:8765/`. The build packages Pyodide, the locked Python
dependencies, and the transpiled Scheme libraries in `web/dist`.

The catalog and original release archives live under `web/akku/`, so a normal
site build uses the checked-in versions. To refresh the snapshot, install the
browser test dependencies and run `UV_PROJECT_ENVIRONMENT=web/.venv uv run --python 3.12 --locked python web/refresh_akku.py`.
The refresh reads Akku's public index, verifies Snow release hashes, and
tests individual R7RS libraries in Chromium. It repeats the imports with
only their selected dependencies before publishing the local snapshot.
You can supply an independently verified index with `--index Akku-index.scm`.
[Akku archive](https://archive.akkuscm.org/archive/)

GitHub Actions runs `make test` on Python 3.12, 3.13, and 3.14 and exercises
the built REPL in Chromium on pull requests and pushes to `main`. Successful
runs on `main` deploy the tested artifact to GitHub Pages. With the local
server running, use Chromium to exercise the same page.

```sh
(cd web && npx playwright-core install chromium)
node web/smoke.mjs http://127.0.0.1:8765/
```

## Repository Layout

```text
ocotillo/
  lang/              the reader, macro expander, and compiler
  scheme/            bundled `(scheme ...)` source libraries
  srfi/              bundled `(srfi ...)` source libraries
  net/               bundled `(net ...)` source libraries
  concurrency/       bundled `(concurrency ...)` source libraries
  runtime/           Python runtime used by compiled code and the libraries
  names.py           how Scheme names are spelled in Python
  build.py           the cache of compiled bundled libraries
  repl.py            the REPL
  test.py            package test runner
tests/               Scheme/SRFI/compiler test suites
```

Consumer apps should call `ocotillo.core_library_files()` to get the core
libraries in dependency order, then compile each with
`ocotillo.transpile_scheme_file(path, output_dir=build_dir)` into the
app's own build cache. Generated module names remain flat (`scheme_base`,
`srfi64`, etc.) so R7RS-style imports continue to resolve as `(scheme base)`
and `(srfi 64)`. `ocotillo.Session(globals).run(source)` compiles and
runs source text in a module's globals, as a console or a hot reload does.

## Language Stack

Source goes through four steps, one top-level form at a time, since a form
can define the macros and import the libraries that the next one uses:

```text
source text -> read -> data -> expand -> core forms -> emit -> Python
```

- `ocotillo/lang/read.py` is the reader. It serves source files, the REPL,
  `include`, `load`, and the `read` procedure, and records where each list
  began for error messages.
- `ocotillo/lang/syntax.py` has identifiers and the compile-time
  environments that give them meaning. `lang/expand.py` is the macro expander:
  it resolves every identifier to a local variable, a module variable, a
  macro, or a core form, and produces the small core language of
  `lang/ir.py`. Macros are hygienic by renaming: an identifier that a
  template introduces keeps the meaning it has where the macro was defined.
  The core forms (`define`, `lambda`, `if`, `set!`, the `let` family, `do`,
  `case`, `quote`, `quasiquote`, `define-syntax`, and the others) are
  bindings like any other, so a library can rename or shadow them.
  `lang/derived.py` has the transformers of the derived forms that compute
  their expansion (`guard`, `parameterize`, `define-record-type`,
  `define-values`, `let-values`, `cond-expand`, `case-lambda`).
- `ocotillo/lang/emit.py` compiles core forms to a Python syntax tree,
  which is compiled directly. The same tree, written out as Python source, is
  what the build cache stores. A procedure is a `def` whose body is
  statements, so the Python reads like what a person would write:

  ```scheme
  (define (sum-to n)
    (let loop ((i 0) (acc 0))
      (if (= i n) acc (loop (+ i 1) (+ acc i)))))
  ```

  ```python
  def sum__to(n):
      i = 0
      acc = 0
      while True:
          if i == n:
              return acc
          i, acc = (i + 1, acc + i)
  ```

  Code compiled from a Scheme file keeps the file's name and line numbers.
  A traceback through a loaded file or a source library shows the Scheme
  line of each call, and Python's debuggers and profilers see the same. A
  library loaded from the build cache is located in its generated Python.
- `ocotillo/lang/module.py` drives the steps for a module, and has
  `import`, library exports, `load`, and compiling a file.

A Scheme module is a Python module. Its variables are the module's globals
under the [names Python can have](#names-in-python), its macros are in its
`_macro_` namespace, and a library lists what it exports in
`__scheme_exports__` and `__scheme_macros__`. A module starts with two
bindings, `import` and `define-library`. Everything else is imported. Python
names are used through imports, or as `module..name` where the module has
the [dot syntax](#the-dot-syntax), as in `(operator..contains d key)`.

`ocotillo/runtime/control_runtime.py` is the runtime that compiled
procedures use: the tail-call trampoline, escape continuations,
`dynamic-wind`, the exception-handler stack, multiple values, and parameter
objects.

`ocotillo/runtime/base_runtime.py` implements the `(scheme base)` numeric
tower, `eqv?`/`equal?`, and the R7RS list procedures. `runtime/pairs.py` has
the `Pair` type, the fundamental list procedures, and the vectors, which are
Python lists. `runtime/ports.py` has the port procedures,
`runtime/bytevectors.py` the bytevector procedures, `runtime/records.py` the
record types, and `runtime/features.py` the `features`/`cond-expand` feature
list. `runtime/symbols.py` defines the `Symbol` type and `runtime/printer.py`
the `write`/`display` notation.

`ocotillo/scheme/scheme_base.sld` is the `(scheme base)` library. It
exports the core syntax, defines the derived syntax (`and`, `or`, `cond`,
`when`, `unless` with `syntax-rules`), and binds the base procedures to the
runtime.

`ocotillo/scheme/scheme_python.sld` is the explicit `(scheme python)`
interop library. It owns conversion helpers for Python-native dictionaries,
tuples, Python lists, and runtime attribute access, and exports the
[dot syntax](#the-dot-syntax). It is not a Python prelude and it does not
re-export SRFI libraries.

### Names in Python

A Scheme variable is a Python variable, so each name has a Python spelling
(`ocotillo/names.py`):

| Scheme | Python | |
| --- | --- | --- |
| `x`, `double_sided`, `__file__` | the same | A Python name is itself. |
| `count-down` | `count__down` | A hyphen between letters or digits is two underscores. |
| `null?` | `null_Zq_` | Any other character is a word between `_Z` and `_`. |
| `set-car!` | `set__car_Zbang_` | |
| `list->vector` | `list_Zto_vector` | |
| `*` | `_Zstar_` | |
| `a,b` | `a_Zx2c_b` | A character with no word is its code point. |
| `point.x` | `point_Zdot_x` | |
| `if` | `_Z_kw_if` | A Python keyword gets a prefix. |

No two names have one spelling. A name written with a spelling in it, such
as `count__down` or `null_Zq_`, is still its own identifier and symbol: its
underscores are spelled out (`count_Zu__Zu_down`). The compiler's own names
start with `_Z_`, which no Scheme name's spelling does.

`ocotillo.names.munge` gives the Python name of a Scheme name, and
`demunge` the Scheme name of a Python one.

## Imports

`.sld` and `.scm` files are read as Scheme source automatically. The base
language, SRFIs, and optional libraries must be imported explicitly:

```scheme
(import (scheme base))
(import (srfi 1))
(import (srfi 18))
(import (srfi 27))
(import (srfi 28))
(import (srfi 64))
(import (srfi 69))
(import (srfi 128))
(import (srfi 132))
(import (srfi 151))
(import (srfi 160 f32))
(import (srfi 170))
(import (srfi 177))
(import (srfi 180))
(import (srfi 192))
(import (scheme write))
(import (scheme inexact))
(import (scheme read))
(import (scheme file))
(import (scheme load))
(import (scheme eval))
(import (scheme r5rs))
(import (net fetch))
(import (concurrency futures))
(import (scheme repl))
(import (scheme char))
(import (scheme cxr))
(import (scheme python))
```

`import` also supports R7RS-style import sets for Scheme libraries and
Python modules:

```scheme
(import (only (srfi 64) test-begin test-end test-equal))
(import (rename (srfi 177) (call/kw call-with-keywords)))
(import (prefix json json-))
```

With a Python module, `only` looks up each requested attribute by name. For
example, `(import (only builtins __import__))` binds `__import__` in the
caller. Importing a whole Python module uses its public names.

Scheme libraries declare their public surface with R7RS-shaped
`(define-library ...)` and `(export ...)` forms. The import layer installs both
value exports and macro exports into the caller, so SRFI macros live with their
SRFI modules.

Bare names shared by a bundled Scheme procedure and a Python builtin require
a binding. For example, `filter` raises an unbound-identifier error until it
is imported or defined. Use `builtins..filter` to access Python's iterator,
in a module that has the dot syntax.

### The dot syntax

An identifier with a dot in it is an identifier like any other, as R7RS has
it: `(define point.x 1)` defines a variable, and `.x`, `a..b` and `a...` are
names too.

`(scheme python)` exports `dot-syntax`. A program or library that imports it
writes Python access with dots:

```scheme
(import (scheme base) (scheme python))

port.name             ; the attribute `name` of `port`
(.upper "abc")        ; the method `upper` of "abc"
(math..floor 3.5)     ; the name `floor` in the module `math`
math..floor.__name__  ; an attribute of it
```

`(import (only (scheme python) dot-syntax))` brings the syntax alone, and
`(import (except (scheme python) dot-syntax))` brings the library without it.

- It belongs to the module that imports it. A library with the dot syntax
  can be used from one without, and the other way round. A macro's template
  keeps the meaning it has in the library that wrote it.
- Only a name with one of those shapes reaches into Python. `a...` is still a
  variable. A name that does can't also be a variable there, so
  `(define a.b 1)` sets the attribute `b` of `a`.
- A quoted name is the same symbol either way: `'a.b` is
  `(string->symbol "a.b")`.
- `eval` reads its expression with the syntax when the environment has the
  binding, as with `(environment '(scheme base) '(scheme python))`.
- In a `syntax-rules` template, only what comes before the first dot is an
  identifier. With a pattern variable `object`, `object.name` is the
  attribute `name` of what `object` matched.

This is an extension, and R7RS programs don't see it. R7RS has no form that
changes how identifiers are read, so `dot-syntax` isn't a macro a library
could write. It is a binding the compiler looks for, like `else`.

Supported library clauses are `export`, `import`, `begin`, `include`,
`include-ci`, `include-library-declarations`, and `cond-expand`. `include`
splices source forms from files relative to the containing `.sld` or `.scm`
file before compilation. This is source composition, not module import; use
`import` when you want another compiled library/module. `include-ci` folds
identifier case (not strings or characters) in the included forms.

`include`, `include-ci`, and `cond-expand` also work in programs, at top level
and in bodies. Feature requirements can test feature identifiers from
`(features)` (`r7rs`, `ratios`, `full-unicode`, `ocotillo`, `python`, `srfi-1`,
the OS and CPU, ...), `(library (srfi 1))`, and `and`/`or`/`not`.

`(scheme load)` lets a program compute a filename at runtime and evaluate
the Scheme source in that file.

```scheme
(import (scheme base) (scheme load))
(define level "forest")
(load (string-append "levels/" level ".scm"))
```

`load` reads UTF-8 source and evaluates each form in order. Relative filenames
resolve from the process working directory. Definitions and macros are
available in the importing program, library, or REPL after the load.
To select a different top-level environment, pass a specifier obtained there
from `(interaction-environment)` in `(scheme repl)` as the second argument.

`(scheme eval)` evaluates an expression or definition held as data.

```scheme
(import (scheme base) (scheme eval) (scheme repl))
(eval '(* 6 7) (environment '(scheme base)))                ; 42
(eval '(define answer 42) (interaction-environment))        ; defines answer here
```

`(environment import-set ...)` makes a new environment each time, holding
only what the import sets name. Definitions evaluated in one stay in it, and
it's released once nothing uses it. `(interaction-environment)` is the
importing program, library or REPL. The expression is compiled the way source
text is, so it can be anything a program can write, and the datum has to be
one the reader can produce. Other objects inside it, such as records and
closures, generally fail to compile.

`(scheme r5rs)` exports the R5RS names, including `exact->inexact` and
`inexact->exact`, `eval`, `load`, `interaction-environment`,
`(scheme-report-environment 5)` and `(null-environment 5)`. The last two make
a new environment each time: the first has the `(scheme r5rs)` bindings and
the second only the syntax. `transcript-on` and `transcript-off` aren't
provided.

## SRFIs

Currently implemented:

`(srfi 1)` provides the full SRFI-1 list library (`any`, `every`, `find`,
`fold-right`, `reduce`, `partition`, `delete-duplicates`, the `lset-*` set
operations, and the rest) on top of the base `Pair` runtime, backed by
`ocotillo/runtime/srfi1_runtime.py`. The procedures it shares with
`(scheme base)` and `(scheme cxr)` are re-exported from there. The
linear-update `!` procedures are the same as their pure versions, which SRFI-1
permits.

`(srfi 18)` provides multithreading support: threads, mutexes, condition
variables, time objects, exception handlers, and SRFI-18 exception predicates.
The public API is Scheme source, backed by
`ocotillo/runtime/srfi18_runtime.py` because OS threads and synchronization
primitives must use CPython runtime facilities. Forced termination of another
already-running thread raises an explicit `NotImplementedError`; CPython cannot
safely kill arbitrary running threads.

`(srfi 27)` supplies random integers, reals and independent random sources.
For a repeatable game or simulation, make a source with `make-random-source`,
seed it with `random-source-pseudo-randomize!`, and draw from the procedure
returned by `random-source-make-integers`. Save and restore the sequence with
`random-source-state-ref` and `random-source-state-set!`.

`(srfi 28)` provides `format`. `~a` displays and `~s` writes, in Scheme
notation.

`(srfi 64)` provides the test runner API and test macros such as `test-group`,
`test-equal`, and `test-error`. Its macros are written with `syntax-rules`.
The body of a `test-group` is a procedure's, as SRFI 64 gives it: its
definitions are the group's own and come before its expressions, and the
group ends however its body is left. Between `test-begin` and `test-end` at
the top level, definitions and tests can alternate.

`(srfi 69)` provides basic hash tables backed by Python dictionaries. Use it
for Scheme-level mutable maps instead of direct Python `.get`/`.update` calls.

`(srfi 128)` supplies comparators, including the comparators exported by the
numeric vector libraries. It bundles John Cowan's MIT-licensed Scheme
implementation. [Upstream source](https://github.com/scheme-requests-for-implementation/srfi-128/tree/3ec333638e787d75a16de83fcf9645c998e4d976/comparators)

`(srfi 132)` provides the full sort library: `list-sort`, `vector-sort`,
`vector-sort!`, merging, neighbor-duplicate deletion, median finding, and
selection. Sorting is backed by Python's Timsort through
`ocotillo/runtime/srfi132_runtime.py`; Timsort is stable, so every sort is
stable and the `stable` variants are aliases. Note SRFI-132's argument order:
the comparator comes first, except for `vector-sort!` and `vector-stable-sort!`,
which take the vector first.

`(srfi 151)` operates on arbitrary-width exact integers. For example,
`(bit-field #x1234 4 12)` extracts `#x23` and `(bit-count -1)` returns zero.

SRFI 160 provides packed numeric vectors. Import `(srfi 160 base)` for basic
operations across all twelve types, or import a type-specific library such as
`(srfi 160 s16)` for mapping, folding and slicing. The tags are `s8`, `u8`,
`s16`, `u16`, `s32`, `u32`, `s64`, `u64`, `f32`, `f64`, `c64` and `c128`.
A `u8vector` is a Scheme bytevector. Numeric vector literals work in source,
the REPL and `read`.

```scheme
(import (scheme base) (srfi 160 s16))
(s16vector->list (s16vector-map (lambda (x) (* 2 x)) #s16(-3 0 7)))
;; => (-6 0 14)
```

`(srfi 170)` exposes POSIX operations including `directory-files`, `file-info`,
temporary files, clocks, and user and group lookup. In the browser,
`(directory-files "/tmp")` lists files in the REPL's virtual filesystem.
Host facilities depend on the platform. Use `guard` with `posix-error?` and
`posix-error-name` to handle errors such as `ENOENT` and `ENOSYS`.

`(srfi 177)` provides keyword-call syntax: `call/kw`, `lambda/kw`, and
`define/kw`. They are core forms, since they compile to Python
keyword-argument calls and keyword-only parameters, which Scheme has no
spelling for. A keyword that a `syntax-rules`
template writes is the name as written, in a call and in `lambda/kw` and
`define/kw` formals. Inside such a procedure the written name is a parameter,
so an expression the macro's caller supplies can't reach an outer variable of
that name. `define/kw` is a definition like `define`: at the top level it
defines a global, and in a body a variable of that body. The body of a
`lambda/kw` or `define/kw` procedure is a Scheme body, so its definitions
are its own. A keyword can have any name, including `else`, `if` and
`class`, and reaches a Python procedure as written.

`(srfi 180)` reads and writes JSON. Objects become association lists with
symbol keys, arrays become vectors, and JSON null is the symbol `null`.
`json-read` consumes one value from a textual port or character generator.
`json-generator` and `json-fold` can process large arrays incrementally.
Object keys in the event stream are strings. Both the event stream and the
association list preserve the order of repeated keys.

```scheme
(import (scheme base) (srfi 180))
(define input (open-input-string "{\"level\":4} [true,null]"))
(cdr (assq 'level (json-read input)))  ; => 4
(json-read input)                     ; => #(#t null)
```

`json-write` validates the whole value before writing to a textual port or
character/string accumulator. Use `json-accumulator` to write a stream of
events. The input parameters `json-number-of-character-limit` and
`json-nesting-depth-limit` default to `+inf.0`.
Integers are exact. Fractional and exponent literals use finite Python floats.
`json-lines-read` reads one JSON value per line. `json-sequence-read` reads
RS-delimited RFC 7464 records and resumes at the next RS after malformed input.
[SRFI 180](https://srfi.schemers.org/srfi-180/srfi-180.html)

`(srfi 192)` saves and restores the position of a seekable port with
`port-position` and `set-port-position!`. Binary positions are byte offsets.
Text positions can be saved and restored across multibyte characters and
Scheme reader lookahead. Test for seeking with `port-has-set-port-position!?`.

`(srfi 215)` provides the Central Log Exchange. Its default callback retains
the most recent 64 messages and replays them in order when a callback is installed.

The SRFI modules are written as Scheme libraries using a single
`(define-library ...)` form. Base dependencies are declared in the library's
own `(import (scheme base))` clause; no duplicate top-level base import is
required. Runtime procedures and macro surfaces are implemented in Scheme
source and exported from the owning SRFI module. The reader, the expander,
the compiler, and the `Pair` runtime are Python.

## R7RS Status

Implemented or usable:

- Library/import surface: `define-library`, `export`, `import`, `only`,
  `except`, `rename`, `prefix`, and source-level `include`.
- Explicit base import: a `.sld` or `.scm` file is Scheme source, and
  `(import (scheme base))` opts into the base language. Base exports the names R7RS lists and no others. `car+cdr` is in
  `(srfi 1)`, and `exact->inexact` and `inexact->exact` are in
  `(scheme r5rs)`. `lambda` is imported like any other name:
  `(import (only (scheme base) lambda))` is enough to write a procedure, a
  renamed or prefixed `lambda` binds its parameters the same way, and a
  macro's `lambda` works in a module that doesn't import it. Before its
  imports a program has `import` and `define-library` and nothing else:
  after `(import (only (scheme base) +))`, `if`, `define`, `lambda`, `let`
  and `include` are unbound identifiers, and so are `-` and `not`.
- Auxiliary syntax: `else`, `=>`, `_`, `...`, `syntax-rules`, `quasiquote`,
  `unquote` and `unquote-splicing` are bindings that base exports, like
  `quote`. A module that imports `else` as `otherwise` writes `otherwise` in
  `cond`, `case` and `guard`. A module that doesn't import `else` has an
  ordinary identifier of that name, unbound until it's defined, and the same
  goes for `_` and `...`, which are then pattern variables. `'x` and `` `x ``
  are `(quote x)` and `(quasiquote x)`, so they need those two bindings. A
  template's `,` and `,@` need no import of their own. Called like a
  procedure, a keyword is a syntax error. A variable can have a keyword's
  spelling: `((lambda (=>) (cond (#t => 'ok))) #f)` returns `ok`, and the
  same goes for a parameter, a `let`, `do` or `guard` variable or an internal
  definition named `else`, `_`, `if`, `and` or `or`. A name that syntax was
  imported under is that name as data: with base imported under the prefix
  `b:`, a macro that quotes its argument gives `b:let` for `b:let` and
  `b:else` for `b:else`.
- Base's syntax under other names: every form of `(scheme base)` works when
  it's imported with a prefix, renamed, or a few names at a time.
  `(import (prefix (scheme base) b:))` followed by `(b:cond (#f 1) (#t 2))`
  gives 2, and `(import (only (scheme base) letrec lambda))` is enough to use
  `letrec`. A form's expansion names the forms it's built from by where they
  are defined, so it doesn't use the importing module's `let`, `if`, `begin`
  or `cond`, and a module that defines its own procedure called `let` or
  `cond` still gets base's `case`, `do` and `guard`. A name a form was
  imported under can be defined like any other: after
  `(b:define (b:begin . items) items)`, `(b:begin 1 2)` is `(1 2)`, and the
  same goes for `b:define-values`, `b:define-record-type`, `b:define-syntax`,
  a parameter and an internal definition.
- Names like syntax and like Python's words: any name can be a variable.
  `(define (if a b) (+ a b))` defines a procedure named `if`, at the top
  level of a module that imports base's `if` or doesn't, and the module can
  export it. The same goes for `and`, `or`, `else`, `import`, `raise`,
  `None`, `True` and `False`, and for `define-values`, `define-record-type`,
  `set!` and a macro's template. `raise` is a procedure, so it can be passed
  to `for-each` and `apply`. A parameter, a `let`, `do` or `guard` variable
  or an internal definition can be named like any form, including `define`,
  `begin`, `let` and `lambda`: `((lambda (define) (define 1 2)) list)` is
  `(1 2)`.
- Ports: ports are Python file objects. Base has the current ports
  (`current-input-port`, `current-output-port`, `current-error-port`, which are
  parameters defaulting to `sys.stdin`/`stdout`/`stderr`, so `parameterize`
  redirects output), port predicates, `close-port` and friends,
  `call-with-port`, `flush-output-port`, string ports (`open-input-string`,
  `open-output-string`, `get-output-string`), bytevector ports, `read-char`,
  `peek-char`, `read-line`, `read-string`, `char-ready?`, `write-char`,
  `write-string`, `newline`, the binary `read-u8`/`peek-u8`/`u8-ready?`/
  `read-bytevector`/`read-bytevector!`/`write-u8`/`write-bytevector`, and
  `eof-object`/`eof-object?`. `(scheme write)` provides `display`, `write`, `write-simple`, and `write-shared`,
  defaulting to the current output port. `(scheme read)` provides `read`,
  which parses one datum from a port into the same values `quote` builds
  (including `#|...|#` and `#;` comments, `|symbols|`, datum labels, and
  `#!fold-case`), leaving the rest of the port unread; read errors satisfy
  `read-error?`. It also re-exports `read-line`; as an extension,
  `(read-line "prompt> ")` writes a prompt first. `(scheme file)` provides R7RS file procedures such as
  `open-input-file`, `call-with-output-file`, `file-exists?`, and
  `delete-file`.
- Bytevectors: `bytevector`, `bytevector?`, `make-bytevector`,
  `bytevector-u8-ref`/`-set!`, `bytevector-length`, `bytevector-copy`,
  `bytevector-copy!`, `bytevector-append`, `utf8->string`, and
  `string->utf8`. Bytevectors are Python `bytearray` and print as `#u8(...)`.
- Literals: vector literals `#(1 a "s")` and bytevector literals
  `#u8(1 2 255)`, including inside quoted data and quasiquote (`` `#(a ,x) ``).
- Records: `define-record-type`, at top level or in a body. Each record type
  is a Python class with one slot per field; instances print as
  `#<point x: 1 y: 2>`. The constructor may also be `#f` (none) or a bare name
  (all fields in order).
- Multiple-value bindings: `define-values`, `let-values`, and `let*-values`,
  with fixed, dotted, and identifier formals.
- `syntax-error` (raises a `SyntaxError` at expansion time), `features`, and
  `rationalize`.
- Strings and characters: `(scheme base)` has the R7RS string and character
  procedures (`string?`, `string-append`, `substring`, `string=?` and the
  other comparisons, `string->list`, `string-map`, `char?`, `char->integer`,
  and so on). `(scheme char)` has case conversion and character classes
  (`char-upcase`, `string-downcase`, `char-alphabetic?`, `string-ci=?`,
  `digit-value`, ...). Use `#\a` for a character and `"a"` for a string.
  `write` prints characters in reader syntax and `display` emits the character.
  String constructors and `string-copy` return fresh mutable strings.
  `string-set!`, `string-copy!`, and `string-fill!` update them in place.
  String literals and native Python `str` values are immutable. Use
  `(string-copy text)` for a mutable copy and `(str text)` for a snapshot
  when calling a Python API that requires a native `str`.
- `(scheme python)` provides Python interop helpers such as `dict->hash-table`,
  `hash-table->dict`, `tuple->list`, `list->tuple`, `dict-ref`, `dict-set!`,
  `attribute-ref`, and `attribute-set!`, and the
  [dot syntax](#the-dot-syntax).
- Identifiers: a dot is a letter like any other, so `point.x`, `.x`, `a..b`
  and `a...` are variables, and can be parameters, record fields, macro
  names and exports. Python access with dots is for the modules that import
  `dot-syntax`. `...` on its own can be defined where the module doesn't
  import it. The compiler names `foo-bar` as `foo__bar` in Python, and a
  name written `foo__bar` is still its own identifier and symbol.
- Base syntax: `define`, `lambda`, `begin`, `if`, `let`, named `let`, `let*`,
  `letrec`, `letrec*`, `do`, `set!`, `and`, `or`, `when`, `unless`, `cond`,
  and `case`. `set!` on a local variable rebinds that local; internal
  `define` stays local to its body. A top-level `begin` defines globals, and
  a `begin` directly in a body splices its definitions into that body. A
  body is its definitions, then at least one expression: a definition after
  an expression, and a body that ends in a definition or has no forms, are
  syntax errors. `(begin)` with no forms is for where definitions go, at the
  top level and among a body's definitions. As an expression it's a syntax
  error, and so are `(when test)` and a `case` clause with no expression.
- Booleans: only `#f` is false. `0`, `""`, and `'()` are true, as in R7RS.
  `#true` and `#false` are `#t` and `#f`. `not`, `boolean?`, and `boolean=?`
  are in base.
- Identifiers: Python keywords such as `return`, `class`, and `in` work as
  ordinary Scheme variable names, and so do `None`, `True` and `False`.
- Proper tail calls: a call in tail position of a procedure body (including
  the last form of `if`, `begin`, `let`-family bodies, `cond`, `case`, `and`,
  `or`, `when`, `unless`, and `do`) doesn't grow the Python stack. Self, mutual,
  and higher-order tail calls all run in constant stack space.
- Control: `call/cc` and `call-with-current-continuation` (escape-only, see
  below), `dynamic-wind`, `values`, `call-with-values`, `apply`, and
  `procedure?`.
- Exceptions: `raise`, `raise-continuable`, `with-exception-handler`, `guard`,
  `error`, `error-object?`, `error-object-message`, `error-object-irritants`,
  `file-error?`, and `read-error?`. Python exceptions raised by primitives
  (for example the `TypeError` from `(car 1)`) are delivered to Scheme handlers
  and `guard` clauses like any raised object.
- Parameters: `make-parameter` and `parameterize`.
- Macro system: `define-syntax`, `syntax-rules` (with nested ellipses, a
  custom ellipsis, and `(... ...)`), `let-syntax`, `letrec-syntax`, and
  `er-macro-transformer` for a transformer written as a procedure
  `(lambda (form rename compare) ...)`. Macros are hygienic. A name that a
  template introduces means what it meant where the macro was defined, also
  where the macro's user binds the same name, and a variable that a template
  binds is never the one its user wrote. A macro reads and assigns the local
  variables of its definition site and of the arguments it's given. A
  definition that a template makes at top level under a name of its own gets
  a variable of its own. Quoted data in a template keeps its symbols as
  written (`'(tag x)` expands to the symbol `tag`, with `x` substituted).
  A `case` label is a datum whatever its name is bound to: `((close) (close))`
  matches the symbol `close` and calls the local procedure `close`. The same
  holds for a label written in a template, and for a macro argument that the
  macro quotes or uses as a label. A template's names mean what they mean
  in the module that defines the macro, and that includes syntax: a macro can
  use itself, a macro its module defines later, and base's forms, whatever
  the module that uses the macro imports or binds. A `syntax-rules` literal
  matches the same binding under any name, so a literal `else` matches an
  `else` written at the use, in another macro's template, or imported as
  `otherwise`. A name that a template hands to another macro as data is the
  name as written: `(name-of car)` in a template, with `name-of` quoting its
  argument, gives `car`. The body of `let-syntax` and `letrec-syntax` is a
  scope of its own: its definitions are local to it, also at the top level,
  and one of them hides the local macro of the same name. A use of a
  macro, made with `syntax-rules` or `er-macro-transformer`, is read as it
  expands. A definition it writes, or a `begin` of them, belongs to the
  body or `begin` the use is in, and a variable of the use that the
  expansion binds or assigns is the one in scope where the use is.
  A template's dotted tail is the rest of the list it writes, so
  `(lambda (args ... . rest) body)` takes its formals from the use, and
  `(item ... . tail)` matches a datum that isn't a list as the tail. A
  literal that names a module's variable matches that variable, written at
  the use or in a template. A local variable of the literal's name is
  another binding and doesn't match. It does match a local macro's literal
  when the macro was defined in the variable's scope.
- Data basics: booleans, quoted/quasiquoted Scheme lists, mutable pairs, core
  selectors/mutators, and mutable vectors. `(scheme base)` has the two-level
  accessors (`cadr`, `cddr`, ...); `(scheme cxr)` has the three- and
  four-level ones (`caddr`, `cadddr`, ...). Quoted data keeps string literals
  as strings, so `'("x" y)` is a list of a string and a symbol.
- Symbols: a distinct, interned `Symbol` type (a `str` subclass, for Python
  interop) with `symbol?`, `symbol->string`, `string->symbol`, and `symbol=?`.
  `string?` is false for symbols and `equal?` doesn't conflate them with
  strings.
- Equivalence: R7RS `eq?`, `eqv?` (exactness-aware for numbers), and
  `equal?` (structural over pairs, vectors, and strings). `case` uses `eqv?`.
- Numbers: exact integers and rationals (`fractions.Fraction`, reader syntax
  `1/2`), exact rectangular complex numbers such as `1/2+3/4i`, inexact floats and complex numbers, `+inf.0`/`-inf.0`/`+nan.0`, and
  `#x`/`#b`/`#o`/`#e`/`#i` prefixes. `/` of exact numbers stays exact.
  Arithmetic and comparisons are variadic. Base has the R7RS numeric
  procedures (`exact`, `inexact`, `quotient`, `floor/`, `exact-integer-sqrt`,
  `number->string`, `string->number`, and the rest); `(scheme inexact)` has
  `sqrt`, `exp`, `log`, the trigonometric functions, `nan?`, `infinite?`, and
  `finite?`. Exact integers have no digit limit: importing the runtime lifts
  CPython's 4300-digit limit on converting integers to and from strings, for
  the whole process.
- `(scheme complex)` exports `make-rectangular`, `make-polar`, `real-part`,
  `imag-part`, `magnitude`, and `angle`.
- `(scheme case-lambda)` selects the first clause accepting the supplied argument
  count and supports fixed, dotted, and rest-only formals.
- `(scheme process-context)` exposes the host process argument list and environment.
  `exit` runs outstanding `dynamic-wind` cleanup. `emergency-exit` exits immediately.
- `(scheme time)` uses monotonic nanoseconds for jiffies. `current-second` reads
  the host TAI clock when available and otherwise approximates TAI with Unix
  time plus 37 seconds. The fallback offset needs updating after a leap second.
- `(scheme lazy)` exports `delay`, `delay-force`, `force`, `promise?`, and
  `make-promise`. Forcing memoizes the result and follows `delay-force` chains
  iteratively.
- A list procedure given a non-list says so (`length` of a Python list
  suggests `vector-length`), rather than reporting a dotted tail.
- Lists: `map` and `for-each` (over several lists), `memq`/`memv`/`member`,
  `assq`/`assv`/`assoc`, `list?`, `make-list`, `list-tail`, `list-set!`,
  `list-copy`, `vector-map`, and `vector-for-each`.
- Printing: `write`, `display`, and the REPL use Scheme notation (`#t`,
  `"str"`, `1/2`, `#(1 2)`, `(a . b)`).
- Rest parameters: dotted and variadic `define`/`lambda` forms bind Scheme
  `Pair` lists, not Python tuples.
- Bundled SRFIs include 1, 18, 27, 28, 64, 69, 128, 132, 151, 160, 170,
  177, 180, 192 and 215.

Partial or intentionally explicit errors:

- Numeric procedures stay generic over Python operators, so `(+ "a" "b")`
  concatenates and `=` compares any two values with `==` instead of raising
  for non-numbers.
- SRFI-18 maps to CPython threads. Joining, sleeping, mutexes, condition
  variables, timeouts, and thread-local specific fields are implemented; safe
  forced termination of another live running thread is not available on CPython
  and fails explicitly.
- `peek-char` and `peek-u8` keep the peeked item in a per-port buffer that the
  Scheme reading procedures consume first. Reading the same port through
  Python methods directly skips that buffer.
- `call/cc` is escape-only. A continuation works while its `call/cc` is still
  running (early exit, breaking out of loops, non-local return). Invoking it
  after that `call/cc` has returned, or from another thread, raises
  `ContinuationError`. Generators and coroutines built on re-entering
  continuations aren't supported.
- The procedure passed to `call/cc` isn't called in tail position, because the
  frame that catches the escape has to stay live.
- Non-tail recursion still uses the Python stack. Importing the runtime
  raises Python's recursion limit to 100,000. A procedure that makes no tail
  calls uses one Python frame per call, so it can recurse about 95,000 calls
  deep; one that also makes tail calls uses two frames per call, so about
  half that.
- Tail calls that pass Python keyword arguments (for example through SRFI-177
  `call/kw`) run as ordinary Python calls.
- Definitions shadow macros, as in R7RS. A top-level `define` of a name bound
  to a macro removes the macro from that module (and the module exports the
  procedure), and a parameter or local variable named like a macro is an
  ordinary variable in its scope.
- Performance: naive `(fib 22)` takes about 1.2 ms, the same as the function
  written in Python, since it compiles to that function. The compiler emits
  plain Python where it can (see `ocotillo/lang/emit.py`):
  - A procedure is a `def`, named for the variable it's defined as. Its
    body is statements: `if` is an `if` statement that returns from each
    branch, `let` and internal `define` assign local variables, and `set!`
    is an assignment, with `nonlocal` where a closure assigns a variable of
    the procedure around it. Where Python needs an expression, as in an
    argument, `if` is a conditional expression and `let` binds with `:=`. A
    `lambda` there is a `def` just before the statement, named `lambda_`.
    A documentation string is the `def`'s docstring.
  - `+`, `-`, and `*` with two or more arguments (and `(- x)`) are Python
    operators, as are `=`, `<`, `>`, `<=`, and `>=` with two arguments, or
    more when every argument is a variable or number. `vector-ref` and
    `vector-set!` are Python indexing. None of this applies once the name is
    rebound. Inline vector access skips the vector type check, so
    it also indexes other Python sequences and accepts negative indices;
    passing `vector-ref` as a value gets the checked procedure.
  - A `syntax-rules` template that names one of those procedures compiles
    the same way wherever the macro is used, including a module that binds
    the name to something else, so a macro such as
    `(define-syntax slot (syntax-rules () ((_ v) (vector-ref v 3))))` costs
    what `(vector-ref v 3)` does. Each expansion asks what the name means in
    the macro's own module at that moment, as a call written there would.
  - A quoted symbol is interned once per module. It's a module global,
    such as `_Z_symbol_done` for `'done`, assigned before the first
    top-level form that uses it. The runtime procedures that compiled code
    calls, characters and non-integer numbers are globals of the same kind.
  - `case` compares its key with each label in place: a symbol or boolean
    with `is`, a number with `==` when the key has the label's Python class,
    and anything else with `eqv?`.
  - A procedure whose body makes no tail calls is the bare `def`. One that
    makes them has a decorator, which runs the calls it returns.
  - A tail call to a Python callable bound by a Scheme `import` (such as
    `cons` or `car`), or written as `module..name`, is a direct call. A
    Python callable can't continue a chain of Scheme tail calls, so this
    keeps tail calls proper. Bare Python builtins
    still go through the trampoline, since a later Scheme definition may
    replace them.
  - A tail call to a procedure that makes no tail calls of its own is a
    direct call too, when the procedure was imported or defined by an
    earlier top-level form of the same source. It returns to its caller, so
    it can't continue a chain either. The choice is made when the caller is
    compiled: assigning the callee later, with `set!`, to a procedure that
    tail-calls the caller back leaves that pair calling each other on the
    Python stack.
  - A named `let` that only calls its tag from its own tail positions is
    a `while` loop, as `do` is: an iteration assigns the loop variables and
    makes no call. When a closure captures a variable bound in the loop,
    each iteration is a call instead, so that every closure gets the
    variables of its own iteration. A tag used any other way (as a value,
    in a nested `lambda`, or in a call that isn't a tail call) makes a
    procedure.
  - `max`, `list`, `map` and the other library names that are also Python
    builtins are plain references once the module has imported them. A use
    before the import is still checked when it runs, so an unbound one
    raises instead of reaching Python's builtin.
- SRFI-18 `raise` keeps SRFI-18's behavior of returning the handler's value,
  but it shares the handler stack with `(scheme base)`, so either library's
  handlers see the other's raises.
