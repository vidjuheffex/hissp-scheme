"""Control-flow runtime for `(scheme base)`.

Scheme procedures compile to ordinary Python functions, so this module supplies
the pieces Python lacks:

- Proper tail calls. A call in tail position compiles to a `TailCall` value.
  Procedures that can return one run a trampoline until a real value comes
  back, so tail calls never grow the Python stack. The compiler knows which
  procedures those are (see `ocotillo.lang.emit`).
- Escape-only continuations. `call_cc` catches a private exception raised when
  its continuation is invoked. Once `call_cc` returns, the continuation is
  dead and invoking it raises `ContinuationError`.
- R7RS dynamic state: `dynamic-wind`, the exception-handler stack, `guard`,
  error objects, multiple values, and parameter objects. The handlers and
  parameter bindings are each thread's own. A thread that runs on behalf of
  another, as a coroutine's does, puts that one's outside its own with
  `adopt_dynamic_environment`. So does a stack that Pyodide switches to on
  the one thread a browser has: Pyodide gives each stack thread-local values
  of its own, and `mark_stack` tells one from another.

Wrappers are closures, not instances of a class with `__call__`: CPython calls
Python functions without consuming C stack, but every `__call__` dispatch does,
which would cap non-tail recursion depth near the C recursion limit.
"""

from __future__ import annotations

import inspect
import sys
import threading
from functools import lru_cache
from types import CellType, FunctionType
from weakref import ref

from ocotillo.runtime.text import string_q

# Non-tail Scheme recursion still uses the Python stack (a few frames per
# Scheme call), so allow deeper recursion than CPython's default of 1000.
if sys.getrecursionlimit() < 100_000:
    sys.setrecursionlimit(100_000)


# ---------------------------------------------------------------------------
# Procedures and tail calls
# ---------------------------------------------------------------------------


class TailCall:
    """A pending call returned from tail position of a Scheme procedure."""

    __slots__ = ("procedure", "args")

    def __init__(self, procedure, *args):
        self.procedure = procedure
        self.args = args

    def __repr__(self):
        return f"TailCall({self.procedure!r}, *{self.args!r})"


_DOCSTRING_FLAG = getattr(inspect, "CO_HAS_DOCSTRING", 0)


def _trampoline(raw):
    def scheme_procedure(*args):
        """The procedure's docstring goes here."""
        result = raw(*args)
        while result.__class__ is TailCall:
            target = result.procedure
            if _is_trampoline(target):
                target = target._scheme_raw
            result = target(*result.args)
        return result

    return scheme_procedure


_TRAMPOLINE_CODE = _trampoline(None).__code__


@lru_cache(maxsize=512)
def _trampoline_code(name, qualname, doc):
    """The trampoline's code under a procedure's name and docstring."""
    code = _TRAMPOLINE_CODE
    # A function's docstring is the first constant of its code, which the
    # trampoline's own docstring reserves.
    flags = code.co_flags
    if doc is None:
        flags &= ~_DOCSTRING_FLAG
    return code.replace(
        co_name=name,
        co_qualname=qualname,
        co_consts=(doc, *code.co_consts[1:]),
        co_flags=flags,
    )


def _is_trampoline(target):
    # functools.wraps can copy the wrapper's attributes onto a decorator.
    return type(target) is FunctionType and (
        getattr(target, "_scheme_trampoline_code", None) is target.__code__
    )


is_trampoline = _is_trampoline
_GLOBALS = globals()


def make_procedure(raw, name=None, *, qualname=None, doc=None):
    """Wrap a Scheme body in a trampoline that drives tail calls to completion."""
    name = name or getattr(raw, "__name__", "lambda")
    code = _trampoline_code(
        name,
        qualname or getattr(raw, "__qualname__", name),
        getattr(raw, "__doc__", None) if doc is None else doc,
    )
    wrapper = FunctionType(code, _GLOBALS, name, closure=(CellType(raw),))
    wrapper._scheme_trampoline_code = code
    wrapper._scheme_raw = raw
    return wrapper


# The trampoline's code for each compiled procedure, by the identity of the
# procedure's own code: the closures made at one place in the source share it.
_sites = {}
_SITES_LIMIT = 1 << 14


