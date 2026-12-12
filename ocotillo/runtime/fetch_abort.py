"""Interruptible connections for Fetch requests with an explicit abort signal."""

from __future__ import annotations

import math
import socket
import sys
import threading
import time
import weakref
from numbers import Real
from contextlib import suppress
from http.client import HTTPException

import urllib3
from urllib3.connection import HTTPConnection, HTTPSConnection

from ocotillo.runtime.fetch_body import FetchError
from ocotillo.runtime.pairs import list_to_py


class AbortError(FetchError):
    """An operation was cancelled."""


class TimeoutError(AbortError):
    """An elapsed-time cancellation deadline was reached."""


# A single graph lock orders concurrent aborts and subscriptions. Never hold it
# while waiting for body readers or acquiring their source locks.
_GRAPH_LOCK = threading.RLock()


class AbortSignal:
    """One-shot cancellation shared by requests and their body readers."""

    def __init__(self):
        self.condition = threading.Condition(_GRAPH_LOCK)
        self._cause = None
        self._parents = ()
        self._dependents = weakref.WeakSet()
        self.active = set()
        self.bodies = weakref.WeakSet()

    @property
    def aborted(self):
        with self.condition:
            return self._cause is not None

    def _exception(self):
        if self._cause is TimeoutError:
            return TimeoutError("fetch deadline expired")
        return AbortError("fetch aborted")

    def check(self):
        with self.condition:
            if self._cause is not None:
                raise self._exception()

    def abort(self, cause=AbortError):
        # Mark the entire dependency graph and interrupt its connections before
        # discarding bodies. Otherwise an abort waiting on a dependent reader
        # could prevent propagation of the very cancellation that unblocks it.
        work = [self]
        cleanup = []
        with self.condition:
            while work:
                signal = work.pop()
                if signal._cause is not None:
                    continue
                signal._cause = cause
                signal.condition.notify_all()
                work.extend(signal._dependents)
                signal._dependents.clear()
                for parent in signal._parents:
                    parent._dependents.discard(signal)
                signal._parents = ()
                for connection in signal.active:
                    connection.interrupt()
                cleanup.extend((body, signal) for body in signal.bodies)
        for body, signal in cleanup:
            body.discard(signal._exception())

    def track(self, source):
        with self.condition:
            if self._cause is None:
                self.bodies.add(source)
                return
        source.discard(self._exception())
        self.check()


def any_signal(signals):
    parents = tuple(list_to_py(signals)[0])
    if not all(isinstance(signal, AbortSignal) for signal in parents):
        raise TypeError("abort-signal-any expects a list of abort signals")
    result = AbortSignal()
    with result.condition:
        for parent in parents:
            if parent._cause is not None:
                result._cause = parent._cause
                return result
        result._parents = parents
        for parent in parents:
            parent._dependents.add(result)
    return result


def timeout_signal(seconds):
    if isinstance(seconds, bool) or not isinstance(seconds, Real) or seconds < 0:
        raise ValueError("expected a finite nonnegative real timeout in seconds")
    try:
        duration = float(seconds)
    except OverflowError as error:
        raise ValueError("timeout exceeds the platform's clock range") from error
    if not math.isfinite(duration):
        raise ValueError("expected a finite nonnegative real timeout in seconds")
    signal = AbortSignal()
    if duration == 0:
        signal.abort(TimeoutError)
        return signal
    if sys.platform == "emscripten":
        raise FetchError("live timeout signals are not supported in the browser")
    deadline = time.monotonic() + duration
    if not math.isfinite(deadline):
        raise ValueError("timeout exceeds the platform's clock range")

    # The timer must not keep an otherwise unreachable signal alive.
    ref = weakref.ref(signal)

    def schedule():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            current = ref()
            if current is not None:
                current.abort(TimeoutError)
            return
        timer = threading.Timer(min(remaining, threading.TIMEOUT_MAX), schedule)
        timer.daemon = True
        # Keep the timer alive through the callback, but cancel it when the
        # signal is collected. Detach completed timers to avoid retaining them.
        current = ref()
        if current is None:
            return
        finalizer = weakref.finalize(current, timer.cancel)
        def fire():
            finalizer.detach()
            schedule()
        timer.function = fire
        timer.start()

    schedule()
    return signal


class _Connection:
    """A dedicated connection whose socket can be interrupted without pool reuse."""

    def __init__(self, signal, url):
        self.signal = signal
        self.url = url
        cls = HTTPSConnection if url.scheme == "https" else HTTPConnection
        self.connection = cls(url.connection_host, url.port, timeout=None)
        self.socket = None
        self.error = None

    def interrupt(self):
        if self.socket is not None:
            with suppress(OSError):
                self.socket.shutdown(socket.SHUT_RDWR)

    def _connect(self):
        # The caller can leave even while the OS resolver or TLS setup blocks.
        # This worker only connects. The requesting thread sends the HTTP data.
        try:
            self.connection.connect()
        except Exception as error:
            self.error = error
        with self.signal.condition:
            if self.signal.aborted:
                self.connection.close()
            else:
                self.socket = self.connection.sock
            self.signal.condition.notify_all()

    def request(self, method, fields, body):
        with self.signal.condition:
            self.signal.check()
            self.signal.active.add(self)
            threading.Thread(target=self._connect, daemon=True).start()
            self.signal.condition.wait_for(
                lambda: (
                    self.signal.aborted
                    or self.socket is not None
                    or self.error is not None
                )
            )
            self.signal.check()
            if self.error is not None:
                raise self.error
        self.signal.check()
        # An arbitrary upload port may itself block. Check the signal between
        # chunks without transferring ownership or closing that source port.
        if body is not None and not isinstance(body, bytes):
            body = self._checked_upload(body)
        self.connection.request(
            method, self.url.request_target, body, fields, preload_content=False
        )
        return self.connection.getresponse()

    def _checked_upload(self, body):
        for chunk in body:
            self.signal.check()
            yield chunk
        self.signal.check()

    def close(self):
        with self.signal.condition:
            self.signal.active.discard(self)
            if self.socket is not None or self.error is not None:
                self.connection.close()


def open_response(stack, signal, method, url, fields, body):
    if sys.platform == "emscripten":
        signal.check()
        raise FetchError("live cancellation is not supported in the browser")
    connection = _Connection(signal, url)
    stack.callback(connection.close)
    try:
        raw = connection.request(method, fields, body)
    except (HTTPException, urllib3.exceptions.HTTPError, OSError) as error:
        signal.check()
        raise FetchError(f"request failed: {error}") from error
    stack.callback(raw.close)
    signal.check()
    return raw
