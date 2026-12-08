"""Run the coroutine generator suites on the backend a browser has, without one.

`ocotillo.runtime.srfi158_switching` gives a body a WebAssembly stack of its
own on the one thread a browser's Python has. Here a thread stands in for
each stack. The threads take turns as the stacks do, and each has
thread-local values of its own as Pyodide gives each stack, so what runs is
the module's own hand-off. What this can't show is that Pyodide does its
part, and what a body leaves behind in a thread state that Pyodide then
gives to another stack: `web/smoke.mjs` runs the same suites in Chromium for
that.

    python tests/switching_emulation.py

exits with 0 if no test failed. `tests/test_switching_generators.py` runs it.
"""

import contextlib
import gc
import io
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ocotillo.runtime import features, srfi158_runtime, srfi158_switching  # noqa: E402

# What the event loop has been asked to call at its next turn.
later = []


class Signal(threading.Event):
    """What one stack waits for and another sends, once."""

    def send(self):
        if self.is_set():
            # A future that has its result raises too.
            raise RuntimeError("the signal was sent before")
        self.set()


def install():
    """Put threads in the place of stacks, for the rest of the process."""

    def start(function):
        thread = threading.Thread(target=function, name="stack", daemon=True)
        thread.start()
        return thread

    srfi158_switching._can_wait = lambda: True
    srfi158_switching._signal = Signal
    srfi158_switching._send = Signal.send
    srfi158_switching._wait = Signal.wait
    srfi158_switching._start = start
    srfi158_switching._later = later.append
    srfi158_runtime._backend = lambda: srfi158_switching.SwitchingCoroutine

    # The suites leave out what needs a thread when they see this.
    features.FEATURES = (*features.FEATURES, "emscripten")


def turn(finish=True):
    """Give the event loop a turn, and let the bodies it resumed finish."""
    calls = later[:]
    del later[:]
    for call in calls:
        call()
    if finish:
        for body in list(srfi158_switching._dropped):
            if body.unwinding:
                body.suspended.wait()


def check(name, expected, actual):
    if expected != actual:
        print(f"FAIL {name}\n  expected: {expected!r}\n  actual:   {actual!r}")
        return 1
    return 0


