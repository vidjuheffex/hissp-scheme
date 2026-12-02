"""Interruptible connections for Fetch requests with an explicit abort signal."""

from __future__ import annotations

import socket
import threading
import weakref
from contextlib import suppress
from http.client import HTTPException

import urllib3
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.util import parse_url

from hissp_scheme.runtime.fetch_body import FetchError


class AbortError(FetchError):
    """The request's controller aborted the operation."""


class AbortSignal:
    """One-shot cancellation shared by requests and their body readers."""

    def __init__(self):
        self.condition = threading.Condition()
        self.aborted = False
        self.active = set()
        self.bodies = weakref.WeakSet()

    def check(self):
        if self.aborted:
            raise AbortError("fetch aborted")

    def abort(self):
        with self.condition:
            self.aborted = True
            self.condition.notify_all()
            for connection in self.active:
                connection.interrupt()
            bodies = list(self.bodies)
        for body in bodies:
            body.discard(AbortError("fetch aborted"))

    def track(self, source):
        with self.condition:
            if not self.aborted:
                self.bodies.add(source)
                return
        source.discard(AbortError("fetch aborted"))
        self.check()


class _Connection:
    """A dedicated connection whose socket can be interrupted without pool reuse."""

    def __init__(self, signal, url):
        self.signal = signal
        self.url = parse_url(url)
        cls = HTTPSConnection if self.url.scheme == "https" else HTTPConnection
        self.connection = cls(self.url.host.strip("[]"), self.url.port, timeout=30)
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
        self.connection.timeout = None
        self.connection.request(
            method, self.url.request_uri, body, fields, preload_content=False
        )
        return self.connection.getresponse()

    def close(self):
        with self.signal.condition:
            self.signal.active.discard(self)
            if self.socket is not None or self.error is not None:
                self.connection.close()


def open_response(stack, signal, method, url, fields, body):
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
