# R7RS status

All sixteen R7RS-small library declarations are present.

The API reference lists available bindings, not a certification of full
standards conformance or browser support. Specific limitations are described
here and in the relevant library notes.

Twenty-five library names from the published Red and Tangerine Edition
ballots are available (see the [portability guide](https://docs.scheme.org/guide/r7rs-portable/)): `(scheme list)`,
`(scheme comparator)`, `(scheme sort)`, `(scheme bitwise)`, `(scheme box)`,
`(scheme division)`, `(scheme generator)`, `(scheme list-queue)`,
`(scheme bytevector)`, `(scheme vector)`, `(scheme charset)`, `(scheme text)`, and thirteen numeric-vector names,
`(scheme vector base)` plus `(scheme vector TAG)` for `s8`, `u8`, `s16`, `u16`,
`s32`, `u32`, `s64`, `u64`, `f32`, `f64`, `c64`, and `c128`. Generator forwards
SRFI 158, list-queue implements SRFI 117, and bytevector extends the base
bytearray API with adopted R6RS operations. The box and division libraries
implement SRFI 111 and 141; existing facades also re-export SRFI 1, 14, 128, 132,
133, 135, 151, and 160. Integer division supports exact integers and finite inexact
integral floats, not the full numeric tower. Ordinary vectors hold arbitrary
Scheme values; typed numeric vectors have separate libraries and storage.
Other adopted targets remain unimplemented at their standard library names.
See the [API reference](https://vidjuheffex.github.io/ocotillo/docs/reference/) for library interfaces and notes.

Yellow macro/syntax features have partial existing support through identifier
syntax and syntax parameters, but the adopted feature set is incomplete; full
`syntax-case` is absent.

## Implemented or usable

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
  `read-error?`. A literal in a program can have datum labels too, and be
  circular: `'#0=(a b . #0#)`. A cycle anywhere else in a program is a
  syntax error, as in `#0=(when #t #0#)`, `(+ . #0=(1 . #0#))`, a
  `syntax-rules` form or a quasiquote template. It also re-exports `read-line`; as an extension,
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
- `(scheme python)` is an Ocotillo extension, not an R7RS library. It provides
  Python interop helpers such as `dict->hash-table`,
  `hash-table->dict`, `tuple->list`, `list->tuple`, `dict-ref`, `dict-set!`,
  `attribute-ref`, and `attribute-set!`, and the
  [dot syntax](python.md#the-dot-syntax).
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
- Tail-call optimization covers self, mutual, and higher-order calls in tail
  position (including the last form of `if`, `begin`, `let`-family bodies,
  `cond`, `case`, `and`, `or`, `when`, `unless`, and `do`). It is not a full
  proper-tail-recursion guarantee: see the
  [control-flow limitations below](#partial-or-intentionally-explicit-errors).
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
  custom ellipsis, and `(... ...)`), `let-syntax` and `letrec-syntax`.
  Beyond the report, [libraries](https://vidjuheffex.github.io/ocotillo/docs/reference/srfi211/) of SRFI 211 and
  SRFI 139 have `er-macro-transformer` for a transformer written as a
  procedure `(lambda (form rename compare) ...)`, `identifier-syntax`,
  `make-variable-transformer`, and syntax parameters. Macros are hygienic. A name that a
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
  macro, whichever kind of transformer it has, is read as it expands. A definition it writes, or a `begin` of them, belongs to the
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
  `equal?` (structural over pairs, vectors, and strings). `equal?` returns
  for circular lists and vectors too: two are equal when they'd be written
  the same with every datum label written out. `case` uses `eqv?`.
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
- Bundled SRFIs include 1, 14, 18, 27, 28, 48, 64, 69, 128, 132, 135, 139, 151, 152, 158,
  160, 170, 177, 180, 190, 192 and 215, five libraries from SRFI 211, and
  the five public libraries from SRFI 275.

## Partial or intentionally explicit errors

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
  continuations aren't supported. `make-coroutine-generator` in
  [`(srfi 158)`](https://vidjuheffex.github.io/ocotillo/docs/reference/srfi158/) makes coroutine generators another way.
- The procedure passed to `call/cc` isn't called in tail position, because the
  frame that catches the escape has to stay live.
- Non-tail recursion still uses the Python stack. Importing the runtime
  raises Python's recursion limit to 100,000. A procedure that makes no tail
  calls uses one Python frame per call, so it can recurse about 95,000 calls
  deep; one that also makes tail calls uses two frames per call, so about
  half that.
- Calls that pass keyword arguments through SRFI 177's `call/kw` or
  Ocotillo's `apply/kw` run as ordinary Python calls, including in tail position.
- A tail call compiled as a direct call to a known non-tail-calling procedure
  can grow the Python stack if that callee is later rebound with `set!` to
  tail-call its caller. See [Internals](internals.md#what-the-compiler-emits).
- SRFI-64 support is partial: runner creation/current selection are stubs,
  group-path and result lookup are placeholders, and skip/expected-failure
  controls are inert. See the [library details](https://vidjuheffex.github.io/ocotillo/docs/reference/srfi64/).
- Definitions shadow macros, as in R7RS. A top-level `define` of a name bound
  to a macro removes the macro from that module (and the module exports the
  procedure), and a parameter or local variable named like a macro is an
  ordinary variable in its scope.

- SRFI-18 `raise` keeps SRFI-18's behavior of returning the handler's value,
  but it shares the handler stack with `(scheme base)`, so either library's
  handlers see the other's raises.

[Internals](internals.md#what-the-compiler-emits) describes the Python the
compiler emits and how fast it runs.
