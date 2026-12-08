"""What a coroutine generator does that a Scheme suite can't observe.

The body of a coroutine generator runs on a thread of its own. These tests
interrupt the thread that waits for it, take threads away, and leave through
`exit`, none of which `guard` can catch.

`interrupt-main` marks an interrupt as pending without delivering a signal to
the main thread, which is how Ctrl-C arrives when the operating system hands
it to another thread.
"""

import threading
import time
import unittest
from unittest import mock

from ocotillo.lang.module import Session
from ocotillo.runtime import srfi158_runtime
from ocotillo.runtime.printer import write_string
from ocotillo.runtime.srfi158_runtime import CoroutineError

IMPORTS = """
(import (scheme base) (scheme process-context) (srfi 158)
        (only _thread interrupt-main)
        (only time sleep))
(define log '())
(define (note! item) (set! log (cons item log)))
"""


def bodies():
    return [thread for thread in threading.enumerate() if thread.name == "coroutine-generator"]


class InterruptedOnce:
    """A lock whose first release is cut short by an interrupt."""

    def __init__(self, lock):
        self.lock = lock
        self.acquire = lock.acquire

    def release(self):
        self.release = self.lock.release
        raise KeyboardInterrupt


class CoroutineGeneratorTests(unittest.TestCase):
    def setUp(self):
        self.session = Session({"__name__": "test_coroutine_generators_module"})
        self.session.run(IMPORTS)
        self.assertEqual(bodies(), [])

    def run_scheme(self, source):
        self.session.run(f"(define result {source})")
        return write_string(self.session.env["result"])

    def assert_bodies_end(self):
        deadline = time.monotonic() + 10
        while bodies() and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(bodies(), [])

    def test_interrupt_ends_a_body_that_never_yields(self):
        self.session.run("""
            (define g
              (make-coroutine-generator
                (lambda (yield)
                  (yield 1)
                  (dynamic-wind
                    (lambda () (note! 'in))
                    (lambda () (interrupt-main) (let loop () (loop)))
                    (lambda () (note! 'out))))))
        """)
        self.assertEqual(self.run_scheme("(g)"), "1")
        with self.assertRaises(KeyboardInterrupt):
            self.session.run("(g)")
        self.assert_bodies_end()
        self.assertEqual(self.run_scheme("log"), "(out in)")
        self.assertEqual(self.run_scheme("(eof-object? (g))"), "#t")

    def test_interrupt_ends_a_body_waiting_for_another(self):
        self.session.run("""
            (define inner
              (make-coroutine-generator
                (lambda (yield)
                  (dynamic-wind
                    (lambda () (note! 'inner-in))
                    (lambda () (interrupt-main) (let loop () (loop)))
                    (lambda () (note! 'inner-out))))))
            (define outer
              (make-coroutine-generator
                (lambda (yield)
                  (dynamic-wind
                    (lambda () (note! 'outer-in))
                    (lambda () (yield (inner)))
                    (lambda () (note! 'outer-out))))))
        """)
        with self.assertRaises(KeyboardInterrupt):
            self.session.run("(outer)")
        self.assert_bodies_end()
        self.assertEqual(self.run_scheme("log"), "(outer-out inner-out inner-in outer-in)")
        self.assertEqual(self.run_scheme("(list (eof-object? (inner)) (eof-object? (outer)))"), "(#t #t)")

    def test_interrupt_doesn_t_wait_long_for_a_body_blocked_outside_python(self):
        self.session.run("""
            (define g
              (make-coroutine-generator
                (lambda (yield)
                  (dynamic-wind
                    (lambda () (note! 'in))
                    (lambda () (interrupt-main) (sleep 0.5) (note! 'unreached) (yield 1))
                    (lambda () (note! 'out))))))
        """)
        with mock.patch.object(srfi158_runtime, "_UNWIND_WAIT", 0.05):
            with self.assertRaises(KeyboardInterrupt):
                self.session.run("(g)")
        self.assertEqual(self.run_scheme("log"), "(in)")
        self.assertEqual(self.run_scheme("(eof-object? (g))"), "#t")
        self.assert_bodies_end()
        self.assertEqual(self.run_scheme("log"), "(out in)")

    def test_a_dropped_body_has_unwound_when_the_drop_returns(self):
        self.session.run("""
            (define g
              (make-coroutine-generator
                (lambda (yield)
                  (dynamic-wind
                    (lambda () (note! 'in))
                    (lambda () (yield 1))
                    (lambda () (note! 'out))))))
        """)
        self.assertEqual(self.run_scheme("(g)"), "1")
        # A generator can be collected by a thread that is ending, which
        # `threading` has forgotten and would record anew if it were asked.
        with mock.patch.object(
            threading, "current_thread", wraps=threading.current_thread
        ) as current_thread:
            started = time.monotonic()
            self.session.run("(define g #f)")
            waited = time.monotonic() - started
        self.assertEqual(self.run_scheme("log"), "(out in)")
        self.assertFalse(current_thread.called)
        self.assertLess(waited, srfi158_runtime._UNWIND_WAIT / 2)
        self.assert_bodies_end()

    def test_interrupt_before_the_body_is_resumed_unwinds_it(self):
        self.session.run("""
            (define g
              (make-coroutine-generator
                (lambda (yield)
                  (dynamic-wind
                    (lambda () (note! 'in))
                    (lambda () (yield 1) (note! 'unreached))
                    (lambda ()
                      (let loop ((i 0))
                        (when (< i 1000) (loop (+ i 1))))
                      (note! 'out))))))
        """)
        self.assertEqual(self.run_scheme("(g)"), "1")
        (coroutine,) = (cell.cell_contents for cell in self.session.env["g"].__closure__)
        coroutine.resumed = InterruptedOnce(coroutine.resumed)
        with self.assertRaises(KeyboardInterrupt):
            self.session.run("(g)")
        self.assert_bodies_end()
        self.assertEqual(self.run_scheme("log"), "(out in)")
        self.assertEqual(self.run_scheme("(eof-object? (g))"), "#t")

    def test_interrupt_leaves_other_generators_alone(self):
        self.session.run("""
            (define other (make-coroutine-generator (lambda (yield) (yield 1) (yield 2))))
            (define g
              (make-coroutine-generator
                (lambda (yield) (interrupt-main) (let loop () (loop)))))
        """)
        self.assertEqual(self.run_scheme("(other)"), "1")
        with self.assertRaises(KeyboardInterrupt):
            self.session.run("(g)")
        self.assertEqual(self.run_scheme("(generator->list other)"), "(2)")
        self.assert_bodies_end()

    def test_exit_in_a_body_exits(self):
        self.session.run("""
            (define g
              (make-coroutine-generator
                (lambda (yield)
                  (dynamic-wind
                    (lambda () (note! 'in))
                    (lambda () (exit 7))
                    (lambda () (note! 'out))))))
        """)
        with self.assertRaises(SystemExit) as raised:
            self.session.run("(dynamic-wind (lambda () #f) g (lambda () (note! 'caller-out)))")
        self.assertEqual(raised.exception.code, 7)
        self.assertEqual(self.run_scheme("log"), "(caller-out out in)")
        self.assert_bodies_end()

    def test_a_python_without_threads_says_so(self):
        self.session.run("(define g (make-coroutine-generator (lambda (yield) (yield 1))))")
        with mock.patch.object(
            threading.Thread, "start", side_effect=RuntimeError("can't start new thread")
        ):
            for _ in range(2):
                with self.assertRaisesRegex(CoroutineError, "can't start one"):
                    self.session.run("(g)")
        self.assertEqual(self.run_scheme("(generator->list g)"), "(1)")
        self.assert_bodies_end()

    def test_an_error_while_a_dropped_body_unwinds_is_reported(self):
        reported = []
        self.session.run("""
            (define g
              (make-coroutine-generator
                (lambda (yield)
                  (dynamic-wind
                    (lambda () #f)
                    (lambda () (yield 1))
                    (lambda () (error "exit failed"))))))
        """)
        self.assertEqual(self.run_scheme("(g)"), "1")
        with mock.patch.object(threading, "excepthook", reported.append):
            self.session.run("(define g #f)")
            self.assert_bodies_end()
        self.assertEqual([str(report.exc_value) for report in reported], ["exit failed"])


if __name__ == "__main__":
    unittest.main()
