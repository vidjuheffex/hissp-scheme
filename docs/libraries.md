# Libraries

Ocotillo supports standard Scheme libraries, SRFIs, its own extensions,
and external libraries:

- **R7RS-small:** all sixteen library declarations are present.
- **R7RS-large edition libraries:** twenty-five names selected by the published
  Red and Tangerine ballots are available: `(scheme
  list)`, `(scheme comparator)`, `(scheme sort)`, `(scheme bitwise)`, `(scheme
  box)`, `(scheme division)`, `(scheme generator)`, `(scheme list-queue)`,
  `(scheme bytevector)`, `(scheme vector)`, `(scheme charset)`, `(scheme text)`, and the thirteen individual
  `(scheme vector base/s8/u8/s16/u16/s32/u32/s64/u64/f32/f64/c64/c128)` names.
  The generator facade re-exports SRFI 158; the list-queue implementation
  follows SRFI 117 over mutable pairs; the bytevector facade extends the
  canonical base bytearray procedures with R6RS numeric/encoding operations
  and R7RS-small `bytevector-copy!` order. The box and division interfaces
  implement SRFI 111 and 141; other facades re-export SRFI 1, 14, 128, 132, 151,
  133, 135, and 160. Ordinary vectors hold arbitrary Scheme values; typed numeric
  vectors have separate libraries and storage. `(scheme division)` covers
  exact integers and finite inexact integral floats. Other adopted targets
  are not yet implemented at their standard library names.
- **Other bundled SRFIs:** available under their declared `(srfi ...)` names,
  with some partial implementations; bundling does not imply WG2 adoption.
- **Ocotillo extensions:** `(scheme python)`, `(ocotillo keywords)`,
  `(net fetch)`, and `(concurrency futures)` are not standard libraries. Python module imports
  and bidirectional interoperability are described in [Scheme and Python](python.md).
- **External libraries:** [Akku packages](repl.md#akku-packages) and libraries
  on the search path are separate from the bundled inventory; compatibility
  depends on their source and dependencies.

`(ocotillo keywords)` extends the withdrawn SRFI 177 with the first-class
`apply/kw` procedure for dynamic keyword application. The three SRFI 177
forms and `apply/kw` are also re-exported by `(scheme python)`.

The twenty-five bundled SRFI families expose 46 import names: SRFI 275
has five (URI, IRI, path, normalization and utilities), and SRFI 135 has
its alternative `(srfi 135 texts)` name, SRFI 160 has
thirteen and SRFI 211 has five, with no
aggregate `(srfi 160)` or `(srfi 211)` library. `(scheme vector)` re-exports
ordinary-vector SRFI 133, not an aggregate of the thirteen SRFI-160 numeric
facades.

See the [API reference](https://vidjuheffex.github.io/ocotillo/docs/reference/) for individual libraries, signatures,
examples and implementation notes, and [R7RS status](r7rs.md) for language status.

## Imports

Consumer projects depend on this Python package, but Scheme imports stay clean:

```scheme
(import (scheme base)
        (srfi 64))
```

There is no extra bundle namespace in Scheme source.

`.sld` and `.scm` files are read as Scheme source automatically. The base
language, SRFIs, and optional libraries must be imported explicitly:

```scheme
(import (scheme base))
(import (srfi 1))
(import (srfi 14))
(import (srfi 18))
(import (srfi 27))
(import (srfi 28))
(import (srfi 48))
(import (srfi 64))
(import (srfi 69))
(import (srfi 128))
(import (srfi 132))
(import (srfi 133))
(import (srfi 139))
(import (srfi 135))
(import (srfi 151))
(import (srfi 152))
(import (srfi 158))
(import (srfi 160 f32))
(import (srfi 170))
(import (srfi 177))
(import (ocotillo keywords))
(import (srfi 180))
(import (srfi 190))
(import (srfi 192))
(import (srfi 211 identifier-syntax))
(import (srfi 275 uri))
(import (srfi 275 iri))
(import (srfi 275 path))
(import (srfi 275 normalize))
(import (srfi 275 utils))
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

Scheme libraries declare their public surface with R7RS-shaped
`(define-library ...)` and `(export ...)` forms. The import layer installs both
value exports and macro exports into the caller, so SRFI macros live with their
SRFI modules.

Python modules import the same way, and `(scheme python)` adds the dot
syntax. See [Scheme and Python](python.md).

### Library declarations and `include`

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

In the browser REPL the OS and CPU are `emscripten` and `wasm32`, so
`(cond-expand (emscripten ...) (else ...))` tells the browser from the
desktop in code that is compiled there, such as what is entered at the
REPL. The libraries that come with Ocotillo
are compiled when the REPL is built, on the machine that builds it, and a
`cond-expand` in one of them has chosen for that machine.

### `(scheme load)`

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

### `(scheme eval)`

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

### `(scheme r5rs)`

`(scheme r5rs)` exports the R5RS names, including `exact->inexact` and
`inexact->exact`, `eval`, `load`, `interaction-environment`,
`(scheme-report-environment 5)` and `(null-environment 5)`. The last two make
a new environment each time: the first has the `(scheme r5rs)` bindings and
the second only the syntax. `transcript-on` and `transcript-off` aren't
provided.

### `(net fetch)` and `(concurrency futures)`

[Scheme Fetch](fetch.md) documents HTTP requests and running them on futures.

## Library implementation structure

The SRFI modules are written as Scheme libraries using a single
`(define-library ...)` form. Base dependencies are declared in the library's
own `(import (scheme base))` clause; no duplicate top-level base import is
required. Runtime procedures and macro surfaces are implemented in Scheme
source and exported from the owning SRFI module. The reader, the expander,
the compiler, and the `Pair` runtime are Python.
