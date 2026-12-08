# Libraries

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
(import (srfi 18))
(import (srfi 27))
(import (srfi 28))
(import (srfi 64))
(import (srfi 69))
(import (srfi 128))
(import (srfi 132))
(import (srfi 151))
(import (srfi 158))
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

`(srfi 158)` provides generators and accumulators. A generator is a procedure
of no arguments that returns its next value on each call, and an end-of-file
object once it has none left, so `read-char` is one. The library makes
generators from lists, vectors, strings and ranges, makes new ones from
those, and consumes them.

```scheme
(import (scheme base) (srfi 158))
(generator->list (gtake (gfilter odd? (make-range-generator 1)) 3))  ; => (1 3 5)
```

A generator made from others stays exhausted once it has returned an
end-of-file object, without calling them again. A count or a range that
can't be right is an error when the generator is made.
`gdelete-neighbor-dups` compares an item with the last one it returned.
[SRFI 158](https://srfi.schemers.org/srfi-158/srfi-158.html)

`make-coroutine-generator` makes a generator of the values a procedure passes
to `yield`. The procedure can call `yield` from anywhere, such as a recursive
walk or the procedure it gives to `for-each`:

```scheme
(define (leaves tree)
  (make-coroutine-generator
    (lambda (yield)
      (let walk ((tree tree))
        (cond ((pair? tree) (walk (car tree)) (walk (cdr tree)))
              ((not (null? tree)) (yield tree)))))))
(generator->list (leaves '((a b) (c (d)))))  ; => (a b c d)
```

Continuations here only escape, so the procedure can't be suspended on its
caller's stack. It runs on a thread of its own, started by the first call.
The two take turns: the caller waits while the procedure runs to its next
`yield`, and the procedure waits there for the next call. In most respects
it behaves as if the caller had called it:

- Its dynamic environment is that of the call it is answering, whichever
  call that is: a `raise` reaches that call's handlers and `guard`s,
  `raise-continuable` gets their answer back, parameters have the values
  bound around that call (so output goes to its `current-output-port`), and
  a continuation captured around it can be used to leave. The handlers and
  bindings the procedure installs itself stay in place from one `yield` to
  the next.
- Whatever leaves the procedure ends the generator, which is exhausted from
  then on, and is raised from the call: an error, an escape, `exit`.
- A `yield` doesn't leave the procedure. A `dynamic-wind` around one runs
  its entry once and its exit once, where an implementation that re-enters
  continuations runs them at each `yield` and each call after it.
- A generator that is let go before it is exhausted is unwound through its
  `dynamic-wind` exits when it is garbage collected, and its thread ends.
  The same happens when the call waiting for it is interrupted with Ctrl-C.
  At exit, suspended procedures are stopped where they are.

The thread shows in these ways:

- Anything tied to the thread it is used from sees a different one: a Qt
  widget, a SQLite connection, a Python thread-local.
- A value costs two thread switches, some ten microseconds, where another
  generator's costs a fraction of one. Each generator holds a thread from
  its first call until it is exhausted or collected. One that its own
  procedure can reach, through a variable it closes over, isn't collected.
- A generator called from within its own procedure raises an error, since
  it would wait for itself. So does `yield` called from outside it.
- The browser REPL's Python has no threads. There the first call raises an
  error, and so does `make-for-each-generator`'s, which is built on it. The
  rest of the library works.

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
