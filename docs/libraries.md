# Libraries

The bundled libraries belong to different layers, not interchangeable
conformance claims:

- **R7RS-small:** declarations for all sixteen libraries are present;
  [semantic limitations remain](r7rs.md).
- **Adopted R7RS-large libraries:** twenty-three names are available: `(scheme
  list)`, `(scheme comparator)`, `(scheme sort)`, `(scheme bitwise)`, `(scheme
  box)`, `(scheme division)`, `(scheme generator)`, `(scheme list-queue)`,
  `(scheme bytevector)`, `(scheme vector)`, and the thirteen individual
  `(scheme vector base/s8/u8/s16/u16/s32/u32/s64/u64/f32/f64/c64/c128)` names.
  The generator facade re-exports SRFI 158; the list-queue implementation
  follows SRFI 117 over mutable pairs; the bytevector facade extends the
  canonical base bytearray procedures with R6RS numeric/encoding operations
  and R7RS-small `bytevector-copy!` order. The box and division interfaces
  implement SRFI 111 and 141; other facades re-export SRFI 1, 128, 132, 151,
  133, and 160. Ordinary vectors hold arbitrary Scheme values; typed numeric
  vectors have separate libraries and storage. `(scheme division)` covers
  supported exact integers and inexact integral floats; it does not imply full
  numeric-tower support. Availability is not conformance certification; test
  depth varies by library, and upstream semantic/reference-suite verification
  remains incomplete. Other adopted targets are not yet implemented at their
  standard library names.
- **Other bundled SRFIs:** available under their declared `(srfi ...)` names,
  with some partial implementations; bundling does not imply WG2 adoption.
- **Ocotillo extensions:** `(scheme python)`, `(net fetch)`, and
  `(concurrency futures)` are not standard libraries. Python module imports
  and bidirectional interoperability are described in [Scheme and Python](python.md).
