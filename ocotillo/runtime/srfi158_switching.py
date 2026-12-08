"""Coroutine generators for SRFI 158 where Python can't start a thread.

That is a browser, where Python is Pyodide. The body of a coroutine
generator has a WebAssembly stack of its own there instead of a thread, on
the one thread there is. The two stacks take turns as the two threads of
`srfi158_runtime` do: the caller waits while the body runs to its next
`yield`, and the body waits there until it is called again. A stack waits
with `pyodide.ffi.run_sync`. That needs a browser with WebAssembly stack
switching (JavaScript Promise Integration), and a call that JavaScript made
through a promise and not through a callback.

Pyodide keeps a Python thread state for each stack that waits, and with it
the stack's thread-local values. So the handlers and parameter bindings of
`control_runtime` are a stack's own as they are a thread's, and a body
adopts its caller's for each turn as a thread does. Two things follow from
the stacks being on one thread:

- A thread's identifier doesn't tell them apart, so a body marks its stack
  (`control_runtime.mark_stack`).
- A stack that starts is given a thread state that another has finished
  with, thread-local values and all. A body takes out what it adopted and
  its mark before it ends.

A body behaves as `srfi158_runtime` says one does, except for these:

- A body nobody can resume is unwound through its `dynamic-wind` exits, but
  not before the drop returns. It is unwound when a coroutine generator is
  next called, before that call does anything else, or at the event loop's
  next turn if no call is waiting for a body then.
- One call at a time: where another stack calls a generator whose body is
  running for a call, it's an error and the call doesn't wait its turn.
- Nothing interrupts a call that waits for a body.
"""

from __future__ import annotations

import sys
import traceback

from ocotillo.runtime import control_runtime
from ocotillo.runtime.ports import EOF
from ocotillo.runtime.srfi158_runtime import CoroutineError, _Cancelled

# ---------------------------------------------------------------------------
# Stacks
# ---------------------------------------------------------------------------
#
# These are all that the rest of the module asks of Pyodide. A test can put
# others in their place: `tests/switching_emulation.py` does, with a thread
# for each stack.


def _can_wait():
    """Whether the stack that is running can wait for another."""
    from pyodide.ffi import can_run_sync

    return can_run_sync()


def _signal():
    """Something for one stack to wait for and another to send."""
    import asyncio

    return asyncio.get_event_loop().create_future()


def _send(signal):
    signal.set_result(None)


def _wait(signal):
    from pyodide.ffi import run_sync

    run_sync(signal)


def _start(function):
    """Call `function` on a stack of its own, once the caller waits."""
    import asyncio

    async def run():
        function()

    # The event loop only keeps a weak reference to a task.
    return asyncio.ensure_future(run())


def _later(function):
    """Call `function` at the event loop's next turn."""
    import asyncio

    asyncio.get_event_loop().call_soon(function)


# ---------------------------------------------------------------------------
# Coroutines
# ---------------------------------------------------------------------------

_CANT_WAIT = (
    "a coroutine generator runs its procedure on a WebAssembly stack of its "
    "own here, and this call can't wait for one: the browser has no "
    "WebAssembly stack switching (JSPI), or JavaScript made the call "
    "through a callback"
)

# The suspended bodies that are to unwind, until they have.
_dropped = []

# How many calls are waiting for a body.
_waiting = 0

_sweep_is_due = False


