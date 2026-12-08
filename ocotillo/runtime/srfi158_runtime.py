"""Coroutine generators for SRFI 158.

The body of a coroutine generator hands a value to its caller from wherever
it has got to, and goes on from there when the next value is asked for.
Ocotillo's continuations only escape, so a body can't be suspended on its
caller's stack. It runs on a thread of its own instead. The two threads take
turns: the caller waits while the body runs to its next `yield`, and the body
waits there until it is called again.

A browser's Python can't start a thread. There a body has a WebAssembly
stack of its own instead, and `srfi158_switching` has what this module has
for it. `make_coroutine_generator` picks between the two when it is called,
by the Python it runs on.

A body is meant to behave as if it ran on its caller's stack:

- While it runs, its dynamic environment is the caller's, with what the body
  installed itself innermost (`control_runtime.adopt_dynamic_environment`).
  That is the environment of the call being answered, not of the first one.
- Whatever leaves the body ends it and is raised from the call: an error, an
  escape to a continuation or a `guard` of the caller, `exit`.
- A body nobody can resume is unwound through its `dynamic-wind` exits, and
  its thread ends. That happens when its generator is garbage collected, and
  when the call waiting for it is interrupted. Whoever caused it waits for
  the unwinding, but not for longer than `_UNWIND_WAIT`: past that the body
  finishes unwinding on its own, alongside the rest of the program.

What stays different is the thread itself, which the body can see through
anything that depends on the thread it is called from.
"""

from __future__ import annotations

import sys
import threading
import weakref

from ocotillo.runtime import control_runtime
from ocotillo.runtime.ports import EOF

# Seconds a caller waits for a body before it lets pending signals be handled.
_SIGNAL_CHECK = 0.1

# Seconds to wait for a body to unwind. One blocked outside Python, in a read
# or a sleep, only unwinds when that returns.
_UNWIND_WAIT = 1.0


class CoroutineError(RuntimeError):
    """A coroutine generator or its `yield` was called where it can't be."""


class _Cancelled(BaseException):
    """Unwinds a body that won't be resumed.

    This derives from `BaseException` so that neither `guard` nor an
    `except Exception` in a Python library stops it.
    """


def _held():
    lock = threading.Lock()
    lock.acquire()
    return lock


def _release(lock):
    try:
        lock.release()
    except RuntimeError:
        # Nothing waits on it: the other side was interrupted.
        pass


def _raise_in(thread, exception):
    """Have `thread` raise `exception` when it next runs Python code.

    With None, drop one that it hasn't raised yet.
    """
    try:
        import ctypes

        ctypes.pythonapi.PyThreadState_SetAsyncExc(
            ctypes.c_ulong(thread), exception and ctypes.py_object(exception)
        )
    except (ImportError, AttributeError):
        # Not CPython. The body ends at its next `yield` instead.
        pass


