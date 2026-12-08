<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="web/logo-dark.png">
    <img src="web/logo.png" alt="Ocotillo" width="224">
  </picture>
</h1>

<p align="center">
  An R7RS Scheme that compiles to Python.
  <a href="https://vidjuheffex.github.io/ocotillo/">Try it in your browser.</a>
</p>

## What it is

Ocotillo is a Scheme for the Python runtime. It has the R7RS-small libraries,
hygienic macros, proper tail calls, and fifteen bundled SRFIs. A Scheme
library is a Python module, so Scheme imports Python packages and Python
imports Scheme libraries directly.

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
Scheme source, compiled once and cached. Tracebacks, debuggers and profilers
show the Scheme file and line.

## Install

Ocotillo installs from a release tag on GitHub and needs Python 3.12 to 3.14.
The distribution is named `ocotillo-scheme` and the package is `ocotillo`.
In a `uv` project:

```toml
[project]
dependencies = ["ocotillo-scheme"]

[tool.uv.sources]
ocotillo-scheme = { git = "https://github.com/vidjuheffex/ocotillo", tag = "v0.1.0" }
```

`uv run scheme-repl` starts the REPL.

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

In the other direction, compile a Scheme file and import it from Python:

```python
import ocotillo
from ocotillo.build import build_core_libraries

build_core_libraries()  # compiles the bundled libraries, cached after the first run
ocotillo.transpile_scheme_file("shapes.sld", output_dir="build")

import shapes

shapes.area(3, 4)  # => 12
```

A Scheme name that Python can't write gets a Python spelling: `count-down` is
`count__down` and `null?` is `null_Zq_`.
[Scheme and Python](docs/python.md) has the full rules, the conversion
helpers for Python lists, tuples and dictionaries, and keyword arguments.

## Using Akku packages

The REPL imports the R7RS libraries that [Akku](https://akkuscm.org) installs.
From an Akku project:

```sh
akku install '(srfi 8)'
scheme-repl
```

```scheme
(import (srfi 8))
(receive (a b) (values 19 23) (+ a b))  ; => 42
```

The REPL finds the project through `AKKU_ENV` or the nearest `.akku/lib`
in or above the working directory. `--library-path DIR` and `R7RS_PATH` add other
directories. A library works when its source is R7RS and it imports only
libraries Ocotillo has. R6RS libraries and FFI extensions need a port.

The browser REPL installs Akku packages with
`(install-scheme-package '(srfi 8))`. [The REPL](docs/repl.md#akku-packages)
has the details.

## More

- [Scheme and Python](docs/python.md): imports, the dot syntax, names, and embedding
- [The REPL](docs/repl.md): the native and browser REPLs and their package installers
- [Libraries](docs/libraries.md): imports, `load`, `eval`, and each bundled SRFI
- [Scheme Fetch](docs/fetch.md): HTTP requests and futures
- [R7RS status](docs/r7rs.md): what is implemented and where it differs, such as escape-only `call/cc`
- [Internals](docs/internals.md): the compiler pipeline, the Python it emits, and the repository layout
- [Development](docs/development.md): tests, releases, and building the browser REPL
- [Changelog](CHANGELOG.md)