def trampolined(raw):
    """The procedure for a compiled body that can return a pending tail call.

    The compiler decorates such a `def` with this. A body that makes no tail
    call is used as it is.
    """
    source = raw.__code__
    site = _sites.get(id(source))
    if site is None or site[0] is not source:
        if len(_sites) >= _SITES_LIMIT:
            _sites.clear()
        # The entry keeps `source` alive, so its identity stays its own.
        site = _sites[id(source)] = (
            source,
            _trampoline_code(source.co_name, source.co_qualname, raw.__doc__),
        )
    code = site[1]
    wrapper = FunctionType(code, _GLOBALS, source.co_name, None, (CellType(raw),))
    wrapper._scheme_trampoline_code = code
    wrapper._scheme_raw = raw
    return wrapper


_INITIAL_TAG = object()


class _NamedLetBinding:
    """An invocation's strong reference to the tag and its shared assignment slot."""

    __slots__ = ("procedure", "assigned")

    def __init__(self, procedure, assigned):
        self.procedure = procedure
        self.assigned = assigned

    def __getitem__(self, index):
        value = self.assigned[index]
        return self.procedure if value is _INITIAL_TAG else value

    def __setitem__(self, index, value):
        self.assigned[index] = value


def named_let_procedure(raw, qualname, doc):
    """Bind the named-let tag on entry, keeping the procedure itself acyclic."""
    assigned = [_INITIAL_TAG]

    def invoke(*args):
        # The active call or pending TailCall owns the procedure at entry.
        # An escaping Scheme closure keeps the binding (and procedure) alive.
        return raw(_NamedLetBinding(procedure_ref(), assigned), *args)

    procedure = make_procedure(invoke, qualname, doc=doc, qualname=qualname)
    procedure_ref = ref(procedure)
    return procedure


def run_do(step, *args):
    """Drive a loop whose iterations each need variables of their own.

    The step returns a tuple of the next iteration's arguments, or a one-item
    list containing the exit value (which can itself be a pending tail call).
    """
    result = step(*args)
    while type(result) is tuple:
        result = step(*result)
    return result[0]


def procedure_q(obj):
    return callable(obj)


def _apply_raw(procedure, *args):
    if not args:
        raise TypeError("apply requires a final argument list")
    from ocotillo.runtime.pairs import list_to_py

    *leading, rest = args
    trailing, _ = list_to_py(rest)
    return TailCall(procedure, *leading, *trailing)


apply = make_procedure(_apply_raw, "apply")


# ---------------------------------------------------------------------------
# Multiple values
# ---------------------------------------------------------------------------


class Values:
    """Zero or several values in flight to a `call-with-values` consumer."""

    __slots__ = ("items",)

    def __init__(self, items):
        self.items = tuple(items)

    def __eq__(self, other):
        return isinstance(other, Values) and self.items == other.items

    def __repr__(self):
        return f"Values{self.items!r}"


def values(*items):
    if len(items) == 1:
        return items[0]
    return Values(items)


def _call_with_values_raw(producer, consumer):
    result = producer()
    if result.__class__ is Values:
        return TailCall(consumer, *result.items)
    return TailCall(consumer, result)


call_with_values = make_procedure(_call_with_values_raw, "call-with-values")


def values_list(producer, required, has_rest):
    """The values `producer` returns, checked against `define-values` formals."""

    result = producer()
    items = result.items if result.__class__ is Values else (result,)
    if len(items) < required or (not has_rest and len(items) > required):
        expected = f"at least {required}" if has_rest else str(required)
        raise TypeError(f"define-values expected {expected} values, got {len(items)}")
    return items


# ---------------------------------------------------------------------------
# Escape continuations
# ---------------------------------------------------------------------------


class ContinuationError(RuntimeError):
    """Raised when a continuation can't be resumed under escape-only semantics."""


# What tells the stack that is running from the others: its thread, until
# `mark_stack` has been called.
_stack_identity = threading.get_ident


class ContinuationInvoked(BaseException):
    """Unwinds the Python stack to the `call_cc` that owns `continuation`.

    This derives from `BaseException` so ordinary `except Exception` handlers in
    Python libraries don't swallow a Scheme escape.
    """

    def __init__(self, continuation, value):
        super().__init__()
        self.continuation = continuation
        self.value = value


