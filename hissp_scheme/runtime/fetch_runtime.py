"""HTTP transport and binary response ports for (net fetch)."""

from __future__ import annotations

import io
import re
import threading
from urllib.parse import urljoin

import urllib3
from scheme_pairs import Pair, list_to_py, py_to_list
from urllib3.util import parse_url

from hissp_scheme.runtime import ports
from hissp_scheme.runtime.control_runtime import Parameter
from hissp_scheme.runtime.srfi180_runtime import JsonError, json_read
from hissp_scheme.runtime.symbols import Symbol, string_to_symbol

_pool = urllib3.PoolManager()
_TOKEN = re.compile(r"[!#$%&'*+.^_~|\x60a-zA-Z0-9-]+")
_CHUNK = 64 * 1024
_REDIRECTS = {301, 302, 303, 307, 308}
_BODY_HEADERS = (
    "content-encoding",
    "content-language",
    "content-location",
    "content-type",
)


class FetchError(Exception):
    """A network, redirect, or response body consumption error."""


def fetch_error_q(obj):
    return isinstance(obj, FetchError)


def _redirect_mode(mode):
    if not isinstance(mode, Symbol) or mode.name not in ("follow", "error", "manual"):
        raise ValueError("fetch-redirect-mode expects 'follow, 'error, or 'manual")
    return mode


def _nonnegative(value):
    if type(value) is not int or value < 0:
        raise ValueError("expected a nonnegative exact integer")
    return value


redirect_mode = Parameter(string_to_symbol("follow"), _redirect_mode)
redirect_limit = Parameter(20, _nonnegative)
max_response_bytes = Parameter(
    False, lambda n: False if n is False else _nonnegative(n)
)


def _header_name(name):
    if type(name) is not str or not _TOKEN.fullmatch(name):
        raise ValueError("invalid HTTP header name")
    return name.lower()


def _header_value(value):
    if type(value) is not str or re.search(r"[\x00-\x08\x0a-\x1f\x7f]", value):
        raise ValueError("invalid HTTP header value")
    value.encode("latin-1")
    return value.strip(" \t")


def make_fields(entries=()):
    fields = urllib3.HTTPHeaderDict()
    for entry in list_to_py(entries)[0]:
        if not isinstance(entry, Pair):
            raise TypeError("expected an association list of header name/value pairs")
        header_append(fields, entry.car, entry.cdr)
    return fields


def header_append(fields, name, value):
    fields.add(_header_name(name), _header_value(value))


def header_set(fields, name, value):
    fields[_header_name(name)] = _header_value(value)


def header_delete(fields, name):
    fields.pop(_header_name(name), None)


def header_ref(fields, name):
    return fields.get(_header_name(name), False)


def header_values(fields, name):
    return py_to_list(fields.getlist(_header_name(name)))


def header_alist(fields):
    return py_to_list(Pair(k.lower(), v) for k, v in fields.items())


def http_url(url):
    """Normalize an absolute HTTP(S) URL for the transport."""
    if type(url) is not str:
        raise TypeError("expected a URL string")
    parsed = parse_url(url)
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.host
        or parsed.auth is not None
    ):
        raise ValueError(
            "expected an absolute HTTP(S) URL without embedded credentials"
        )
    return parsed._replace(fragment=None).url


def method_name(method):
    if type(method) is not str or not _TOKEN.fullmatch(method):
        raise ValueError("invalid HTTP request method")
    if method.upper() in ("CONNECT", "TRACE", "TRACK"):
        raise ValueError("forbidden Fetch request method")
    if method.upper() in ("DELETE", "GET", "HEAD", "OPTIONS", "POST", "PUT"):
        return method.upper()
    return method


class _Upload:
    """A caller-owned binary port that can be sent once."""

    def __init__(self, port):
        self.port = port
        self.lock = threading.Lock()

    def open(self):
        with self.lock:
            if self.port is None:
                raise FetchError("cannot replay a binary input port request body")
            port, self.port = self.port, None
        # Scheme peek-u8 may have already buffered the first byte.
        return iter(lambda: ports._read(port, _CHUNK), b"")


def payload(method, body):
    if body is False:
        return None
    if method in ("GET", "HEAD"):
        raise ValueError(f"{method} requests cannot have a body")
    if type(body) is str:
        return body.encode("utf-8")
    if isinstance(body, bytearray):
        return bytes(body)
    if ports.binary_port_q(body) and ports.input_port_open_q(body):
        return _Upload(body)
    raise TypeError("expected a string, bytevector, or open binary input port")


def _release(raw):
    try:
        raw.close()
    finally:
        raw.release_conn()


