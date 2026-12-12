"""HTTP/1.1 transport details and bounded content decoding for Fetch."""

from __future__ import annotations

import http.client
import re
import socket
import sys
import threading
import zlib
from contextlib import suppress

import urllib3
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool

from ocotillo.runtime.fetch_body import CHUNK, FetchError


# Match the standard library's line and field-section limits. A physical
# continuation line counts against the same limit as an ordinary field.
_MAX_LINE = 65536
_MAX_FIELDS = 100
_TOKEN = rb"[!#$%&'*+.^_\x60|~0-9A-Za-z-]++"
_FIELD_NAME = re.compile(_TOKEN)
_FIELD_VALUE = re.compile(rb"[\t\x20-\x7e\x80-\xff]*")
_DECIMAL = re.compile(r"[0-9]+")
_QUOTED = rb'"(?:[\t\x20-\x21\x23-\x5b\x5d-\x7e\x80-\xff]|\\[\t\x20-\x7e\x80-\xff])*+"'
_CHUNK_LINE = re.compile(
    rb"([0-9A-Fa-f]++)(?:[ \t]*+;[ \t]*+" + _TOKEN
    + rb"(?:[ \t]*+=[ \t]*+(?:" + _TOKEN + rb"|" + _QUOTED + rb"))?)*+\r\n"
)


def _line(fp, kind):
    line = fp.readline(_MAX_LINE + 1)
    if len(line) > _MAX_LINE:
        raise http.client.LineTooLong(kind)
    return line


def _field_section(fp, *, trailer=False):
    """Parse complete HTTP field lines without MIME's permissive recovery."""
    fields = []
    for _ in range(_MAX_FIELDS + 1):
        line = _line(fp, "HTTP field line")
        if line == b"\r\n" or (not trailer and line == b"\n"):
            break
        if line.endswith(b"\r\n"):
            line = line[:-2]
        elif not trailer and line.endswith(b"\n"):
            # RFC 9112 permits bare LF for the initial field section.
            line = line[:-1]
        else:
            raise http.client.HTTPException("incomplete HTTP field section")

        if line.startswith((b" ", b"\t")):
            if not fields or not _FIELD_VALUE.fullmatch(line):
                raise http.client.HTTPException("invalid folded HTTP field")
            # A recipient must replace obsolete line folding with spaces.
            name, value = fields[-1]
            fields[-1] = (name, value.rstrip(b" \t") + b" " + line.lstrip(b" \t"))
        else:
            name, colon, value = line.partition(b":")
            if not colon or not _FIELD_NAME.fullmatch(name) or not _FIELD_VALUE.fullmatch(value):
                raise http.client.HTTPException("invalid HTTP field line")
            fields.append((name, value))
    else:
        raise http.client.HTTPException("too many HTTP field lines")

    message = http.client.HTTPMessage()
    for name, value in fields:
        message[name.decode("ascii")] = value.strip(b" \t").decode("latin-1")
    return message


def _list_members(values):
    # HTTP recipients ignore empty list elements, including those from
    # intermediaries combining repeated field lines.
    return [part for value in values for member in value.split(",")
            if (part := member.strip(" \t"))]


def _content_length(values):
    if not values:
        return None
    parts = _list_members(values)
    if not parts or any(not _DECIMAL.fullmatch(part) for part in parts):
        raise http.client.HTTPException("invalid Content-Length")
    lengths = {part.lstrip("0") or "0" for part in parts}
    if len(lengths) != 1:
        raise http.client.HTTPException("conflicting Content-Length values")
    try:
        return int(lengths.pop())
    except ValueError as error:
        raise http.client.HTTPException("Content-Length exceeds parser limits") from error


class _FinalResponse(http.client.HTTPResponse):
    """Strict HTTP/1.1 framing over the standard library's buffered socket.

    Read interim and final headers from the same file, validate framing before
    urllib3 sees it, and require a complete chunked terminator and trailer
    section. Keep CPython's streaming body I/O and connection lifecycle.
    """

    def __init__(self, sock, *args, **kwargs):
        self._interrupt_lock = threading.Lock()
        self._shutdown = sock.shutdown
        super().__init__(sock, *args, **kwargs)

    def begin(self):
        if self.headers is not None:
            return
        while True:
            version, status, reason = self._read_status()
            headers = _field_section(self.fp)
            if not 100 <= status < 200 or status == 101:
                break

        self.code = self.status = status
        self.reason = reason.strip()
        if version in ("HTTP/1.0", "HTTP/0.9"):
            self.version = 10
        elif version.startswith("HTTP/1."):
            self.version = 11
        else:
            raise http.client.UnknownProtocol(version)
        self.headers = self.msg = headers

        lengths = headers.get_all("Content-Length", [])
        transfer = headers.get_all("Transfer-Encoding", [])
        if lengths and transfer:
            raise http.client.HTTPException("conflicting Content-Length and Transfer-Encoding")
        length = _content_length(lengths)

        # HEAD and 304 may carry metadata describing a hypothetical body.
        # Regardless of that metadata, these statuses cannot carry content.
        bodyless = (self._method == "HEAD" or 100 <= status < 200
                    or status in (204, 304))
        self.chunked = False
        self.chunk_left = None
        if transfer:
            if self.version != 11:
                raise http.client.HTTPException("Transfer-Encoding requires HTTP/1.1")
            if not bodyless:
                if [part.lower() for part in _list_members(transfer)] != ["chunked"]:
                    raise http.client.HTTPException("unsupported or invalid Transfer-Encoding")
                self.chunked = True

        # Do not use int() on the first Content-Length field as CPython does:
        # a legal list of identical values has a known, fixed body length.
        self.length = 0 if bodyless else length
        self.will_close = self._check_close()
        if not self.chunked and self.length is None:
            self.will_close = True

    def read1(self, n=-1):
        data = super().read1(n)
        if not data and n != 0 and not self.chunked and self.length not in (None, 0):
            # urllib3 also checks lengths, but its own parser may treat valid
            # comma lists with empty elements as unspecified.
            raise http.client.IncompleteRead(b"", self.length)
        return data

    def _read_next_chunk_size(self):
        match = _CHUNK_LINE.fullmatch(_line(self.fp, "chunk size"))
        if not match:
            raise http.client.HTTPException("invalid chunk size or extension")
        return int(match[1], 16)

    def _read_and_discard_trailer(self):
        # Trailers are not exposed as response headers. They still require a
        # complete, syntactically valid field section and final CRLF.
        _field_section(self.fp, trailer=True)

    def _get_chunk_left(self):
        if not self.chunk_left:
            if self.chunk_left == 0 and self._safe_read(2) != b"\r\n":
                raise http.client.HTTPException("invalid chunk data delimiter")
            self.chunk_left = self._read_next_chunk_size()
            if self.chunk_left == 0:
                self._read_and_discard_trailer()
                self._close_conn()
                self.chunk_left = None
        return self.chunk_left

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