- **External libraries:** [Akku packages](repl.md#akku-packages) and libraries
  on the search path are separate from the bundled inventory; compatibility
  depends on their source and dependencies.

The twenty bundled SRFI families expose 36 import names: SRFI 160 has
thirteen and SRFI 211 has five, with no
aggregate `(srfi 160)` or `(srfi 211)` library. `(scheme vector)` re-exports
ordinary-vector SRFI 133, not an aggregate of the thirteen SRFI-160 numeric
facades. These facades do not claim full SRFI or R7RS-large conformance.
Export availability and focused behavior checks are described below.

## `(scheme generator)`, `(scheme list-queue)`, and `(scheme bytevector)`

`(scheme generator)` forwards the canonical `(srfi 158)` exports exactly,
including its generator, accumulator, and coroutine facilities. Existing SRFI
158 coroutine behavior uses threads/stack switching rather than general
re-entering continuations.

`(scheme list-queue)` implements the SRFI 117 queue API with endpoint pointers
and shared mutable Scheme pairs. Its list conversions intentionally share
storage; `list-queue-append!` splices source lists and leaves their post-call
contents unspecified as permitted by the SRFI. Back removal is linear.

`(scheme bytevector)` keeps the base `bytearray` representation and canonical
R7RS-small constructor, u8, copy, append, and UTF-8 bindings, while adding R6RS
signed/unsigned integer, native-endian, IEEE, list-conversion, UTF-16/32, and
bytevector equality/fill operations. Base bytevector bounds remain the
canonical base implementation's behavior.

## `(scheme box)` and `(scheme division)`

`(scheme box)` provides SRFI 111's `box`, `box?`, `unbox`, and `set-box!`.
Boxes are fresh mutable single-value records with distinct identity; mutation is
visible through aliases. SRFI 111 does not require `#&` reader syntax, which
this library does not add.

`(scheme division)` provides SRFI 141's six three-procedure families:
`floor`, `ceiling`, `truncate`, `round`, `euclidean`, and `balanced`, each with
`/`, `-quotient`, and `-remainder` forms. Floor and truncate forms retain the
canonical `(scheme base)` bindings. Operands supported here are exact integers
and finite inexact integral floats; complex numbers and non-integral rationals
are rejected. Inexact operands generally produce inexact results, except an
exact zero numerator whose result is provably unaffected. `balanced/` follows
SRFI 141's half-open remainder range, including its directional tie behavior;
`round/` instead breaks ties by an even quotient. The implementation does not
claim full numeric-tower support.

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
(import (srfi 133))
(import (srfi 139))
(import (srfi 151))
(import (srfi 158))
(import (srfi 160 f32))
(import (srfi 170))
(import (srfi 177))
(import (srfi 180))
(import (srfi 190))
(import (srfi 192))
(import (srfi 211 identifier-syntax))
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

## SRFIs

Bundled implementations, including partial support:

### SRFI 1

`(srfi 1)` provides the SRFI-1 list library (`any`, `every`, `find`,
`fold-right`, `reduce`, `partition`, `delete-duplicates`, the `lset-*` set
operations, and the rest) on top of the base `Pair` runtime, backed by
`ocotillo/runtime/srfi1_runtime.py`. The procedures it shares with
`(scheme base)` and `(scheme cxr)` are re-exported from there. Its declaration
includes SRFI-1's primitive `set-car!` and `set-cdr!` exports, which preserve
the canonical base pair mutation bindings. The linear-update `!` procedures
are the same as their pure versions, which SRFI-1 permits. The adopted R7RS `(scheme list)` facade re-exports this exact SRFI-1
interface without adding other `(scheme base)` names; its 149-name inventory is
checked against the final SRFI-1 procedure index. Focused tests cover shared
binding/mutation identity and import modifiers. Broader semantic/reference-suite
conformance remains unverified.

### SRFI 18

`(srfi 18)` provides multithreading support: threads, mutexes, condition
variables, time objects, exception handlers, and SRFI-18 exception predicates.
The public API is Scheme source, backed by
`ocotillo/runtime/srfi18_runtime.py` because OS threads and synchronization
primitives must use CPython runtime facilities. Forced termination of another
already-running thread raises an explicit `NotImplementedError`; CPython cannot
safely kill arbitrary running threads.

### SRFI 27

`(srfi 27)` supplies random integers, reals and independent random sources.
For a repeatable game or simulation, make a source with `make-random-source`,
seed it with `random-source-pseudo-randomize!`, and draw from the procedure
returned by `random-source-make-integers`. Save and restore the sequence with
`random-source-state-ref` and `random-source-state-set!`.

### SRFI 28

`(srfi 28)` provides `format`. `~a` displays and `~s` writes, in Scheme
notation.

### SRFI 64

`(srfi 64)` provides test macros such as `test-group`, `test-equal`, and
`test-error`, with a partial, shared-state runner rather than the complete
SRFI-64 runner API. `test-runner-simple` and `test-runner-current` return
`"default"`; `test-runner-current!` returns its argument without installing it.
`test-runner-group-path` always returns `'()`, and `test-result-ref` returns
only its supplied default (or `#f`). `test-skip` and `test-expect-fail` are
inert: tests still run and failures count normally.

The macros are written with `syntax-rules`. The body of a `test-group` is a
procedure's, as SRFI 64 gives it: its definitions are the group's own and come
before its expressions, and the group ends however its body is left. Between
`test-begin` and `test-end` at the top level, definitions and tests can alternate.

### SRFI 69

`(srfi 69)` provides basic hash tables backed by Python dictionaries. Use it
for Scheme-level mutable maps instead of direct Python `.get`/`.update` calls.

### SRFI 128

`(srfi 128)` supplies comparators, including the comparators exported by the
numeric vector libraries. It bundles John Cowan's MIT-licensed Scheme
implementation. The adopted `(scheme comparator)` is an exact thin re-export
of this interface (the SRFI-128 baseline); its availability does not certify
semantic conformance. Do not assume unverified SRFI 162/228 enhancements.
[Upstream source](https://github.com/scheme-requests-for-implementation/srfi-128/tree/3ec333638e787d75a16de83fcf9645c998e4d976/comparators)

### SRFI 132

`(srfi 132)` provides `list-sort`, `vector-sort`, `vector-sort!`, merging,
neighbor-duplicate deletion, median finding, and selection. Sorting is backed
by Python's Timsort through
`ocotillo/runtime/srfi132_runtime.py`; Timsort is stable, so every sort is
stable and the `stable` variants are aliases. Destructive vector sorts follow
SRFI-132's comparator-first argument order, with optional start/end bounds after
the vector. `vector-find-median`, `vector-select!`, and `vector-separate!` use
deterministic median-of-medians selection with worst-case O(n) comparator work;
`vector-find-median!` sorts the input and remains O(n log n). The adopted
`(scheme sort)` is an exact thin re-export of the 22 declared SRFI-132 names;
its availability does not certify semantic conformance. Pin and run the
upstream suite and review comparator/order edge cases before claiming readiness.

### SRFI 133

`(srfi 133)` provides the complete 43-procedure ordinary-vector interface;
`(scheme vector)` is an exact thin re-export with the same procedure objects.
Shared R7RS-small operations retain their canonical `(scheme base)` bindings,
including string conversions using Scheme characters. Ordinary vectors use
Python lists, while Scheme lists use pairs and typed numeric vectors use
separate storage. The added operations include multi-seed unfolds, folds,
searches, cumulative mapping, stable partition (returning a vector and count),
and range/reverse conversions and mutation. Traversal helpers use iterative
Python loops; copies are shallow and overlapping copies preserve the source.
The contracts follow the [final specification and incorporated errata through
2024-01-26](https://srfi.schemers.org/srfi-133/srfi-133.html).

Original local Scheme and Python tests cover exports, binding identity,
imports, emitted/cached loading and focused edge cases; the upstream SRFI-133
suite has not been run. Existing base procedures retain their generally
permissive argument checking (except `vector-copy!` now checks bounds to avoid
resizing a vector); new operations diagnose common range/type errors, not
all erroneous callback behavior. No full-conformance or actual browser-run
claim is made by this implementation.

### SRFI 139

`(srfi 139)` provides syntax parameters. `define-syntax-parameter` defines a
keyword as `define-syntax` does, and `syntax-parameterize` gives the keyword
another transformer in its body. A macro uses the pair to hand its user a
keyword that means something only inside the macro's body:

```scheme
(import (scheme base) (srfi 139))

(define-syntax-parameter return
  (syntax-rules ()
    ((_ . _) (syntax-error "return used outside of define/return"))))

(define-syntax define/return
  (syntax-rules ()
    ((_ (name . formals) body ...)
     (define (name . formals)
       (call/cc
         (lambda (k)
           (syntax-parameterize ((return (syntax-rules () ((_ value) (k value)))))
             body ...)))))))

(define/return (first-negative numbers)
  (for-each (lambda (n) (when (negative? n) (return n))) numbers)
  #f)
(first-negative '(3 -1 4))  ; => -1
```

A template can't bind `return` for its user with `let-syntax`, since a name
a template binds is never the one its user wrote. `syntax-parameterize`
binds nothing: the keyword keeps its one binding, which has the new
transformer for every form of the body, also a form that another macro
expands to there. Outside the body it has the transformer it had. The
keyword is the same one under a renamed or prefixed import and in the
libraries that import it.

- The transformer is any kind that `define-syntax` takes, so a parameter can
  be an identifier macro or a variable transformer of SRFI 211, below.
- The body is a scope of its own, as a `let-syntax` body is: its definitions
  are local to it, also at the top level.
- A keyword can be adjusted once in one form. A keyword that isn't a syntax
  parameter can't be adjusted, and neither can a local variable or macro of
  a parameter's name.
- A transformer whose expansion uses its own keyword uses itself, not the
  transformer the keyword had outside. So
  `(syntax-parameterize ((k (syntax-rules () ((_) (k))))) (k))` expands
  without end, as a `syntax-rules` macro that expands to itself does.

[SRFI 139](https://srfi.schemers.org/srfi-139/srfi-139.html)

### SRFI 151

`(srfi 151)` operates on arbitrary-width exact integers. The adopted Tangerine
`(scheme bitwise)` import is available as a thin facade over the same canonical
SRFI-151 bindings; it adds no implementation or state. For example,
`(bit-field #x1234 4 12)` extracts `#x23` and `(bit-count -1)` returns zero.
`bit-field-reverse` reverses all bits in the selected fixed-width field,
including leading zeros, while preserving bits outside it; e.g.
`(bit-field-reverse 6 0 3)` returns `3`. The padding defect is corrected and
focused coverage includes dense/sparse, signed, offset, empty, and wide fields.
The 39-name SRFI-151 declaration and facade inventories are checked against the
selected API, along with canonical binding identity and import modifiers. This
availability and focused testing do not certify semantic conformance; broader
reference-suite verification remains pending.

### SRFI 158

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

An accumulator accepts values until its first end-of-file object. Any later
ordinary value is an error; repeated end-of-file objects are allowed and each
one invokes the accumulator's finalizer again. This also applies to the
in-place vector and bytevector accumulators.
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

The browser REPL's Python has no threads. There the procedure has a
WebAssembly stack of its own instead, on the one thread there is, and the
two stacks take turns as the two threads do. What's said above holds, with
these differences:

- The browser needs WebAssembly stack switching (JavaScript Promise
  Integration). In one without it the first call raises an error that says
  so, and so does `make-for-each-generator`'s, which is built on it. The
  rest of the library works there.
- A value costs two stack switches, which is more than two thread switches.
  Summing 20,000 values took 65 microseconds a value in Chromium 159 and
  270 in Firefox 159. In WebKit 27.2 a value took 10 milliseconds.
- A generator that is let go before it is exhausted isn't unwound when it
  is collected but soon after: when a coroutine generator is next called,
  before that call does anything else, or else when the form the REPL is
  evaluating is done.
- A generator called while another call of it waits for its procedure
  raises an error, where a thread waits its turn. That takes a `dynamic-wind`
  exit of a generator that was let go, or a Python `asyncio` task.

### SRFI 160

SRFI 160 provides packed numeric vectors. Import `(srfi 160 base)` for basic
operations across the twelve vector types, or import a type-specific library
such as `(srfi 160 s16)` for mapping, folding and slicing. The tags are `s8`,
`u8`, `s16`, `u16`, `s32`, `u32`, `s64`, `u64`, `f32`, `f64`, `c64` and
`c128`. The adopted R7RS-large facades are `(scheme vector base)` and the
corresponding `(scheme vector TAG)` library for each tag; each is a thin
re-export of its matching SRFI-160 library. The separate `(scheme vector)`
facade provides ordinary vectors through SRFI 133, not a numeric aggregate. A `u8vector` is
a Scheme bytevector, including through `(scheme vector u8)`. Numeric vector
literals work in source, the REPL and `read`. The facades and focused tests
establish export availability, canonical binding identity, selected behavior,
and u8/bytevector interoperation; these do not constitute full SRFI 160 or
R7RS-large conformance. Broader upstream-suite and browser verification remain
pending.

```scheme
(import (scheme base) (srfi 160 s16))
(s16vector->list (s16vector-map (lambda (x) (* 2 x)) #s16(-3 0 7)))
;; => (-6 0 14)
```

### SRFI 170

`(srfi 170)` exposes POSIX operations including `directory-files`, `file-info`,
temporary files, clocks, and user and group lookup. In the browser,
`(directory-files "/tmp")` lists files in the REPL's virtual filesystem.
Host facilities depend on the platform. Use `guard` with `posix-error?` and
`posix-error-name` to handle errors such as `ENOENT` and `ENOSYS`.

### SRFI 177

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

### SRFI 180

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

### SRFI 190

`(srfi 190)` writes a coroutine generator of `(srfi 158)` as a body.
`(coroutine-generator body ...)` is a generator of the values the body
yields, and `(define-coroutine-generator name body ...)` defines one, or with
`(name . formals)` a procedure that makes one. In the body, `yield` is a
procedure of one argument:

```scheme
(import (scheme base) (srfi 158) (srfi 190))

(define-coroutine-generator (leaves tree)
  (let walk ((tree tree))
    (cond ((pair? tree) (walk (car tree)) (walk (cdr tree)))
          ((not (null? tree)) (yield tree)))))
(generator->list (leaves '((a b) (c (d)))))                       ; => (a b c d)
(generator->list (coroutine-generator (for-each yield '(2 4 6))))  ; => (2 4 6)
```

`yield` is a syntax parameter that the two forms adjust, so it's the
innermost generator's wherever it's written in the body, also in a procedure
or a macro use there. Anywhere else it's a syntax error, and so is assigning
it. A variable named `yield` hides it as it would any keyword. The body runs
as a procedure given to `make-coroutine-generator` does, on a thread of its
own or in the browser on a stack of its own, so what's said of that above
holds here.
[SRFI 190](https://srfi.schemers.org/srfi-190/srfi-190.html)

### SRFI 192

`(srfi 192)` saves and restores the position of a seekable port with
`port-position` and `set-port-position!`. Binary positions are byte offsets.
Text positions can be saved and restored across multibyte characters and
Scheme reader lookahead. Test for seeking with `port-has-set-port-position!?`.

### SRFI 211

SRFI 211 names the libraries that the macro facilities beyond `syntax-rules`
are imported from, and an implementation provides the ones it has. Ocotillo
provides these five libraries.

| Library | Exports |
| --- | --- |
| `(srfi 211 explicit-renaming)` | `er-macro-transformer`, `identifier?` |
| `(srfi 211 identifier-syntax)` | `identifier-syntax` |
| `(srfi 211 variable-transformer)` | `make-variable-transformer` |
| `(srfi 211 syntax-parameter)` | `define-syntax-parameter`, `syntax-parameterize` |
| `(srfi 211 low-level)` | `syntax`, `unwrap-syntax`, `identifier?`, `free-identifier=?`, `bound-identifier=?`, `identifier->symbol`, `generate-identifier`, `construct-identifier` |

A low-level transformer takes one syntax object and returns the syntax to
expand in its place. `unwrap-syntax` exposes a pair, vector, or literal and
preserves identifiers inside it. `(syntax template)`, abbreviated
`#'template`, gives template identifiers the bindings visible where the
template was written.

```scheme
(import (scheme base) (srfi 211 low-level))

(define-syntax singleton
  (lambda (form)
    (list #'list (cadr (unwrap-syntax form)))))

(let ((list #f) (x 42)) (singleton x))  ; => (42)
```

Use `free-identifier=?` to recognize a binding, including a renamed import.
Use `bound-identifier=?` when checking whether a binder would capture a
reference. `(generate-identifier 'tmp)` makes a fresh identifier on each
call, even with the same spelling. Low-level `identifier?` recognizes syntax
identifiers. Explicit-renaming also accepts ordinary symbols in its
`identifier?` predicate. Prefix or rename one predicate when using both. For compatibility,
Ocotillo also accepts a symbol as the first argument to `identifier->symbol`
and `construct-identifier`. Portable macros pass a syntax identifier there.

The others (`syntax-case`, `with-ellipsis`, `syntactic-closures`,
`implicit-renaming`, `define-macro`, `presyntax`) and the library
`(srfi 211)` that gathers them aren't provided. `cond-expand` with
`(library (srfi 211 syntax-case))` is false, and there is no `srfi-211`
feature. The syntax parameters are those of `(srfi 139)`, above.

`identifier-syntax` makes a keyword that stands for an expression wherever
it's written alone. With two clauses it also says what `set!` of it does,
and matches the assigned form against a pattern:

```scheme
(import (scheme base) (srfi 211 identifier-syntax))

(define cell (vector 1))
(define-syntax count
  (identifier-syntax
    (_ (vector-ref cell 0))
    ((set! _ value) (vector-set! cell 0 value))))
(set! count (+ count 1))
count  ; => 2
```

Where it heads a form, `(count 1 2)` is `((vector-ref cell 0) 1 2)`. A
keyword with one clause can't be assigned. The `set!` in the second clause
has to be the one of `(scheme base)`, under whatever name it's imported.

`er-macro-transformer` is a procedure that makes a transformer from a
procedure `(lambda (form rename compare) ...)`. `rename` gives a symbol, or
every symbol in a form, the meaning it has where the macro is defined, and
`compare` tells whether two identifiers mean the same.

A syntax definition accepts `syntax-rules`, `identifier-syntax`, or an
expression that yields a transformation procedure or transformer object. The expression is evaluated while the program is compiled, so a
procedure can make transformers and one transformer can serve several
keywords:

```scheme
(import (scheme base) (srfi 211 explicit-renaming))

(define (constant value)
  (er-macro-transformer
    (lambda (form rename compare) `(,(rename 'quote) ,value))))
(define-syntax seven (constant 7))
(seven)  ; => 7
```

- The identifiers of the form reach the procedure as identifier objects and
  not as symbols. `identifier?` is true of one, `symbol?` is false, and it
  isn't `eq?` to a quoted symbol: `(eq? (cadr form) 'else)` is always false.
  Ask what one means with `(compare (cadr form) (rename 'else))`, and what
  it was written as with `identifier->symbol` of `(srfi 211 low-level)`.
  Numbers, strings and the other data of the form are themselves.
- `rename` leaves an identifier of the form as it is, so a whole result can
  be renamed at once: in `(rename `(list ,(cadr form) 1))`, `list` is the
  one where the macro is defined and `(cadr form)` still means what the
  macro's user wrote.
- A symbol the procedure puts in its result as it is means what it would
  where the macro's keyword was written. That is the macro's user, also
  when the user is another macro's template.
- `(construct-identifier identifier symbol)` of `(srfi 211 low-level)`
  returns the identifier that `symbol` would be if it were written where
  `identifier` was. Make a name with it from an identifier of the form, and
  the name belongs to whoever wrote that identifier:

  ```scheme
  (import (scheme base) (scheme cxr)
          (srfi 211 explicit-renaming)
          (only (srfi 211 low-level) identifier->symbol construct-identifier))

  (define-syntax define-getter
    (er-macro-transformer
      (lambda (form rename compare)
        (let* ((name (cadr form))
               (text (symbol->string (identifier->symbol name)))
               (getter (string->symbol (string-append "get-" text))))
          `(,(rename 'define) (,(construct-identifier name getter))
            ,(caddr form))))))
  (define-getter width 80)
  (get-width)  ; => 80
  ```

  With the symbol `getter` in the result instead, the name would belong to
  whoever wrote the keyword `define-getter`. That is the same program when
  the macro is used as above, and a different one when a template of
  another macro writes `(define-getter name value)` with a `name` that its
  own user gave it: then the symbol is a name of the template's, which its
  user can't see, and `construct-identifier` makes the user's.
- The keyword alone is a use of the macro, and the procedure is called with
  the identifier in place of a form. `(if (identifier? form) ...)` tells the
  two apart. A `syntax-rules` keyword written alone is a syntax error.
- A transformer is evaluated, and its procedure called, while the program
  is compiled. It can use the module's definitions above it, and not the
  variables of a procedure or `let` that the syntax definition is in, which
  is a syntax error.
- `syntax-rules` and `identifier-syntax` aren't expressions, as R7RS has
  `syntax-rules`, so neither can be inside one.
- A literal in the form can be circular, as `'#0=(a b . #0#)` is. `rename`
  and the form that the procedure returns keep its shape.

Ocotillo provides `(declaration-module)` for defining macros. Call it while
the ER transformer runs, where its expansion will introduce the definition.
It returns the module name as a string at module level (including inside a
top-level `begin`), or `#f` in a procedure or local `let` body. Calling it
outside an active ER transformer is an error.

```scheme
(import (scheme base) (scheme cxr) (srfi 211 explicit-renaming)
        (only ocotillo.lang.core declaration-module))

(define-syntax define-owner
  (er-macro-transformer
    (lambda (form rename compare)
      (list (rename 'define) (cadr form) (declaration-module)))))

(begin (define-owner count))
count                             ; => "__main__" in the main program
(let () (define-owner count) count) ; => #f
```

If `(library-a)` exports `define-owner` and `(library-b)` uses it, the
string names the module implementing `(library-b)`. The expander supplies
the invocation context directly. Module names compare equal with `equal?`
across evaluations under the same name, including fresh sessions named
`__main__`. If a macro generates a new lexical body around a definition,
invoke the querying macro inside that body to observe its scope.

`make-variable-transformer` accepts a low-level transformation procedure or
an explicit-renaming transformer and enables assignment to its keyword.
`(set! keyword value)` is then a use of the macro, whose procedure gets the
whole `set!` form. The transformer it was given is left as it was.

```scheme
(import (scheme base) (scheme cxr)
        (srfi 211 explicit-renaming) (srfi 211 variable-transformer))

(define cell (vector 1))
(define-syntax place
  (make-variable-transformer
    (er-macro-transformer
      (lambda (form rename compare)
        (cond ((identifier? form) `(,(rename 'vector-ref) cell 0))
              ((compare (car form) (rename 'set!))
               `(,(rename 'vector-set!) cell 0 ,(caddr form)))
              (else `((,(rename 'vector-ref) cell 0) ,@(cdr form))))))))
(set! place 5)
place  ; => 5
```

A keyword whose transformer isn't a variable transformer can't be assigned:
`(set! when 1)` is a syntax error.
[SRFI 211](https://srfi.schemers.org/srfi-211/srfi-211.html)

### SRFI 215

`(srfi 215)` provides the Central Log Exchange. Its default callback retains
the most recent 64 messages and replays them in order when a callback is installed.

## SRFI implementation structure

The SRFI modules are written as Scheme libraries using a single
`(define-library ...)` form. Base dependencies are declared in the library's
own `(import (scheme base))` clause; no duplicate top-level base import is
required. Runtime procedures and macro surfaces are implemented in Scheme
source and exported from the owning SRFI module. The reader, the expander,
the compiler, and the `Pair` runtime are Python.