class _ResponsePort(io.BufferedIOBase):
    """Single-pass binary port enforcing the limit on decoded bytes."""

    def __init__(self, raw, limit):
        super().__init__()
        self.raw_response = raw
        self.remaining = None if limit is False else limit
        self.used = False
        self.lock = threading.RLock()

    def readable(self):
        return True

    def _release(self):
        if self.raw_response is not None:
            raw, self.raw_response = self.raw_response, None
            _release(raw)

    def close(self):
        with self.lock:
            self._release()
            ports._take_pending(self)
            super().close()

    def _chunk(self, size):
        if self.raw_response is None:
            return b""
        if self.remaining is not None:
            size = min(size, self.remaining + 1)
        try:
            data = self.raw_response.read1(size, decode_content=True)
            if self.remaining is not None:
                if len(data) > self.remaining:
                    raise FetchError(
                        "decoded response exceeds fetch-max-response-bytes"
                    )
                self.remaining -= len(data)
            if not data:
                self._release()
            return data
        except (urllib3.exceptions.HTTPError, OSError) as error:
            self.close()
            raise FetchError(f"could not read response body: {error}") from error
        except BaseException:
            self.close()
            raise

    def read(self, size=-1):
        with self.lock:
            if self.closed:
                raise FetchError("response body port is closed")
            if size == 0:
                return b""
            self.used = True
            if size is None or size < 0:
                return b"".join(iter(lambda: self._chunk(_CHUNK), b""))
            return self._chunk(size)

    def consume(self):
        with self.lock:
            if self.used or self.closed:
                raise FetchError("response body has already been consumed or closed")
            with self:
                return self.read()


def _origin(url):
    parsed = parse_url(url)
    port = parsed.port
    if port is None:
        port = 443 if parsed.scheme == "https" else 80
    return parsed.scheme, parsed.host, port


def send(url, method, fields, body, received):
    """Fetch one response, handing the final transport to a Scheme response record."""
    fields = fields.copy()
    for name in ("host", "content-length", "transfer-encoding"):
        if name in fields:
            raise ValueError(f"the Fetch transport sets the {name} header")
    fields.setdefault("accept", "*/*")
    fields.setdefault(
        "accept-encoding", "identity" if "range" in fields else "gzip, deflate"
    )
    mode, limit, size_limit = (
        redirect_mode().name,
        redirect_limit(),
        max_response_bytes(),
    )
    redirects = 0
    while True:
        upload = body.open() if isinstance(body, _Upload) else body
        try:
            raw = _pool.urlopen(
                method,
                url,
                body=upload,
                headers=fields,
                redirect=False,
                retries=False,
                preload_content=False,
            )
        except (urllib3.exceptions.HTTPError, OSError) as error:
            raise FetchError(f"request failed: {error}") from error

        try:
            locations = raw.headers.getlist("location")
            if raw.status in _REDIRECTS and mode == "error":
                raise FetchError("redirect disallowed by fetch-redirect-mode")
            if raw.status not in _REDIRECTS or mode == "manual" or not locations:
                port = False
                if method != "HEAD" and raw.status not in (101, 103, 204, 205, 304):
                    port = _ResponsePort(raw, size_limit)
                result = received(
                    url, raw.status, raw.reason, redirects > 0, raw.headers, port
                )
                if port is not False:
                    raw = None  # The response port now owns the connection.
                return result

            if redirects >= limit:
                raise FetchError("redirect limit exceeded")
            if len(locations) != 1:
                raise FetchError("redirect has multiple Location fields")
            if isinstance(body, _Upload) and raw.status != 303:
                raise FetchError(
                    "cannot follow this redirect with a streamed request body"
                )
            try:
                target = http_url(urljoin(url, locations[0]))
            except (ValueError, urllib3.exceptions.LocationParseError) as error:
                raise FetchError("invalid redirect URL") from error
            if _origin(url) != _origin(target):
                for name in ("authorization", "cookie", "proxy-authorization"):
                    fields.pop(name, None)
            if (raw.status in (301, 302) and method == "POST") or (
                raw.status == 303 and method not in ("HEAD", "GET")
            ):
                method, body = "GET", None
                for name in _BODY_HEADERS:
                    fields.pop(name, None)
            url = target
            redirects += 1
        finally:
            if raw is not None:
                _release(raw)


def body_used(port):
    return port is not False and (port.used or port.closed)


def body_bytevector(port):
    return bytearray() if port is False else bytearray(port.consume())


def body_text(port):
    return "" if port is False else port.consume().decode("utf-8-sig", errors="replace")


def body_json(port):
    with io.StringIO(body_text(port)) as text:
        value = json_read(text)
        if value is ports.EOF:
            raise JsonError("empty JSON response body")
        ch = ports.read_char(text)
        while ch in (" ", "\t", "\r", "\n"):
            ch = ports.read_char(text)
        if ch is not ports.EOF:
            raise JsonError("extra data after JSON response")
        return value
