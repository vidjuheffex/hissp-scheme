"""Ordered FormData entries and HTTP body encoding for (net fetch)."""

from __future__ import annotations

import re
from email import policy
from email.parser import BytesHeaderParser
from urllib.parse import unquote_to_bytes

from ocotillo.runtime.text import string_q, string_text
from ocotillo.runtime.pairs import Pair, py_to_list
from urllib3.fields import RequestField
from urllib3.filepost import choose_boundary, encode_multipart_formdata


_TOKEN = r"[!#$%&'*+.^_`|~0-9A-Za-z-]+"
_QUOTED = r'"(?:[\x20-\x21\x23-\x5b\x5d-\x7e]|\\[\x20-\x7e])*"'
_MEDIA_TYPE = re.compile(
    rf"{_TOKEN}/{_TOKEN}(?: *; *(?:{_TOKEN}=(?:{_TOKEN}|{_QUOTED}))?)* *"
)
_BOUNDARY = re.compile(r"[A-Za-z0-9'()+_,./:=? -]{0,69}[A-Za-z0-9'()+_,./:=?-]")
_HTTP_WS = " \t\r\n"


def _mime_type(value):
    """MIME Sniffing's parser, retaining the first valid value per parameter."""
    value = value.strip(_HTTP_WS)
    major, slash, tail = value.partition("/")
    minor, semicolon, tail = tail.partition(";")
    minor = minor.rstrip(_HTTP_WS)
    if not slash or not re.fullmatch(_TOKEN, major) or not re.fullmatch(_TOKEN, minor):
        return None
    essence = (major + "/" + minor).lower()
    params = {}
    tail = semicolon + tail
    pos = 0
    while pos < len(tail):
        pos += 1  # consume the semicolon
        while pos < len(tail) and tail[pos] in _HTTP_WS:
            pos += 1
        start = pos
        while pos < len(tail) and tail[pos] not in ";=":
            pos += 1
        name = tail[start:pos].lower()
        if pos == len(tail):
            break
        if tail[pos] == ";":
            continue
        pos += 1
        if pos < len(tail) and tail[pos] == '"':
            pos += 1
            chars = []
            while pos < len(tail):
                char = tail[pos]
                pos += 1
                if char == '"':
                    break
                if char == "\\" and pos < len(tail):
                    char = tail[pos]
                    pos += 1
                chars.append(char)
            param = "".join(chars)
            while pos < len(tail) and tail[pos] != ";":
                pos += 1
        else:
            start = pos
            while pos < len(tail) and tail[pos] != ";":
                pos += 1
            param = tail[start:pos].rstrip(_HTTP_WS)
            if not param:
                continue
        if (re.fullmatch(_TOKEN, name)
                and all(c == "\t" or 0x20 <= ord(c) <= 0x7e or 0x80 <= ord(c) <= 0xff
                        for c in param)):
            params.setdefault(name, param)
    return essence, params


def _split_values(value):
    """Separate HTTP field values without splitting quoted parameters."""
    quoted = escaped = False
    start = 0
    for i, char in enumerate(value):
        if escaped:
            escaped = False
        elif quoted and char == "\\":
            escaped = True
        elif char == '"':
            quoted = not quoted
        elif not quoted and char == ",":
            yield value[start:i]
            start = i + 1
    yield value[start:]


def _effective_type(values):
    # Fetch's extraction algorithm selects the last valid, non-wildcard
    # media type. Charset inheritance does not affect UTF-8 form parsing.
    selected = None
    for value in values:
        for part in _split_values(value):
            parsed = _mime_type(part)
            if parsed is not None and parsed[0] != "*/*":
                selected = parsed
    if selected is None:
        raise ValueError("missing or invalid form Content-Type")
    return selected


class FormFile:
    """An immutable snapshot of an uploaded file."""

    def __init__(self, name, data, content_type="application/octet-stream"):
        if not string_q(name) or not isinstance(data, bytearray):
            raise TypeError("make-form-file expects a filename and a bytevector")
        if not string_q(content_type) or not _MEDIA_TYPE.fullmatch(str(content_type)):
            raise ValueError("invalid file content type")
        self.name = str(name)
        self.data = bytes(data)
        self.content_type = str(content_type)


def _entry(name, value):
    if not string_q(name) or not (string_q(value) or isinstance(value, FormFile)):
        raise TypeError("expected a string field name and a string or form file")
    return str(name), str(value) if string_q(value) else value


