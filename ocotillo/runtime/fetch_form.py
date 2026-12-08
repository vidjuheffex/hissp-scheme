"""Ordered FormData entries and HTTP body encoding for (net fetch)."""

from __future__ import annotations

import re
from email import policy
from email.message import Message
from email.parser import BytesHeaderParser
from urllib.parse import parse_qsl

from ocotillo.runtime.text import string_q
from ocotillo.runtime.pairs import Pair, py_to_list
from urllib3.fields import RequestField
from urllib3.filepost import encode_multipart_formdata


class FormFile:
    """An immutable snapshot of an uploaded file."""

    def __init__(self, name, data, content_type="application/octet-stream"):
        if not string_q(name) or not isinstance(data, bytearray):
            raise TypeError("make-form-file expects a filename and a bytevector")
        if not string_q(content_type) or not re.fullmatch(
            r"[ -~]+", str(content_type)
        ):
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
        self.entries[:] = [(k, v) for k, v in self.entries if k != name]

    def get(self, name):
        return next((v for k, v in self.entries if k == name), False)

    def values(self, name):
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
        return encode_multipart_formdata(fields)


def _field_parameter(part, key):
    value = part.get_param(key, header="content-disposition")
    if value is None:
        return None
    return re.sub(r"%(0d|0a|22)", lambda m: chr(int(m[1], 16)), value, flags=re.I)


def decode_form(data, content_type):
    """Parse a consumed response body using its declared form encoding."""
    result = FormData()
    header = Message()
    header["content-type"] = content_type or ""
    mime = header.get_content_type()
    if mime == "application/x-www-form-urlencoded":
        result.entries = parse_qsl(
            data.decode("utf-8", "replace"), keep_blank_values=True
        )
        return result
    boundary = header.get_boundary()
    if mime != "multipart/form-data" or not boundary:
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
            if part.get_content_disposition() != "form-data" or name is None:
                raise ValueError("invalid multipart field")
            value = data[end + 4 : match.start()]
            # Only an explicit filename makes this field a file. Content-Type's
            # optional name parameter has no such meaning in HTTP forms.
            filename = _field_parameter(part, "filename")
            if filename is None:
                value = value.decode("utf-8", "replace")
            else:
                value = FormFile(
                    filename,
                    bytearray(value),
                    str(part.get("content-type", "text/plain")),
                )
            result.append(name, value)
        if match["last"]:
            return result
        start = match.end()
    raise ValueError("missing closing multipart boundary")
