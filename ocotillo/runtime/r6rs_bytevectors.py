"""R6RS bytevector operations over Ocotillo's canonical ``bytearray`` type."""

from __future__ import annotations

import struct
import sys

from ocotillo.runtime.bytevectors import _require_bytevector, _require_byte
from ocotillo.runtime.pairs import py_to_list, list_to_py


def endianness(value):
    from ocotillo.runtime.symbols import string_to_symbol

    value = getattr(value, "name", value)
    if value not in ("big", "little"):
        raise ValueError(f"endianness expected 'big' or 'little', got {value!r}")
    return string_to_symbol(value)


def native_endianness():
    from ocotillo.runtime.symbols import string_to_symbol

    return string_to_symbol(sys.byteorder)


def bytevector_equal(a, b):
    return _require_bytevector(a, "bytevector=?") == _require_bytevector(
        b, "bytevector=?"
    )


def bytevector_fill_bang(bv, fill):
    bv = _require_bytevector(bv, "bytevector-fill!")
    if not (
        isinstance(fill, int) and not isinstance(fill, bool) and -128 <= fill <= 255
    ):
        raise ValueError(
            "bytevector-fill!: fill must be an integer from -128 through 255"
        )
    bv[:] = bytes([fill & 255]) * len(bv)
    return False


def bytevector_copy_bang(source, source_start, target, target_start, count):
    source = _require_bytevector(source, "bytevector-copy!")
    target = _require_bytevector(target, "bytevector-copy!")
    if not (
        isinstance(count, int)
        and not isinstance(count, bool)
        and isinstance(source_start, int)
        and not isinstance(source_start, bool)
        and isinstance(target_start, int)
        and not isinstance(target_start, bool)
        and count >= 0
        and 0 <= source_start <= len(source) - count
        and 0 <= target_start <= len(target) - count
    ):
        raise IndexError("bytevector-copy!: invalid source or target range")
    # Snapshot before writing so overlapping copies have memmove semantics.
    target[target_start : target_start + count] = source[
        source_start : source_start + count
    ]
    return False


def bytevector_to_u8_list(bv):
    return py_to_list(_require_bytevector(bv, "bytevector->u8-list"))


def u8_list_to_bytevector(items):
    values, tail = list_to_py(items)
    if tail != ():
        raise TypeError("u8-list->bytevector: expected a proper list")
    return bytearray(_require_byte(x, "u8-list->bytevector") for x in values)


def bytevector_to_integer_list(bv, order, size, signed=False):
    bv = _require_bytevector(bv, "bytevector->integer-list")
    order = _check_order_size(order, size)
    if len(bv) % size:
        raise ValueError("bytevector length must be a multiple of the element size")
    return py_to_list(
        [int.from_bytes(bv[i : i + size], order, signed=signed)
         for i in range(0, len(bv), size)]
    )


def integer_list_to_bytevector(items, order, size, signed=False):
    order = _check_order_size(order, size)
    result = bytearray()
    for item in items:
        if not isinstance(item, int) or isinstance(item, bool):
            raise TypeError("integer-list->bytevector: expected exact integers")
        result.extend(item.to_bytes(size, order, signed=signed))
    return result


def _order_name(order):
    """Accept Scheme endianness symbols and their Python string spellings."""
    order = getattr(order, "name", order)
    if order not in ("big", "little"):
        raise ValueError(f"invalid endianness: {order!r}")
    return order


def _check_order_size(order, size):
    order = _order_name(order)
    if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
        raise ValueError("size must be a positive exact integer")
    return order


def integer_ref(bv, index, order, size, signed=False):
    bv = _require_bytevector(bv, "bytevector integer-ref")
    order = _check_order_size(order, size)
    if not isinstance(index, int) or index < 0 or index + size > len(bv):
        raise IndexError("bytevector integer-ref: index out of range")
    return int.from_bytes(bv[index : index + size], order, signed=signed)


def integer_set(bv, index, value, order, size, signed=False):
    bv = _require_bytevector(bv, "bytevector integer-set!")
    order = _check_order_size(order, size)
    if not isinstance(index, int) or index < 0 or index + size > len(bv):
        raise IndexError("bytevector integer-set!: index out of range")
    if not isinstance(value, int) or isinstance(value, bool):
        raise TypeError("bytevector integer-set!: expected an exact integer")
    bv[index : index + size] = value.to_bytes(size, order, signed=signed)
    return False


def float_ref(bv, index, order, width):
    bv = _require_bytevector(bv, "bytevector float-ref")
    order = _order_name(order)
    if index < 0 or index + width > len(bv):
        raise IndexError("bytevector float-ref: invalid order or index")
    fmt = ("<" if order == "little" else ">") + ("f" if width == 4 else "d")
    return struct.unpack(fmt, bv[index : index + width])[0]


def float_set(bv, index, value, order, width):
    bv = _require_bytevector(bv, "bytevector float-set!")
    order = _order_name(order)
    if index < 0 or index + width > len(bv):
        raise IndexError("bytevector float-set!: invalid order or index")
    fmt = ("<" if order == "little" else ">") + ("f" if width == 4 else "d")
    bv[index : index + width] = struct.pack(fmt, value)
    return False


def string_to_utf16(text, order="big"):
    from ocotillo.runtime.text import string_text

    order = _order_name(order)
    if order not in ("big", "little"):
        raise ValueError("invalid endianness")
    return bytearray(
        string_text(text, "string->utf16").encode(
            "utf-16-be" if order == "big" else "utf-16-le"
        )
    )


def string_to_utf32(text, order="big"):
    from ocotillo.runtime.text import string_text

    order = _order_name(order)
    if order not in ("big", "little"):
        raise ValueError("invalid endianness")
    return bytearray(
        string_text(text, "string->utf32").encode(
            "utf-32-be" if order == "big" else "utf-32-le"
        )
    )


def _decode_unicode(bv, encoding, order, mandatory):
    from ocotillo.runtime.text import MutableString

    raw = bytes(_require_bytevector(bv, "utf decode"))
    order = _order_name(order)
    if order not in ("big", "little"):
        raise ValueError("invalid endianness")
    prefix = {
        "utf-16": (b"\xfe\xff", b"\xff\xfe"),
        "utf-32": (b"\x00\x00\xfe\xff", b"\xff\xfe\x00\x00"),
    }[encoding]
    bom_order = None
    if not mandatory:
        for candidate, marker in (("big", prefix[0]), ("little", prefix[1])):
            if raw.startswith(marker):
                bom_order = candidate
                raw = raw[len(marker) :]
                break
    actual = bom_order or order
    return MutableString(
        raw.decode(encoding + ("-be" if actual == "big" else "-le"), errors="replace")
    )


def utf16_to_string(bv, order="big", mandatory=False):
    return _decode_unicode(bv, "utf-16", order, mandatory)


def utf32_to_string(bv, order="big", mandatory=False):
    return _decode_unicode(bv, "utf-32", order, mandatory)