class FormData:
    """An ordered sequence of text and file fields. Names may repeat."""

    def __init__(self):
        self.entries = []

    def append(self, name, value):
        self.entries.append(_entry(name, value))

    def set(self, name, value):
        entry = _entry(name, value)
        index = next(
            (i for i, (key, _) in enumerate(self.entries) if key == name),
            len(self.entries),
        )
        self.delete(name)
        self.entries.insert(index, entry)

    def delete(self, name):
        name = string_text(name, "form-data-delete!")
        self.entries[:] = [(k, v) for k, v in self.entries if k != name]

    def get(self, name):
        name = string_text(name, "form-data-ref")
        return next((v for k, v in self.entries if k == name), False)

    def values(self, name):
        name = string_text(name, "form-data-values")
        return py_to_list(v for k, v in self.entries if k == name)

    def alist(self):
        return py_to_list(Pair(k, v) for k, v in self.entries)

    def encode(self):
        fields = []
        for name, value in self.entries:
            name = re.sub(r"\r\n|[\r\n]", "\r\n", name)
            if isinstance(value, FormFile):
                field = RequestField(name, value.data, filename=value.name)
                field.make_multipart(content_type=value.content_type)
            else:
                field = RequestField(name, re.sub(r"\r\n|[\r\n]", "\r\n", value))
                field.make_multipart()
            fields.append(field)
        # A generated boundary must not occur as a delimiter within a part.
        # Excluding its entire byte spelling is a stronger, simple guarantee.
        parts = [(field.render_headers().encode("utf-8"),
                  field.data.encode("utf-8") if isinstance(field.data, str) else field.data)
                 for field in fields]
        while True:
            boundary = choose_boundary()
            marker = boundary.encode("ascii")
            if all(marker not in header and marker not in data for header, data in parts):
                return encode_multipart_formdata(fields, boundary=boundary)


def _field_parameter(part, key):
    value = part.get_param(key, header="content-disposition")
    if value is None:
        return None
    return re.sub(r"%(0d|0a|22)", lambda m: chr(int(m[1], 16)), value, flags=re.I)


def _urlencoded_component(data):
    # WHATWG URL decodes UTF-8 without BOM handling after percent-decoding.
    return unquote_to_bytes(data.replace(b"+", b" ")).decode("utf-8", "replace")


def _urlencoded_entries(data):
    """Parse URL-encoded form tuples directly from the original bytes."""
    for field in bytes(data).split(b"&"):
        if not field:
            continue
        name, _, value = field.partition(b"=")
        yield _urlencoded_component(name), _urlencoded_component(value)


def decode_form(data, content_types):
    """Parse a consumed body using the effective HTTP media type."""
    result = FormData()
    mime, params = _effective_type(content_types)
    if mime == "application/x-www-form-urlencoded":
        result.entries = list(_urlencoded_entries(data))
        return result
    boundary = params.get("boundary", "")
    if mime != "multipart/form-data" or not _BOUNDARY.fullmatch(boundary):
        raise ValueError("expected a form content type with a multipart boundary")
    # Only delimiter lines separate parts. A file may itself contain a MIME
    # message, arbitrary binary bytes, or a prefix of the outer boundary.
    delimiter = re.compile(
        rb"(?:\A|\r\n)--"
        + re.escape(boundary.encode("ascii"))
        + rb"(?P<last>--)?[ \t]*(?:\r\n|\Z)"
    )
    start = None
    for match in delimiter.finditer(data):
        if start is not None:
            end = data.find(b"\r\n\r\n", start, match.start())
            if end < 0:
                raise ValueError("missing multipart field headers")
            part = BytesHeaderParser(policy=policy.HTTP).parsebytes(
                bytes(data[start:end])
            )
            name = _field_parameter(part, "name")
            if (part.defects or len(part.get_all("content-disposition", [])) != 1
                    or part.get_content_disposition() != "form-data" or name is None):
                raise ValueError("invalid multipart field")
            value = data[end + 4 : match.start()]
            # Only an explicit filename makes this field a file. Content-Type's
            # optional name parameter has no such meaning in HTTP forms.
            filename = _field_parameter(part, "filename")
            if filename is None:
                value = value.decode("utf-8", "replace")
            else:
                types = part.get_all("content-type", [])
                if len(types) > 1:
                    raise ValueError("multiple file Content-Type fields")
                value = FormFile(filename, bytearray(value),
                                 str(types[0]) if types else "text/plain")
            result.append(name, value)
        if match["last"]:
            return result
        start = match.end()
    raise ValueError("missing closing multipart boundary")
