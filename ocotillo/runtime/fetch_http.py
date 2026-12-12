"""HTTP/1.1 transport details and bounded content decoding for Fetch."""

from __future__ import annotations

import http.client
import socket
import sys
import threading
import zlib
from contextlib import suppress

import urllib3
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool

from ocotillo.runtime.fetch_body import CHUNK, FetchError


class _FinalResponse(http.client.HTTPResponse):
    """Skip informational responses on the same buffered connection.

    CPython's ordinary HTTPResponse skips 100 but not other interim responses.
    Reading a new response object would lose bytes already buffered with a 103.
    """

    def __init__(self, sock, *args, **kwargs):
        self._interrupt_lock = threading.Lock()
        self._shutdown = sock.shutdown
        super().__init__(sock, *args, **kwargs)

    def _read_status(self):
        while True:
            version, status, reason = super()._read_status()
            if not 100 <= status < 200 or status == 101:
                return version, status, reason
            http.client.parse_headers(self.fp)

    def _close_conn(self):
        with self._interrupt_lock:
            super()._close_conn()

    def interrupt(self):
        # Pool reuse happens only after this response's file is closed.
        # Synchronize with that transition so lookahead cannot shut down
        # a socket that has already been returned to another request.
        with self._interrupt_lock:
            if self.fp is not None:
                with suppress(OSError):
                    self._shutdown(socket.SHUT_RDWR)


class HTTPConnection(urllib3.connection.HTTPConnection):
    response_class = _FinalResponse


class HTTPSConnection(urllib3.connection.HTTPSConnection):
    response_class = _FinalResponse


class _HTTPPool(HTTPConnectionPool):
    ConnectionCls = HTTPConnection


class _HTTPSPool(HTTPSConnectionPool):
    ConnectionCls = HTTPSConnection


def pool_manager():
    manager = urllib3.PoolManager()
    if sys.platform != "emscripten":
        manager.pool_classes_by_scheme = {"http": _HTTPPool, "https": _HTTPSPool}
    return manager


def connection_class(scheme):
    if sys.platform == "emscripten":
        return (urllib3.connection.HTTPSConnection if scheme == "https"
                else urllib3.connection.HTTPConnection)
    return HTTPSConnection if scheme == "https" else HTTPConnection


def interrupt_response(raw):
    original = getattr(raw, "_original_response", None)
    if isinstance(original, _FinalResponse):
        original.interrupt()


def _decoded_chunks(chunks, coding):
    """Decode one HTTP content coding, requiring an actual compressed EOF.

    Gzip can contain multiple consecutive members. Deflate as defined by
    HTTP uses a zlib wrapper. Limit every intermediate output chunk, even
    when several content codings are stacked.
    """
    gzip = coding in ("gzip", "x-gzip")
    decoder = None
    completed = False
    for data in chunks:
        while data:
            if decoder is None:
                if completed and not gzip:
                    raise FetchError("trailing bytes after deflate stream")
                decoder = zlib.decompressobj(16 + zlib.MAX_WBITS if gzip else zlib.MAX_WBITS)
            try:
                output = decoder.decompress(data, CHUNK)
            except zlib.error as error:
                raise FetchError(f"invalid {coding} response body") from error
            if decoder.eof:
                data = decoder.unused_data
                decoder = None
                completed = True
            else:
                data = decoder.unconsumed_tail
            if output:
                yield output
    if decoder is not None or not completed:
        raise FetchError(f"incomplete {coding} response body")


def body_reader(raw):
    """Read exposed HTTP body bytes, without changing received headers."""
    browser = sys.platform == "emscripten"
    read_some = raw.read1

    def wire_read(size):
        nonlocal read_some
        try:
            return read_some(size, decode_content=browser)
        except NotImplementedError:
            # Pyodide's buffered response adapter has no read1.
            read_some = raw.read
            return read_some(size, decode_content=browser)

    if browser:
        # Browser networking has already applied content decoding.
        return wire_read
    codings = tuple(c.strip().lower() for c in
                    raw.headers.get("content-encoding", "").split(",") if c.strip())
    if not codings or any(c not in ("gzip", "x-gzip", "deflate", "identity") for c in codings):
        return wire_read
    codings = tuple(c for c in codings if c != "identity")
    if not codings:
        return wire_read

    chunks = iter(lambda: wire_read(CHUNK), b"")
    for coding in reversed(codings):
        chunks = _decoded_chunks(chunks, coding)
    pending = b""

    def read(size):
        nonlocal pending
        if not pending:
            pending = next(chunks, b"")
        data, pending = pending[:size], pending[size:]
        return data

    return read