class Continuation:
    """Escape-only continuation captured by `call/cc`."""

    __slots__ = ("active", "thread")

    __name__ = "continuation"

    def __init__(self):
        self.active = True
        # The stack its `call/cc` is on: an escape must unwind to there.
        self.thread = _stack_identity()

    def __call__(self, *items):
        if not self.active:
            raise ContinuationError(
                "re-entrant continuations are not supported: "
                "this continuation's call/cc has already returned"
            )
        if self.thread != _stack_identity() and self.thread not in getattr(
            _state, "callers", ()
        ):
            # A thread running for the one that captured the continuation
            # (see `adopt_dynamic_environment`) can invoke it too.
            raise ContinuationError(
                "a continuation can only be invoked on the thread that captured it"
                if self.thread.__class__ is int
                else "a continuation can only be invoked on the stack that captured it"
            )
        raise ContinuationInvoked(self, values(*items))

    def __repr__(self):
        state = "active" if self.active else "expired"
        return f"<continuation {state}>"


def call_cc(procedure):
    continuation = Continuation()
    try:
        return procedure(continuation)
    except ContinuationInvoked as signal:
        if signal.continuation is continuation:
            return signal.value
        raise
    finally:
        continuation.active = False


def dynamic_wind(before, thunk, after):
    before()
    try:
        return thunk()
    finally:
        after()


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

_state = threading.local()

# Set on exceptions that already went through the handler stack, so enclosing
# `with-exception-handler` and `guard` frames don't deliver them a second time.
_DELIVERED = "_scheme_delivered"


class SchemeRaise(Exception):
    """Python carrier for a raised Scheme object that isn't an exception."""

    def __init__(self, payload):
        super().__init__(payload)
        self.payload = payload

    @property
    def reason(self):
        return self.payload


class SchemeError(Exception):
    """Error object created by Scheme `error`."""

    def __init__(self, message, irritants=()):
        super().__init__(message, irritants)
        self.message = message
        self.irritants = irritants

    def __str__(self):
        parts = [str(self.message), *(repr(item) for item in self.irritants)]
        return " ".join(parts)


def _scheme_list(items):
    from ocotillo.runtime.pairs import py_to_list

    return py_to_list(tuple(items))


def current_handlers():
    """Return the current thread's handler stack, innermost last."""

    return getattr(_state, "handlers", ())


def install_handlers(handlers):
    """Replace the current thread's handler stack (used when starting threads)."""

    _state.handlers = tuple(handlers)


def _payload(error):
    return error.payload if isinstance(error, SchemeRaise) else error


def _uncaught(obj):
    error = obj if isinstance(obj, BaseException) else SchemeRaise(obj)
    try:
        setattr(error, _DELIVERED, True)
    except (AttributeError, TypeError):
        pass
    return error


def _call_innermost_handler(obj):
    handlers = current_handlers()
    _state.handlers = handlers[:-1]
    try:
        return handlers[-1](obj)
    finally:
        _state.handlers = handlers


def _raise_secondary(obj):
    # A handler returned from a non-continuable raise. R7RS raises a secondary
    # exception in the handler's dynamic environment, i.e. with the outer
    # handlers installed.
    handlers = current_handlers()
    _state.handlers = handlers[:-1]
    try:
        raise_(
            SchemeError(
                "exception handler returned from non-continuable raise",
                _scheme_list((obj,)),
            )
        )
    finally:
        _state.handlers = handlers


def _raise_outside(obj, continuable):
    """Raise `obj` where the thread's own handler stack has run out."""
    outer = getattr(_state, "outer", None)
    if outer is None:
        raise _uncaught(obj)
    # The thread runs for a caller that waits for it (see
    # `adopt_dynamic_environment`), so the caller's handlers come next.
    _state.handlers, _state.outer = outer
    try:
        return raise_continuable(obj) if continuable else raise_(obj)
    finally:
        _state.handlers, _state.outer = (), outer


def raise_(obj):
    if not current_handlers():
        return _raise_outside(obj, False)
    _call_innermost_handler(obj)
    _raise_secondary(obj)


def raise_continuable(obj):
    if not current_handlers():
        return _raise_outside(obj, True)
    return _call_innermost_handler(obj)