class _Coroutine:
    """A body, its thread, and the hand-off with the thread calling it."""

    def __init__(self, procedure):
        self.procedure = procedure
        # One call at a time.
        self.calling = threading.Lock()
        # The body waits on `resumed` and the caller on `suspended`. Each is
        # held except for the moment the other side passes the turn.
        self.resumed = _held()
        self.suspended = _held()
        # Held until the body has returned or unwound.
        self.running = _held()
        # The identifier of the body's thread, once it has started.
        self.thread = None
        # The caller's dynamic environment for this turn.
        self.environment = None
        # What the body passed back: a value, or how it ended.
        self.value = None
        self.error = None
        # No more values: calls return an end-of-file object.
        self.finished = False
        # The body is to unwind instead of going on.
        self.cancelled = False
        self.interrupted = False

    def next(self):
        environment = control_runtime.dynamic_environment()
        if self.thread in environment.threads:
            # The body, or a thread running for it, would wait for itself.
            raise CoroutineError("a coroutine generator was called from within its own body")
        with self.calling:
            if self.finished:
                return EOF
            self.environment = environment
            try:
                if self.thread is None:
                    self._start()
                self.resumed.release()
                # Python runs signal handlers on the main thread, between
                # bytecodes. A wait is only cut short when the signal was
                # delivered to the waiting thread itself, and never on
                # Windows, so the wait comes back to look.
                while not self.suspended.acquire(timeout=_SIGNAL_CHECK):
                    pass
            except CoroutineError:
                raise
            except BaseException:
                # An interrupt, which the body can't see from its own thread.
                # Wherever it struck, the turn can no longer be relied on.
                self._interrupt()
                raise
            if not self.finished:
                value, self.value = self.value, None
                return value
            error, self.error = self.error, None
            if error is None:
                return EOF
            try:
                raise error
            finally:
                del error

    def _start(self):
        thread = threading.Thread(target=self._run, name="coroutine-generator", daemon=True)
        try:
            thread.start()
        except RuntimeError as error:
            raise CoroutineError(
                "make-coroutine-generator runs its procedure on a thread, "
                "and this Python can't start one"
            ) from error
        self.thread = thread.ident

    def _run(self):
        self.resumed.acquire()
        try:
            if not self.cancelled:
                control_runtime.adopt_dynamic_environment(self.environment)
                self.procedure(self._yield)
        except _Cancelled:
            pass
        except BaseException as error:
            if self.cancelled:
                # No call is waiting, so it is reported as the thread's own.
                raise
            self.error = error
        finally:
            self.procedure = self.environment = None
            self.finished = True
            _release(self.suspended)
            self.running.release()

    def _yield(self, value):
        if threading.get_ident() != self.thread:
            raise CoroutineError("yield was called outside the body of its coroutine generator")
        if self.cancelled:
            self._unwind()
        self.value = value
        self.suspended.release()
        self.resumed.acquire()
        if self.cancelled:
            self._unwind()
        control_runtime.adopt_dynamic_environment(self.environment)

    def _unwind(self):
        if self.interrupted:
            # `_interrupt` asked the thread to raise before it set `cancelled`.
            # This raises instead, once.
            _raise_in(self.thread, None)
        else:
            # The environment adopted last belongs to a call long returned.
            control_runtime.adopt_dynamic_environment()
        raise _Cancelled

    def cancel(self):
        """Unwind a suspended body: its generator is gone."""
        self.cancelled = True
        if self.thread is None:
            self.procedure = None
        elif not self.finished:
            _release(self.resumed)
            self._wait_for_unwinding()

    def _wait_for_unwinding(self):
        # Not `Thread.join`, which asks `threading` for the calling thread.
        # The generator can be collected by a thread that is ending and that
        # `threading` has already forgotten, which it would then record anew
        # and keep.
        if self.running.acquire(timeout=_UNWIND_WAIT):
            self.running.release()

    def _interrupt(self):
        """End a body whose caller was interrupted while waiting for it.

        The body is somewhere between two calls of `yield`, perhaps in a loop
        that never reaches the next one, so it is made to raise where it is.
        If it is waiting for a body of its own, it raises when its wait next
        comes back to look, and interrupts that one in turn.
        """
        if self.finished:
            return
        self.finished = True
        self.interrupted = True
        if self.thread is not None:
            _raise_in(self.thread, _Cancelled)
        self.cancelled = True
        _release(self.resumed)
        if self.thread is not None:
            self._wait_for_unwinding()


def _backend():
    """The class of coroutine for the Python this runs on.

    This is asked on each call and not when a library is compiled, since
    the libraries a browser loads are compiled on the machine that builds
    the page.
    """
    if sys.platform == "emscripten":
        from ocotillo.runtime.srfi158_switching import SwitchingCoroutine

        return SwitchingCoroutine
    return _Coroutine


def make_coroutine_generator(procedure):
    if not callable(procedure):
        raise TypeError(f"make-coroutine-generator expected a procedure, got {procedure!r}")
    coroutine = _backend()(procedure)

    # The body holds the coroutine and not this function, so the function is
    # collected when the program lets go of the generator.
    def generator():
        return coroutine.next()

    # At exit the bodies are stopped where they are, as daemon threads are.
    weakref.finalize(generator, coroutine.cancel).atexit = False
    return generator
