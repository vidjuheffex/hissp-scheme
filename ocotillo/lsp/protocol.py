"""Stdio JSON-RPC transport for the language server.

All server output is framed UTF-8 JSON-RPC; logs belong on stderr.
"""

from __future__ import annotations

import json

MAX_MESSAGE = 8 * 1024 * 1024
MAX_HEADER = 8192


class ProtocolError(ValueError):
    pass


def read_message(stream, *, max_message=MAX_MESSAGE):
    headers = {}
    size = 0
    while True:
        line = stream.readline(MAX_HEADER + 1)
        if not line:
            if not headers:
                return None
            raise ProtocolError("EOF in message headers")
        size += len(line)
        if size > MAX_HEADER or not line.endswith(b"\n"):
            raise ProtocolError("message header too large")
        if line in (b"\r\n", b"\n"):
            break
        name, sep, value = line.partition(b":")
        if not sep:
            raise ProtocolError("malformed message header")
        name = name.strip().lower()
        if name in headers:
            raise ProtocolError("duplicate message header")
        headers[name] = value.strip()
    length = headers.get(b"content-length", b"")
    if not length.isdigit() or len(length) > 10:
        raise ProtocolError("missing or invalid Content-Length")
    length = int(length)
    if not 0 < length <= max_message:
        raise ProtocolError("message exceeds size limit")
    body = stream.read(length)
    if len(body) != length:
        raise ProtocolError("EOF in message body")
    try:
        return json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeError) as error:
        raise ProtocolError("invalid JSON message") from error


def write_message(stream, message):
    body = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    stream.write(f"Content-Length: {len(body)}\r\n\r\n".encode("ascii"))
    stream.write(body)
    stream.flush()