def _default_exception_handler(obj):
    raise _uncaught(obj)


def current_exception_handler():
    handlers, outer = current_handlers(), getattr(_state, "outer", None)
    while not handlers and outer is not None:
        handlers, outer = outer
    return handlers[-1] if handlers else _default_exception_handler


def with_exception_handler(handler, thunk):
    handlers = current_handlers()
    _state.handlers = (*handlers, handler)
    try:
        return thunk()
    except Exception as error:
        if getattr(error, _DELIVERED, False):
            raise
        # A Python-level error (for example a TypeError from a primitive) that
        # never went through `raise`. The stack has already unwound to here, so
        # deliver it as a non-continuable raise.
        _state.handlers = (*handlers, handler)
        _call_innermost_handler(error)
        _raise_secondary(error)
    finally:
        _state.handlers = handlers


class _GuardSignal(BaseException):
    def __init__(self, token, payload):
        super().__init__()
        self.token = token
        self.payload = payload


GUARD_NO_MATCH = object()


def guard_(handler, thunk):
    """Run `thunk`; on a raise, unwind here and call `handler` with the object.

    `handler` returns `GUARD_NO_MATCH` when none of the guard clauses applied, in
    which case the object is re-raised to the outer handlers.
    """

    token = object()

    def guard_handler(obj):
        raise _GuardSignal(token, obj)

    handlers = current_handlers()
    _state.handlers = (*handlers, guard_handler)
    try:
        return thunk()
    except _GuardSignal as signal:
        if signal.token is not token:
            raise
        payload = signal.payload
    except Exception as error:
        if getattr(error, _DELIVERED, False):
            raise
        payload = _payload(error)
    finally:
        _state.handlers = handlers

    result = handler(payload)
    if result is GUARD_NO_MATCH:
        return raise_continuable(payload)
    return result


def error(message, *irritants):
    raise_(SchemeError(message, _scheme_list(irritants)))


def error_object_q(obj):
    return isinstance(obj, Exception)


def error_object_message(obj):
    if isinstance(obj, SchemeError):
        return obj.message
    return str(obj)


def error_object_irritants(obj):
    if isinstance(obj, SchemeError):
        return obj.irritants
    args = getattr(obj, "args", ())
    if args and string_q(args[0]):
        args = args[1:]
    return _scheme_list(args)


def file_error_q(obj):
    return isinstance(obj, OSError)


def read_error_q(obj):
    return isinstance(obj, SyntaxError)


# ---------------------------------------------------------------------------
# Parameters
# ---------------------------------------------------------------------------


class Parameter:
    """R7RS parameter object with per-thread `parameterize` bindings."""

    __name__ = "parameter"

    def __init__(self, value, converter=None):
        self.converter = converter
        self.value = converter(value) if converter is not None else value
        self._local = threading.local()

    def _stack(self):
        stack = getattr(self._local, "stack", None)
        if stack is None:
            stack = self._local.stack = []
        return stack

    def __call__(self):
        stack = getattr(self._local, "stack", None)
        return stack[-1] if stack else self.value

    def __repr__(self):
        return f"<parameter {self()!r}>"


def make_parameter(value, converter=None):
    return Parameter(value, converter)


def parameterize_(thunk, *bindings):
    """Run `thunk` with each `(parameter, value)` pair in `bindings` bound."""

    converted = []
    for parameter, value in bindings:
        if not isinstance(parameter, Parameter):
            raise TypeError(
                f"parameterize expected a parameter object, got {parameter!r}"
            )
        if parameter.converter is not None:
            value = parameter.converter(value)
        converted.append((parameter, value))
    return run_with_parameter_bindings(thunk, converted)


def run_with_parameter_bindings(thunk, bindings):
    """Install already-converted bindings for the dynamic extent of thunk."""
    pushed = []
    outer = getattr(_state, "bindings", None)
    _state.bindings = (outer, bindings)
    try:
        for parameter, value in bindings:
            parameter._stack().append(value)
            pushed.append(parameter)
        return thunk()
    finally:
        for parameter in reversed(pushed):
            parameter._stack().pop()
        _state.bindings = outer


def binding(parameter, value):
    return (parameter, value)


# ---------------------------------------------------------------------------
# Running for another thread
# ---------------------------------------------------------------------------


