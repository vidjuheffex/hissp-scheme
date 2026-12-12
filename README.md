<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="web/logo-dark.png">
    <img src="web/logo.png" alt="Ocotillo" width="224">
  </picture>
</h1>

<p align="center">
  An R7RS Scheme that compiles to Python.
  <a href="https://vidjuheffex.github.io/ocotillo/">Try it in your browser.</a>
  <a href="https://vidjuheffex.github.io/ocotillo/docs/">Documentation.</a>
</p>

## What it is

Ocotillo is a Scheme for the Python runtime. It has declarations for all
sixteen R7RS-small libraries, hygienic macros, tail-call optimization, and
partial R7RS-large support. A Scheme library is a Python module, so Scheme
imports Python packages and Python imports Scheme libraries directly.

## How it works

Ocotillo reads one top-level form at a time, expands its macros, and compiles
the result to Python. A procedure becomes a `def` and a loop becomes a
`while`, so this Scheme

```scheme
(define (sum-to n)
  (let loop ((i 0) (acc 0))
    (if (= i n) acc (loop (+ i 1) (+ acc i)))))
```

compiles to this Python:

```python
def sum__to(n):
    i = 0
    acc = 0
    while True:
        if i == n:
            return acc
        i, acc = (i + 1, acc + i)
```

The reader, expander, compiler and runtime are Python. The libraries are
Scheme source. Each is compiled the first time a program imports it and
cached. Tracebacks, debuggers and profilers show the Scheme file and line
of a program, and the generated Python of a library loaded from the cache.

## Install

Ocotillo needs Python 3.12 to 3.14.

```sh
pip install ocotillo-scheme
ocotillo                  # start the REPL
ocotillo hello.scm        # run a program
```

The distribution is named `ocotillo-scheme`, and the package and the command
are `ocotillo`. `uvx ocotillo-scheme` runs the command without installing it.
The `ocotillo` distribution on PyPI is another project with a package of the
same name, so the two can't share an environment.

A program imports the libraries in the `.sld` files beside it, and nothing
has to be built first. [The command and the REPL](docs/repl.md) covers
projects, where libraries are looked for, and where they're compiled to.

## Editor support

Start the experimental language server with `ocotillo lsp`. It uses
Ocotillo's own reader, expander and binding identities to provide hover,
definitions, references, completion, signature help and diagnostics for
Scheme, including source-visible Python APIs. See the
[language server guide](docs/lsp.md) for Emacs/Eglot setup and limitations.

## Using Python

Import `(scheme python)` to reach into Python with dots:

```scheme
(import (scheme base) (scheme python))

(.upper "abc")                          ; a method            => "ABC"
(math..floor 3.5)                       ; a name in a module  => 3
(define level (pathlib..Path "levels/forest.scm"))
level.suffix                            ; an attribute        => ".scm"
```

The dot syntax applies only in the program or library that imports it.
Elsewhere `point.x` is an ordinary identifier, as in R7RS.

A Python module also imports like a Scheme library:

```scheme
(import (only os.path basename)
        (prefix json json-))

(basename "levels/forest.scm")          ; => "forest.scm"
(json-dumps (make-dict "level" 4))      ; => "{\"level\": 4}"
```

In the other direction, Python imports a Scheme library by name once it has
imported `ocotillo`:

```python
import ocotillo
import shapes  # compiles src/shapes.sld the first time

shapes.area(3, 4)  # => 12
```

The project's `pyproject.toml` says where its libraries are:

```toml
[tool.ocotillo]
library-path = ["src"]
```

A Scheme name that Python can't write gets a Python spelling: `count-down` is
`count__down` and `null?` is `null_Zq_`.
[Scheme and Python](docs/python.md) has the full rules, the conversion
helpers for Python lists, tuples and dictionaries, and keyword arguments.

## Using Akku packages

