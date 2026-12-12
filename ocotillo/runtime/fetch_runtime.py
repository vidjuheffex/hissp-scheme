"""HTTP transport and binary response ports for (net fetch)."""

from __future__ import annotations

import io
import re
import sys
from contextlib import ExitStack
from http.client import HTTPException

import urllib3
from urllib3.util.url import _encode_target
from ocotillo.runtime.pairs import Pair, list_to_py, py_to_list

from ocotillo.runtime import fetch_abort, fetch_form, ports
from ocotillo.runtime.fetch_body import BodyPort, FetchError
from ocotillo.runtime.fetch_url import (
    http_url_string as http_url_string,
    parse_http_url as parse_http_url,
    resolve_http_url,
)
from ocotillo.runtime.control_runtime import Parameter
from ocotillo.runtime.srfi180_runtime import (
    JsonError as JsonError,
    json_read as json_read,
    read_json_body,
)
from ocotillo.runtime.text import string_q
from ocotillo.runtime.symbols import Symbol, string_to_symbol

_pool = urllib3.PoolManager()
_TOKEN = re.compile(r"[!#$%&'*+.^_~|\x60a-zA-Z0-9-]+")
_REDIRECTS = {301, 302, 303, 307, 308}
_BODY_HEADERS = (
    "content-encoding",
    "content-language",
    "content-location",
    "content-type",
)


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

    
def validate_configuration(key, value):
    if key.name == "redirect":
        return _redirect_mode(value)
    if key.name == "max-response-bytes" and value is False:
        return False
    return _nonnegative(value)


def _header_name(name):
    if not string_q(name) or not _TOKEN.fullmatch(str(name)):
        raise ValueError("invalid HTTP header name")
    return str(name).lower()


def _header_value(value):
    if not string_q(value) or re.search(r"[\x00-\x08\x0a-\x1f\x7f]", str(value)):
        raise ValueError("invalid HTTP header value")
    value = str(value)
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


def header_contains(fields, name):
    return _header_name(name) in fields


def header_values(fields, name):
    return py_to_list(fields.getlist(_header_name(name)))


def header_alist(fields):
    return py_to_list(Pair(k.lower(), v) for k, v in fields.items())


def method_name(method):
    if not string_q(method) or not _TOKEN.fullmatch(str(method)):
        raise ValueError("invalid HTTP request method")
    method = str(method)
    if method.upper() in ("CONNECT", "TRACE", "TRACK"):
        raise ValueError("forbidden Fetch request method")
    if method.upper() in ("DELETE", "GET", "HEAD", "OPTIONS", "POST", "PUT"):
        return method.upper()
    return method


def payload(method, body, fields):
    """Snapshot an upload and supply the inferred Content-Type when available."""
    if body is False:
        return False
    if method in ("GET", "HEAD"):
        raise ValueError(f"{method} requests cannot have a body")
    mime = None
    if isinstance(body, fetch_form.FormData):
        if "content-type" in fields:
            raise ValueError("form-data generates its own Content-Type")
        data, mime = body.encode()
        fields["content-type"] = mime
    elif string_q(body):
        fields.setdefault("content-type", "text/plain;charset=UTF-8")
        data = body.encode("utf-8")
    elif isinstance(body, bytearray):
        data = bytes(body)
    elif ports.binary_port_q(body) and ports.input_port_open_q(body):
        # The caller owns the upload port, including its Scheme peek buffer.
        return BodyPort.open(lambda n: ports._read(body, n), lambda: None)
    else:
        raise TypeError(
            "expected a string, bytevector, form data, or open binary input port"
        )
    stream = io.BytesIO(data)
    return BodyPort.open(stream.read, stream.close, replay=data, multipart_type=mime)


def validate_payload(method, body, fields):
    if body is False:
        return
    if method in ("GET", "HEAD"):
        raise ValueError(f"{method} requests cannot have a body")
    if body.multipart_type is not None:
        if fields.getlist("content-type") != [body.multipart_type]:
            raise ValueError("form-data Content-Type must match the generated boundary")


def _response_port(raw, resources, limit, signal):
    remaining = limit

    read_some = raw.read1

    def read(size):
        nonlocal remaining, read_some
        if remaining is not False:
            size = min(size, remaining + 1)
        try:
            try:
                data = read_some(size, decode_content=True)
            except NotImplementedError:
                # urllib3's response in a browser (Emscripten) has no read1.
                # The browser has the whole body by then, so read won't wait.
                read_some = raw.read
                data = read_some(size, decode_content=True)
        except (urllib3.exceptions.HTTPError, OSError) as error:
            if signal is not None:
                signal.check()
            raise FetchError(f"could not read response body: {error}") from error
        if signal is not None:
            signal.check()
        if remaining is not False:
            if len(data) > remaining:
                raise FetchError("decoded response exceeds fetch-max-response-bytes")
            remaining -= len(data)
        return data

    port = BodyPort.open(read, resources.close, signal=signal)
    if signal is not None:
        signal.track(port.source)
    return port


