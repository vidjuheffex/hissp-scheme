"""Character repertoires and lossless UTF-8 percent encoding for SRFI 275."""

from __future__ import annotations

from bisect import bisect_right
import re
from string import ascii_letters, digits

from ocotillo.runtime.control_runtime import SchemeError
from ocotillo.runtime.srfi14_runtime import (
    CharSet, FULL, char_set_complement, char_set_union, string_to_char_set,
)
from ocotillo.runtime.text import Character, MutableString, string_text

GEN_DELIMS = string_to_char_set(":/?#[]@")
SUB_DELIMS = string_to_char_set("!$&'()*+,;=")
RESERVED = char_set_union(GEN_DELIMS, SUB_DELIMS)
URI_UNRESERVED = string_to_char_set(ascii_letters + digits + "-._~")
SCHEME = string_to_char_set(ascii_letters + digits + "+-.")
URI = char_set_union(RESERVED, URI_UNRESERVED)

# RFC 3987 section 2.2, expressed as half-open Unicode scalar ranges.
UCSCHAR = CharSet((
    0xA0, 0xD800, 0xF900, 0xFDD0, 0xFDF0, 0xFFF0,
    *(n for plane in range(1, 14) for n in (plane << 16, (plane << 16) + 0xFFFE)),
    0xE1000, 0xEFFFE,
))
IRI_PRIVATE = CharSet((0xE000, 0xF900, 0xF0000, 0xFFFFE, 0x100000, 0x10FFFE))
IRI_UNRESERVED = char_set_union(URI_UNRESERVED, UCSCHAR)
IRI = char_set_union(RESERVED, IRI_UNRESERVED, IRI_PRIVATE)
PATH = char_set_union(URI, UCSCHAR)
PATH_SEGMENT = char_set_union(
    URI_UNRESERVED, SUB_DELIMS, UCSCHAR, string_to_char_set(":?#[]@")
)


def _component_sets(unreserved, private=None):
    reg_name = char_set_union(unreserved, SUB_DELIMS)
    userinfo = char_set_union(reg_name, string_to_char_set(":"))
    segment = char_set_union(userinfo, string_to_char_set("@"))
    fragment = char_set_union(segment, string_to_char_set("/?"))
    query = char_set_union(fragment, private) if private is not None else fragment
    return dict(user=userinfo, host=reg_name, segment=segment, query=query,
                fragment=fragment)


URI_COMPONENTS = _component_sets(URI_UNRESERVED)
IRI_COMPONENTS = _component_sets(IRI_UNRESERVED, IRI_PRIVATE)
DEFAULT_ESCAPE = char_set_complement(IRI_UNRESERVED)
_HEX = re.compile(r"[0-9A-Fa-f]{2}")
_ASCII_LOWER = str.maketrans(ascii_letters[26:], ascii_letters[:26])


def contains(cset, char):
    if not isinstance(cset, CharSet):
        raise TypeError("expected an SRFI 14 character set")
    return bool(bisect_right(cset.boundaries, ord(char)) % 2)


def fail(who, message, *irritants):
    raise SchemeError(f"{who}: {message}", irritants)


def escape(char):
    return "".join(f"%{octet:02X}" for octet in char.encode("utf-8"))


def _escaped_character(text, start, who, offset):
    """Consume one encoded Unicode scalar, retaining its escaped spelling."""
    octets = bytearray()
    i = start
    expected = 1
    while len(octets) < expected:
        if i + 2 >= len(text) or text[i] != "%" or not _HEX.fullmatch(text[i + 1:i + 3]):
            fail(who, "invalid or incomplete percent escape", Character(text[i]) if i < len(text) else "%", offset + i)
        octet = int(text[i + 1:i + 3], 16)
        octets.append(octet)
        if len(octets) == 1:
            if octet < 0x80:
                expected = 1
            elif 0xC2 <= octet <= 0xDF:
                expected = 2
            elif 0xE0 <= octet <= 0xEF:
                expected = 3
            elif 0xF0 <= octet <= 0xF4:
                expected = 4
            else:
                fail(who, "invalid leading UTF-8 octet", octet, offset + i)
        i += 3
    try:
        decoded = octets.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        fail(who, "invalid UTF-8 percent encoding", octets[exc.start], offset + start + 3 * exc.start)
    return decoded, "".join(f"%{b:02X}" for b in octets), i


def component(text, allowed, who, *, encode=False, normalize=False, lowercase=False, offset=0):
    """Validate, escape or normalize one component without interpreting delimiters."""
    chunks = []
    i = 0
    while i < len(text):
        char = text[i]
        if char == "%":
            decoded, encoded, i = _escaped_character(text, i, who, offset)
            if normalize and contains(allowed, decoded) and not contains(RESERVED, decoded):
                chunks.append(decoded.translate(_ASCII_LOWER) if lowercase else decoded)
            else:
                chunks.append(encoded)
            continue
        if contains(allowed, char):
            chunks.append(char.translate(_ASCII_LOWER) if lowercase else char)
        elif encode or normalize:
            chunks.append(escape(char))
        else:
            fail(who, "character not permitted in component", Character(char), offset + i)
        i += 1
    return "".join(chunks)


def encode_string(value, chars=DEFAULT_ESCAPE):
    text = string_text(value, "encode-string")
    if not isinstance(chars, CharSet):
        fail("encode-string", "not a character set", chars)
    return MutableString("".join(escape(c) if c == "%" or contains(chars, c) else c for c in text))


def decode_string(value, chars=FULL):
    text = string_text(value, "decode-string")
    if not isinstance(chars, CharSet):
        fail("decode-string", "not a character set", chars)
    out = []
    i = 0
    while i < len(text):
        if text[i] == "%":
            decoded, encoded, i = _escaped_character(text, i, "decode-string", 0)
            out.append(decoded if contains(chars, decoded) else encoded)
        else:
            out.append(text[i])
            i += 1
    return MutableString("".join(out))

URI_USERINFO = URI_COMPONENTS["user"]
URI_REG_NAME = URI_COMPONENTS["host"]
URI_SEGMENT = URI_COMPONENTS["segment"]
URI_QUERY = URI_COMPONENTS["query"]
URI_FRAGMENT = URI_COMPONENTS["fragment"]
IRI_USERINFO = IRI_COMPONENTS["user"]
IRI_REG_NAME = IRI_COMPONENTS["host"]
IRI_SEGMENT = IRI_COMPONENTS["segment"]
IRI_QUERY = IRI_COMPONENTS["query"]
IRI_FRAGMENT = IRI_COMPONENTS["fragment"]
