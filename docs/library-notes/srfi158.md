# SRFI 158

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