def _marked_stack_identity():
    return getattr(_state, "stack", None) or threading.get_ident()


def running_stack():
    """What stands for the stack that is running: its thread, or its mark."""
    return _stack_identity()


def mark_stack(identity):
    """Tell the stack that is running from the others on its thread.

    This is for a Python that switches between stacks on one thread, as
    Pyodide does, where a thread's identifier doesn't say which of them is
    running. `identity` stands for the stack from here on, in what
    `dynamic_environment` says of it and for a continuation captured on it.
    With None the stack is the thread's own again.

    The mark is kept in a thread-local value, so this needs each stack to
    have its own: Pyodide swaps the Python thread state when it switches.
    """
    global _stack_identity
    _stack_identity = _marked_stack_identity
    _state.stack = identity


class DynamicEnvironment:
    """What `dynamic_environment` saw of a thread, for another to adopt."""

    __slots__ = ("threads", "handlers", "adopted", "bindings")

    def __init__(self, threads=(), handlers=None, adopted=(), bindings=None):
        # The thread, then the threads that wait for it, nearest first.
        self.threads = threads
        # `(handler stack, the same of the thread it runs for)`, or None.
        self.handlers = handlers
        # The `(parameter, value)` bindings it adopted itself, outermost first.
        self.adopted = adopted
        # Its own bindings, as `parameterize_` keeps them.
        self.bindings = bindings


_NO_ENVIRONMENT = DynamicEnvironment()


def dynamic_environment():
    """The calling thread's handlers, parameter bindings and identity."""
    handlers = current_handlers()
    outer = getattr(_state, "outer", None)
    return DynamicEnvironment(
        (_stack_identity(), *getattr(_state, "callers", ())),
        (handlers, outer) if handlers or outer is not None else None,
        getattr(_state, "adopted", ()),
        getattr(_state, "bindings", None),
    )


def environment_parameter_bindings(environment):
    """Flatten inherited and local binding frames, outermost first."""
    frames = []
    frame = environment.bindings
    while frame is not None:
        frame, bindings = frame
        frames.append(bindings)
    return (
        *environment.adopted,
        *(binding for bindings in reversed(frames) for binding in bindings),
    )


def capture_parameter_bindings():
    """Snapshot the active parameter bindings, without invoking converters.

    Only bindings are inherited by independent workers, not continuation
    identities or the delegation of control used by coroutine generators.
    Values themselves remain ordinary shared Scheme objects.
    """
    return environment_parameter_bindings(dynamic_environment())


def adopt_dynamic_environment(environment=_NO_ENVIRONMENT):
    """Run the calling thread within `environment` from here on.

    This is for a thread that runs on behalf of another which waits for it,
    as the body of a coroutine does for its caller. The handlers and bindings
    the thread installs itself stay innermost. Outside them come those of
    `environment`, in place of any adopted before: an object nothing in the
    thread handles is raised to the environment's handlers, a parameter
    nothing in the thread binds has the environment's value, and a
    continuation captured in the environment's thread can be invoked.

    The environment's thread must not run until the calling thread has handed
    control back to it or adopted another environment.
    """
    _state.callers = environment.threads
    _state.outer = environment.handlers
    source = (environment.adopted, environment.bindings)
    previous = getattr(_state, "adopted_from", None)
    if previous is not None and previous[0] is source[0] and previous[1] is source[1]:
        return
    adopted = environment_parameter_bindings(environment)
    # Each parameter's stack holds the adopted values beneath the thread's own.
    for parameter, _ in getattr(_state, "adopted", ()):
        del parameter._stack()[0]
    for parameter, value in reversed(adopted):
        parameter._stack().insert(0, value)
    _state.adopted = adopted
    _state.adopted_from = source


def case_lambda(arities, *procedures):
    """Dispatch to the first matching clause through the tail-call trampoline."""
    clauses = tuple(zip(arities, procedures, strict=True))

    def dispatch(*args):
        count = len(args)
        for (required, variadic), procedure in clauses:
            if count == required or (variadic and count > required):
                return TailCall(procedure, *args)
        raise TypeError(f"case-lambda: no clause accepts {count} arguments")

    return make_procedure(dispatch, "case-lambda")