def checks():
    """What a Scheme suite can't observe: the event loop's turns, and `stderr`."""
    from ocotillo.lang.module import Session
    from ocotillo.runtime.printer import write_string

    session = Session({"__name__": "switching_emulation_module"})
    session.run("""
        (import (scheme base) (srfi 158))
        (define log '())
        (define (note! item) (set! log (cons item log)))
        (define (notes) (let ((notes (reverse log))) (set! log '()) notes))
        (define setting (make-parameter 'default))
        (define (suspended-in-a-dynamic-wind exit)
          (let ((g (make-coroutine-generator
                     (lambda (yield)
                       (parameterize ((setting 'of-the-body))
                         (dynamic-wind
                           (lambda () (note! 'in))
                           (lambda () (yield 1) (yield 2))
                           exit))))))
            (parameterize ((setting 'of-the-call)) (g))
            g))
    """)

    def scheme(source):
        session.run(f"(define result {source})")
        return write_string(session.env["result"])

    failed = 0
    # The suites leave some: a generator that a global variable holds.
    gc.collect()
    turn()
    stacks = len([thread for thread in threading.enumerate() if thread.name == "stack"])

    session.run("(define g (suspended-in-a-dynamic-wind (lambda () (note! (list 'out (setting))))))")
    session.run("(define g #f)")
    gc.collect()
    failed += check("a dropped body waits for the event loop", "(in)", scheme("(notes)"))
    failed += check("a sweep is due", 1, len(later))
    turn()
    failed += check(
        "the event loop's turn unwinds it, with its own bindings and no call's",
        "((out of-the-body))",
        scheme("(notes)"),
    )
    failed += check("nothing is left to unwind", [], srfi158_switching._dropped)
    failed += check("no call is waiting", 0, srfi158_switching._waiting)

    session.run("""
        (define g (suspended-in-a-dynamic-wind (lambda () (note! 'out))))
        (define h (suspended-in-a-dynamic-wind (lambda () (note! 'out))))
        (define g #f)
        (define h #f)
    """)
    gc.collect()
    failed += check("two dropped bodies wait for one sweep", 1, len(later))
    turn()
    failed += check("…which unwinds both", "(in in out out)", scheme("(notes)"))

    # A sweep is due, and the next call unwinds the body it was for. The
    # sweep comes while that call waits for its own body, where another has
    # been dropped by then: that one is left to the call.
    session.env["turn"] = turn
    session.run("""
        (define g (suspended-in-a-dynamic-wind (lambda () (note! 'out))))
        (suspended-in-a-dynamic-wind (lambda () (note! 'out-of-the-first)))
        (define drop-and-turn
          (make-coroutine-generator
            (lambda (yield)
              (set! g #f)
              (turn)
              (yield (notes)))))
    """)
    gc.collect()
    failed += check("a sweep is due again", 1, len(later))
    failed += check(
        "a sweep while a call waits does nothing",
        "(in in out-of-the-first)",
        scheme("(drop-and-turn)"),
    )
    failed += check("…and the call asks for another when it returns", 1, len(later))
    turn()
    failed += check("…which unwinds the body", "(out)", scheme("(notes)"))
    session.run("(define drop-and-turn #f)")
    turn()

    # A body that is unwinding waits for something that isn't a coroutine
    # generator, and meanwhile the event loop has a turn and another stack
    # calls a coroutine generator.
    parked, release = threading.Event(), threading.Event()

    def park():
        parked.set()
        release.wait()

    session.env["park"] = park
    session.run("""
        (define g (suspended-in-a-dynamic-wind (lambda () (note! 'out-of-the-second))))
        (suspended-in-a-dynamic-wind (lambda () (park) (note! 'out-of-the-first)))
    """)
    gc.collect()
    turn(finish=False)
    parked.wait()
    (first,) = srfi158_switching._dropped
    session.run("(define g #f)")
    gc.collect()
    turn(finish=False)
    while len(srfi158_switching._dropped) > 1:
        time.sleep(0.001)
    failed += check(
        "a sweep leaves a body that is unwinding to it",
        ("(in in out-of-the-second)", [first]),
        (scheme("(notes)"), srfi158_switching._dropped),
    )
    threading.Timer(0.05, release.set).start()
    failed += check(
        "a call waits for a body that is unwinding",
        "(out-of-the-first started)",
        scheme("""
            (begin
              ((make-coroutine-generator (lambda (yield) (note! 'started) (yield 1))))
              (notes))
        """),
    )

    session.run("""
        (define g (suspended-in-a-dynamic-wind (lambda () (error "exit failed"))))
        (define g #f)
    """)
    gc.collect()
    stderr = io.StringIO()
    with contextlib.redirect_stderr(stderr):
        turn()
    report = stderr.getvalue()
    failed += check(
        "an error while a dropped body unwinds is reported",
        (True, True),
        (
            report.startswith(
                "Exception ignored while a coroutine generator that was dropped unwound:\n"
            ),
            "exit failed" in report,
        ),
    )
    failed += check("…and the body is done with", [], srfi158_switching._dropped)

    # Another stack calls a generator while its body runs for a call.
    def call_elsewhere(generator):
        said = []

        def call():
            try:
                said.append(generator())
            except srfi158_runtime.CoroutineError as error:
                said.append(str(error))

        thread = threading.Thread(target=call)
        thread.start()
        thread.join()
        return said[0]

    session.env["call_elsewhere"] = call_elsewhere
    session.run("""
        (define g (make-coroutine-generator (lambda (yield) (yield (call_elsewhere g)) (yield 2))))
    """)
    failed += check(
        "a call from another stack while a body runs for a call is an error",
        '"a coroutine generator was called while another call of it waited for its body"',
        scheme("(g)"),
    )
    failed += check("…and the generator is as it was", "(2)", scheme("(generator->list g)"))

    session.run("(define g (make-coroutine-generator (lambda (yield) (note! 'started) (yield 1))))")
    session.run("(define g #f)")
    gc.collect()
    failed += check("a generator that was never called has nothing to unwind", [], later)

    srfi158_switching._can_wait = lambda: False
    try:
        scheme("((make-coroutine-generator (lambda (yield) (yield 1))))")
    except srfi158_runtime.CoroutineError as error:
        failed += check(
            "a call that can't wait for a stack says so",
            True,
            "can't wait for one: the browser has no WebAssembly stack switching" in str(error),
        )
    else:
        failed += check("a call that can't wait for a stack says so", "an error", "no error")
    finally:
        srfi158_switching._can_wait = lambda: True
    session.run("(define result #f)")
    gc.collect()
    turn()
    failed += check(
        "no stack is left that these made",
        [],
        [thread for thread in threading.enumerate() if thread.name == "stack"][stacks:],
    )
    return failed


def main():
    install()
    from ocotillo.test import TEST_DIR, run_suites

    failed = run_suites([TEST_DIR / "test_srfi158.scm", TEST_DIR / "test_srfi190.scm"])
    return 1 if checks() or failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