def send(url, method, fields, body, signal, received,
         redirect=None, hops=None, size=None):
    """Fetch headers and transfer ownership of the final connection to its body."""
    fields = fields.copy()
    for name in ("host", "content-length", "transfer-encoding"):
        if name in fields:
            raise ValueError(f"the Fetch transport sets the {name} header")
    fields.setdefault("accept", "*/*")
    # A browser sends its own Accept-Encoding and refuses a page's.
    if sys.platform != "emscripten":
        fields.setdefault(
            "accept-encoding", "identity" if "range" in fields else "gzip, deflate"
        )
    mode, limit, size_limit = (
        (redirect_mode() if redirect is None else _redirect_mode(redirect)).name,
        redirect_limit() if hops is None else _nonnegative(hops),
        max_response_bytes() if size is None else size,
    )
    signal = None if signal is False else signal
    if signal is not None:
        signal.check()
    with ExitStack() as request:
        upload = None
        streamed = False
        if body is not False:
            upload = request.enter_context(body.upload())
            streamed = not isinstance(upload, bytes)
        redirects = 0
        while True:
            # Port zero is valid URL metadata, but never substitute a default port.
            if url.port == 0:
                raise FetchError("cannot connect to HTTP port zero")
            with ExitStack() as transport:
                if signal is None:
                    try:
                        # The pool API rewrites some valid WHATWG targets.
                        # Retain pooling only when its encoding step is a no-op.
                        if _encode_target(url.request_target) == url.request_target:
                            pool = _pool.connection_from_host(
                                url.host, port=url.port, scheme=url.scheme
                            )
                            raw = pool.urlopen(
                                method,
                                url.request_target,
                                body=upload,
                                headers=fields,
                                redirect=False,
                                retries=False,
                                preload_content=False,
                            )
                            transport.callback(raw.release_conn)
                        else:
                            # Use the same lower-level connection API as cancellation.
                            cls = (urllib3.connection.HTTPSConnection
                                   if url.scheme == "https"
                                   else urllib3.connection.HTTPConnection)
                            connection = cls(url.connection_host, url.port, timeout=None)
                            transport.callback(connection.close)
                            # urllib3 injects its browser connection classes in Pyodide.
                            target = (url.response_url if sys.platform == "emscripten"
                                      else url.request_target)
                            connection.request(
                                method, target, upload, fields, preload_content=False
                            )
                            raw = connection.getresponse()
                    except (HTTPException, urllib3.exceptions.HTTPError, OSError) as error:
                        raise FetchError(f"request failed: {error}") from error
                    transport.callback(raw.close)
                else:
                    raw = fetch_abort.open_response(
                        transport, signal, method, url, fields, upload
                    )
                locations = raw.headers.getlist("location")
                if raw.status in _REDIRECTS and mode == "error":
                    raise FetchError("redirect disallowed by fetch-redirect-mode")
                if raw.status not in _REDIRECTS or mode == "manual" or not locations:
                    port = False
                    if method != "HEAD" and raw.status not in (101, 103, 204, 205, 304):
                        port = _response_port(
                            raw, transport.pop_all(), size_limit, signal
                        )
                        transport.callback(port.close)
                    response = received(
                        url.response_url, raw.status, raw.reason, redirects > 0, raw.headers, port
                    )
                    if port is not False:
                        transport.pop_all()  # The Scheme response now owns the port.
                    return response

                if redirects >= limit:
                    raise FetchError("redirect limit exceeded")
                if len(locations) != 1:
                    raise FetchError("redirect has multiple Location fields")
                if streamed and raw.status != 303:
                    raise FetchError(
                        "cannot follow this redirect with a streamed request body"
                    )
                try:
                    target = resolve_http_url(url, locations[0])
                except (TypeError, ValueError) as error:
                    raise FetchError("invalid redirect URL") from error
                if url.origin != target.origin:
                    for name in ("authorization", "cookie", "proxy-authorization"):
                        fields.pop(name, None)
                if (raw.status in (301, 302) and method == "POST") or (
                    raw.status == 303 and method not in ("HEAD", "GET")
                ):
                    method, upload, streamed = "GET", None, False
                    for name in _BODY_HEADERS:
                        fields.pop(name, None)
                url = target
                redirects += 1


def clone_body(port):
    return False if port is False else port.clone()


def body_form(port, fields):
    data = body_bytevector(port)
    try:
        return fetch_form.decode_form(data, fields.get("content-type"))
    except (TypeError, ValueError) as error:
        raise FetchError(f"invalid form body: {error}") from error


def body_used(port):
    return port is not False and (port.used or port.closed)


def body_bytevector(port):
    return bytearray() if port is False else bytearray(port.consume())


def body_text(port):
    return "" if port is False else port.consume().decode("utf-8-sig", errors="replace")


def body_json(port):
    return read_json_body(body_text(port))