class SwitchingCoroutine:
    """A body, its stack, and the hand-off with the stack calling it."""

    def __init__(self, procedure):
        self.procedure = procedure
        # What keeps the body's stack, once it has started.
        self.stack = None
        # The body waits for `resumed` and the caller for `suspended`. Each
        # is made anew by the side that is about to wait for it.
        self.resumed = None
        self.suspended = None
        # A call is waiting for the body.
        self.called = False
        # The caller's dynamic environment for this turn.
        self.environment = None
        # What the body passed back: a value, or how it ended.
        self.value = None
        self.error = None
        # No more values: calls return an end-of-file object.
        self.finished = False
        # The body is to unwind instead of going on.
        self.cancelled = False
        # It has been given the turn in which it unwinds.
        self.unwinding = False

    def next(self):
        global _waiting
        environment = control_runtime.dynamic_environment()
        if self in environment.threads:
            # The body, or a stack running for it, would wait for itself.
            raise CoroutineError("a coroutine generator was called from within its own body")
        if self.finished:
            return EOF
        if self.called:
            raise CoroutineError(
                "a coroutine generator was called while another call of it "
                "waited for its body"
            )
        if not _can_wait():
            raise CoroutineError(_CANT_WAIT)
        if _dropped:
            _unwind_dropped(environment.threads)
        self.environment = environment
        self.called = True
        _waiting += 1
        try:
            _wait(self._resume())
        finally:
            _waiting -= 1
            self.called = False
            if _dropped and not _waiting:
                _sweep_later()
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

    def _resume(self):
        """Give the body a turn. Returns what to wait for to have it back."""
        self.suspended = suspended = _signal()
        if self.stack is None:
            self.stack = _start(self._run)
        else:
            _send(self.resumed)
        return suspended

    def _run(self):
        control_runtime.mark_stack(self)
        try:
            control_runtime.adopt_dynamic_environment(self.environment)
            self.procedure(self._yield)
        except _Cancelled:
            pass
        except BaseException as error:
            if self.cancelled:
                # No call is waiting for it.
                _report(error)
            else:
                self.error = error
        finally:
            self.procedure = self.environment = None
            self.finished = True
            # Whatever this stack's thread state is given to next finds the
            # thread-local values that are left here.
            control_runtime.adopt_dynamic_environment()
            control_runtime.mark_stack(None)
            if self.unwinding:
                _dropped.remove(self)
            _send(self.suspended)

    def _yield(self, value):
        if control_runtime.running_stack() is not self:
            raise CoroutineError("yield was called outside the body of its coroutine generator")
        if self.cancelled:
            # An exit of a `dynamic-wind` called it, while the body unwinds.
            raise _Cancelled
        self.value = value
        self.resumed = resumed = _signal()
        _send(self.suspended)
        _wait(resumed)
        if self.cancelled:
            # The environment adopted last belongs to a call long returned.
            control_runtime.adopt_dynamic_environment()
            raise _Cancelled
        control_runtime.adopt_dynamic_environment(self.environment)

    def cancel(self):
        """Have a suspended body unwind: its generator is gone.

        This is called wherever the generator happens to be collected, so
        it only notes what there is to do.
        """
        self.cancelled = True
        if self.stack is None:
            self.procedure = None
            self.finished = True
        elif not self.finished:
            _dropped.append(self)
            _sweep_later()

    def _unwind(self):
        """Give a dropped body its last turn. Returns what to wait for."""
        self.unwinding = True
        return self._resume()


def _unwind_dropped(callers):
    """Unwind the dropped bodies, and wait until they have.

    `callers` are the stacks that the call this is for runs for. One of
    them that is among the dropped bodies is unwinding, and an exit of its
    `dynamic-wind` made the call.
    """
    for body in list(_dropped):
        if body not in callers:
            _wait(body.suspended if body.unwinding else body._unwind())


def _sweep_later():
    global _sweep_is_due
    if not _sweep_is_due:
        _sweep_is_due = True
        _later(_sweep)


def _sweep():
    """Have the dropped bodies unwind, on the event loop's later turns."""
    global _sweep_is_due
    _sweep_is_due = False
    if _waiting:
        # A call waits for a body. It asks for a sweep when it has returned.
        return
    for body in list(_dropped):
        if not body.unwinding:
            body._unwind()


def _report(error):
    print(
        "Exception ignored while a coroutine generator that was dropped unwound:",
        file=sys.stderr,
    )
    traceback.print_exception(error, file=sys.stderr)
