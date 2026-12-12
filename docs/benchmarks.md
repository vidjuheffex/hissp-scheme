# Benchmarks

`make bench` times a set of small programs under CPython, Ocotillo, and
[Calysto Scheme](https://github.com/Calysto/calysto_scheme) 2.1.9 with its JIT
on and off. Run it from the repository root. It takes about two minutes.

## Results

These are the times of one call of each workload on an Apple M3 Pro with
CPython 3.12.4. The number in parentheses is the time as a multiple of the
Python program's.

| Workload | What it measures | CPython | Ocotillo | Calysto (JIT) | Calysto (no JIT) |
| --- | --- | ---: | ---: | ---: | ---: |
| `callcc` | Leaving a for-each early through an escaping continuation. | 1.10 ms | 8.02 ms (7.3x) | 614 ms (557x) | 760 ms (690x) |
| `closures` | Creating closures and assigning the variables they capture. | 3.13 ms | 3.51 ms (1.1x) | 1,236 ms (395x) | 1,153 ms (369x) |
| `deriv` | Symbolic differentiation: quoted data, symbols compared with eq?, and map. | 3.40 ms | 23.6 ms (6.9x) | 389 ms (114x) | 1,926 ms (566x) |
| `fib` | Non-tail recursion and small-integer arithmetic. | 4.65 ms | 4.81 ms (1.0x) | 5.27 ms (1.1x) | 3,511 ms (756x) |
| `interop` | Calling a Python function, math.isqrt, from a Scheme loop. | 4.35 ms | 4.82 ms (1.1x) | 2,639 ms (607x) | 2,632 ms (605x) |
| `lists` | Building and walking lists: cons, append, reverse, length, and recursion on cdr. | 0.82 ms | 25.0 ms (30x) | 270 ms (328x) | 1,114 ms (1,357x) |
| `mandelbrot` | Floating-point arithmetic in nested loops. | 2.00 ms | 2.06 ms (1.0x) | 433 ms (216x) | 2,461 ms (1,228x) |
| `mapfold` | Higher-order procedures: map, a fold, and composed lambdas. | 2.43 ms | 26.7 ms (11x) | 926 ms (382x) | 1,680 ms (692x) |
| `mutual` | Two procedures that tail-call each other 100,000 times. | 3.76 ms | 16.4 ms (4.4x) | 929 ms (247x) | 1,319 ms (350x) |
| `nqueens` | Counting the solutions of the 8 queens puzzle with lists and backtracking. | 1.32 ms | 11.6 ms (8.8x) | 149 ms (113x) | 912 ms (694x) |
| `sieve` | Sieve of Eratosthenes: vector reads and writes in nested loops. | 1.86 ms | 4.31 ms (2.3x) | 2,120 ms (1,139x) | 2,090 ms (1,123x) |
| `strings` | Building strings: number->string, string-append, and string-length. | 1.67 ms | 42.6 ms (26x) | 20.0 ms (12x) | 817 ms (490x) |
| `tailcall` | A counting loop written as a self tail call. | 6.74 ms | 6.95 ms (1.0x) | 14.0 ms (2.1x) | 5,435 ms (807x) |
| `tak` | Takeuchi function: deeply nested calls with three arguments. | 1.29 ms | 7.05 ms (5.5x) | 1.34 ms (1.0x) | 1,030 ms (798x) |
| | Geometric mean of the rows above, relative to CPython | 1.0x | 4.0x | 79x | 698x |
| `startup` | A new process that loads the implementation and prints `(+ 1 2)`. | 22.6 ms | 49.2 ms (2.2x) | 29.5 ms (1.3x) | 28.1 ms (1.2x) |

Ocotillo takes the Python program's time on `closures`, `fib`, `interop`,
`mandelbrot` and `tailcall`, because it compiles them to much the same
Python. It is slower in two places:

- A procedure that makes a tail call returns the call to a trampoline, which
  is the cost in `tak`, `mutual`, `mapfold` and `nqueens`. A named `let` is a
  `while` loop instead, as in `tailcall`.
- Pairs and mutable strings are objects of Ocotillo's runtime, and the Python
  program has the built-in `list` and `str`. That is the cost in `lists`,
  `deriv` and `strings`.

Calysto's JIT compiles `fib`, `tak` and the loop in `tailcall` to Python
functions, and Calysto is faster than Ocotillo on `tak` and `strings`. The
other ten workloads run partly or wholly in its interpreter, from a hundred
to over a thousand times slower than the Python program. Among the things
that keep a procedure out of the JIT are `set!`, `begin`, a call to a
procedure it was passed, a call to a Python function, and `call/cc`. A named
`let` makes a new procedure each time the procedure around it is called, and
the JIT, which remembers what it compiled by procedure, starts again on each
one. That is the cost in `mandelbrot`.

## How it's measured

A workload is two files in `benchmarks/workloads`. `NAME.scm` is one Scheme
source that Ocotillo and Calysto both load unchanged, so it uses only the
forms the two share: Calysto 2.1.9 has no `do`, `when`, `values` or
`define-record-type`. `NAME.py` is the same program written by hand in
Python, with loops where the Scheme makes tail calls or recurs down a list,
and Python lists where it has pairs. That column is a floor for code on this
interpreter, not a third Scheme. `NAME.py` also has the value `run` must
return.

`NAME.ocotillo.scm` and `NAME.calysto.scm`, where they exist, are loaded
first. They hold what the two spell differently, which so far is the import
in `interop`.

The workloads are plain Scheme and aren't tuned for either implementation.
Each one is meant to measure one thing, so `set!` is only in `closures`.

Each implementation runs each workload in a process of its own. That process
loads the workload, checks what `run` returns, and calls it for at least a
second and at least three times, or until five seconds have passed. The time
shown is the fastest call, by which point Calysto's JIT has compiled what it
is going to. `startup` is timed from outside, as the fastest of ten new
processes.

## Running it

```sh
make bench
make bench ARGS="fib tak -i ocotillo -i calysto"
make bench ARGS="--json results.json"
```

Naming workloads or implementations times only those, and `ARGS=--help`
lists the other options. The table goes to standard output and the progress
to standard error.

The benchmark has an environment of its own in `benchmarks/.venv` and a build
cache in `benchmarks/.scheme-build`. It runs on Python 3.12, since yasi,
which Calysto depends on, doesn't build on Python 3.14.
`make bench BENCH_PYTHON=3.13` picks another version. Check the platform that
the last line of output names: an x86-64 Python on Apple silicon runs under
Rosetta.

`uv run python benchmarks/run.py` runs in the project's own environment,
which doesn't have Calysto, and times CPython and Ocotillo alone.

To add a workload, write `NAME.scm`, which defines `(run)` and begins with a
comment saying what it measures, and `NAME.py`, which defines `run` and
`EXPECTED`.

## Compiler and language server comparisons

Use the following opt-in benchmarks to compare the current checkout with a
baseline checkout on the same machine. The compiler comparison checks workload
results and emitted Python while measuring cold startup, compilation and
runtime. The editor comparison measures actual stdio hover requests on a small
document and a synthetic multi-library project. Timings are reported as medians,
not hard pass/fail thresholds.

For example, these historical commits reproduce the original compiler and
initial language-server baselines:

```sh
git worktree add --detach ../ocotillo-compiler-baseline a8a1e9e65e590d018bbfcb61619eec816a6d8668
git worktree add --detach ../ocotillo-lsp-baseline a47f9ba7f07989db26ad1a5fdcfdf8bd502f8cb8
uv sync --locked --python 3.12 --project ../ocotillo-lsp-baseline
uv run --locked --python 3.12 python benchmarks/compare_compiler.py \
  --baseline ../ocotillo-compiler-baseline --previous ../ocotillo-lsp-baseline
uv run --locked --python 3.12 python benchmarks/compare_lsp.py \
  --baseline ../ocotillo-lsp-baseline
```

Later compatible checkouts can be used instead. The language-server comparison
expects a baseline environment in its checkout's `.venv` and verifies that
both interpreters load their own checkout. These comparisons are developer
benchmarks rather than duplicate regression-test workflows.