Programs and the REPL import the R7RS libraries that
[Akku](https://akkuscm.org) installs. From an Akku project:

```sh
akku install '(srfi 8)'
ocotillo
```

```scheme
(import (srfi 8))
(receive (a b) (values 19 23) (+ a b))  ; => 42
```

Ocotillo finds the project through `AKKU_ENV` or the nearest `.akku/lib`
in or above the program's directory, or the working directory for the REPL.
`--library-path DIR` and `R7RS_PATH` add other directories. Libraries need
R7RS source and imports Ocotillo supports; [semantic gaps](docs/r7rs.md) can
still require changes. R6RS libraries and FFI extensions need a port.

The browser REPL installs Akku packages with
`(install-scheme-package '(srfi 8))`. [The REPL](docs/repl.md#akku-packages)
has the details.

## R7RS-large progress

The table tracks library names selected by the published [Red Edition](https://small.r7rs.org/wiki/RedEdition/)
and [Tangerine Edition](https://github.com/johnwcowan/r7rs-work/blob/master/TangerineEdition.md)
ballots, using the [Scheme portability guide](https://docs.scheme.org/guide/r7rs-portable/)
as a cross-reference. R7RS-large is still under development; these are
edition-level compatibility targets, not a claim of conformance to a final
R7RS-large report. See [R7RS status](docs/r7rs.md) for implementation limitations.

| Edition | Available / partial | Not yet implemented |
| --- | --- | --- |
| Red libraries | ✓ `(scheme box)`, `(scheme charset)`, `(scheme comparator)`, `(scheme list)`, `(scheme list-queue)`, `(scheme sort)`, `(scheme text)`, `(scheme generator)` (Tangerine/SRFI 158), ordinary `(scheme vector)` | `(scheme ephemeron)`, `(scheme hash-table)`, `(scheme ideque)`, `(scheme ilist)`, `(scheme lseq)`, `(scheme rlist)`, `(scheme set)`, `(scheme stream)` |
| Tangerine libraries | ✓ `(scheme bitwise)`, `(scheme bytevector)`, `(scheme division)`, `(scheme generator)` (SRFI 158), and all 13 typed numeric-vector libraries: `(scheme vector base)` plus `(scheme vector TAG)` for `s8/u8/s16/u16/s32/u32/s64/u64/f32/f64/c64/c128` | `(scheme fixnum)`, `(scheme flonum)`, `(scheme mapping)`, `(scheme mapping hash)`, `(scheme regex)`, `(scheme show)` |
| Yellow features | ◐ Partial support: `identifier-syntax`, syntax parameters, base `cond`, and multiple-values foundations | `syntax-case`, generalized `cond`, `receive`, `rec`, `cut`/`cute`, higher-order `define`, splicing binding forms, identifier aliases/properties, and the complete multiple-values feature set |

Tangerine replaces the Red generator specification with SRFI 158; it does
not add another library name. Its string-library ballot did not reach a
final result. SRFI 152 is available as `(srfi 152)`, not as an adopted
`(scheme string)` facade. SRFI 159, the Tangerine formatting selection,
was withdrawn in favor of SRFI 166; neither formatting interface is
implemented under `(scheme show)` yet.

For ordinary Scheme vectors, `(scheme vector)` is distinct from the thirteen
specialized numeric-vector libraries.

## Compared with Calysto Scheme

[Calysto Scheme](https://github.com/Calysto/calysto_scheme) also runs Scheme
on Python and uses Python's libraries. Calysto is an interpreter written for
Python, and Ocotillo compiles each program to Python.

| Design | Calysto Scheme | Ocotillo |
| --- | --- | --- |
| Foundation | Continuation-based evaluator | Python code generation |
| Language | Extended Scheme dialect | Portable, standards-oriented Scheme |
| Packages | Python | Python and Scheme |
| Execution | Register machine with a JIT | Ahead-of-time compilation and a runtime library |

| Feature | Calysto Scheme | Ocotillo |
| --- | --- | --- |
| R7RS as a design goal | Not stated | Yes |
| Hygienic macros | No | Yes |
| Standard `syntax-rules` | No, a pattern language of its own | Yes |
| R7RS libraries | No | All R7RS-small declarations |
| Akku packages | No | Yes |
| SRFIs | None documented | Twenty-five bundled families, with partial support; others from Akku |
| Compiled user modules | In memory, by its JIT | Yes, as Python modules |
| Python interoperability | Yes | Yes, and Python imports Scheme libraries |
| Proper tail calls | Yes | Tail-call optimization with [known gaps](docs/r7rs.md#partial-or-intentionally-explicit-errors) |
| First-class continuations | Yes, re-entrant | Escape-only |
| Backtracking with `choose` and `fail` | Yes | No |
| Jupyter kernel | Yes | No |
| REPL in the browser | Through a hosted Jupyter server | Yes |

The Calysto column describes version 2.1.9, from its documentation and from
running it. Calysto is the one for re-entrant continuations, backtracking,
and notebooks. Ocotillo is the one for R7RS programs and libraries, and for
Scheme that Python imports as modules.

The [benchmarks](docs/benchmarks.md) time fourteen small programs. As a
geometric mean they take 4 times as long in Ocotillo as written by hand in
Python, and 79 times as long in Calysto. Calysto's JIT is about as fast as
Python on the procedures it compiles, and Calysto is faster than Ocotillo on
two of the fourteen. The procedures its JIT doesn't compile make ten of them
from a hundred to over a thousand times slower than Python.

## More

- [Scheme and Python](docs/python.md): imports, the dot syntax, names, and embedding
- [The command and the REPL](docs/repl.md): running programs, projects and the library cache, and the native and browser REPLs
- [Libraries](docs/libraries.md): imports, `load`, `eval`, and library resolution
- [API reference](https://vidjuheffex.github.io/ocotillo/docs/reference/): exports, implementation notes and examples
- [Scheme Fetch](docs/fetch.md): HTTP requests and futures
- [R7RS status](docs/r7rs.md): what is implemented and where it differs, such as escape-only `call/cc`
- [Internals](docs/internals.md): the compiler pipeline, the Python it emits, and the repository layout
- [Benchmarks](docs/benchmarks.md): timings against hand-written Python and Calysto Scheme
- [Development](docs/development.md): tests, releases, and building the browser REPL
- [Changelog](CHANGELOG.md)

## License

Ocotillo's original code is released under the [MIT License](LICENSE).
Third-party material retains its existing licenses:

- John Cowan's MIT-licensed SRFI 128 implementation retains its source notices.
- The bundled Chibi test suite and Scribble sources retain their BSD license
  notices in [tests/chibi/COPYING](tests/chibi/COPYING) and
  [web/doc_sources/chibi/COPYING](web/doc_sources/chibi/COPYING).
- The pinned R7RS report retains its own attribution and adaptation permission,
  described in [web/doc_sources/README.md](web/doc_sources/README.md).

Previously released versions retain their original license terms.
