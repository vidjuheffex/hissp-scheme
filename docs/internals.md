# Internals

## Language stack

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
  what the library cache stores. A procedure is a `def` whose body is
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
  A traceback through a program, a loaded file, or a library compiled in
  this run shows the Scheme line of each call, and Python's debuggers and
  profilers see the same. A library loaded from the cache is located in its
  generated Python.
- `ocotillo/lang/module.py` drives the steps for a module, and has
  `import`, library exports, `load`, and compiling a file.
- `ocotillo/libraries.py` finds the source of a library that's imported and
  is the loader of its Python module. It compiles the library the first
  time and keeps the Python, with a record of the compiler, the files, and
  the libraries that it came from. A later import runs the kept Python
  while all of those are the same.

A Scheme module is a Python module. Its variables are the module's globals
under the [names Python can have](python.md#names-in-python), its macros are in its
`_macro_` namespace, and a library lists what it exports in
`__scheme_exports__` and `__scheme_macros__`. A module starts with two
bindings, `import` and `define-library`. Everything else is imported. Python
names are used through imports, or as `module..name` where the module has
the [dot syntax](python.md#the-dot-syntax), as in `(operator..contains d key)`.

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
[dot syntax](python.md#the-dot-syntax). It is not a Python prelude and it does not
re-export SRFI libraries.

## What the compiler emits

Naive `(fib 22)` takes about 1.2 ms, the same as the function
written in Python, since it compiles to that function.
[Benchmarks](benchmarks.md) times other kinds of program. The compiler emits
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

## Language server

The language server shares the compiler's reader, expander, import planner,
and binding identities rather than implementing another Scheme scope engine.
The annotated reader records each written identifier's source span without
changing its binding identity; hygienic macro expansion retains that
provenance. Ordinary execution uses the standard reader and emitter.

`ocotillo.lang.analysis` stages declarations into inert module environments.
It does not evaluate application expressions, load workspace Python modules,
or invoke arbitrary procedural transformers. Python source metadata comes
from ASTs and selected interpreter-owned builtins. Included source buffers
use their enclosing library's compiler context where it can be resolved.
The LSP worker builds bounded snapshots and cursor queries from these
identities, with source caches and dependency stamps. The server translates
them to UTF-16 protocol positions and serves stdio JSON-RPC.
See [Language server](lsp.md) for supported editor features and limits.

## Repository layout

```text
ocotillo/
  lang/              the reader, macro expander, compiler, and source analysis
  lsp/               language-server protocol and analysis worker
  scheme/            bundled `(scheme ...)` source libraries
  srfi/              bundled `(srfi ...)` source libraries
  net/               bundled `(net ...)` source libraries
  concurrency/       bundled `(concurrency ...)` source libraries
  runtime/           Python runtime used by compiled code and the libraries
  names.py           how Scheme names are spelled in Python
  libraries.py       finding, compiling, and caching libraries
  cli.py             the `ocotillo` command
  console.py         the REPL's console
  test.py            package test runner
tests/               Scheme/SRFI/compiler test suites
  lsp/               compiler-analysis and language-server regressions
benchmarks/          the benchmark runner and its workloads
```
