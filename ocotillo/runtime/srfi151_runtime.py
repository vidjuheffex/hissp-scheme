"""Unbounded, two's-complement bit operations for SRFI 151."""

from functools import reduce
from operator import and_, or_, xor

from ocotillo.runtime.base_runtime import exact_integer_q


def _integer(value):
    if not exact_integer_q(value):
        raise TypeError("bitwise operations require exact integers")
    return value


def _index(value):
    if _integer(value) < 0:
        raise ValueError("bit positions and lengths must be non-negative")
    return value


def bitwise_not(value):
    return ~_integer(value)


def bitwise_and(*values):
    return reduce(and_, map(_integer, values), -1)


def bitwise_ior(*values):
    return reduce(or_, map(_integer, values), 0)


def bitwise_xor(*values):
    return reduce(xor, map(_integer, values), 0)


def bitwise_eqv(*values):
    # Every binary equivalence complements its XOR. Folding an even number
    # of inputs (including zero) therefore complements the final XOR.
    result = bitwise_xor(*values)
    return result if len(values) % 2 else ~result


def arithmetic_shift(value, count):
    value, count = _integer(value), _integer(count)
    return value << count if count >= 0 else value >> -count


def bit_count(value):
    value = _integer(value)
    return (value if value >= 0 else ~value).bit_count()


def integer_length(value):
    value = _integer(value)
    return (value if value >= 0 else ~value).bit_length()


def bit_set(index, value):
    return bool((_integer(value) >> _index(index)) & 1)


def copy_bit(index, value, boolean):
    if type(boolean) is not bool:
        raise TypeError("copy-bit requires a boolean")
    mask = 1 << _index(index)
    value = _integer(value)
    return value | mask if boolean else value & ~mask


def first_set_bit(value):
    value = _integer(value)
    return (value & -value).bit_length() - 1


def _field_mask(start, end):
    width = _index(end) - _index(start)
    if width < 0:
        raise ValueError("bit field end must be at least its start")
    return (1 << width) - 1


def bit_field(value, start, end):
    mask = _field_mask(start, end)
    return (_integer(value) >> start) & mask


def bit_field_replace(dest, source, start, end):
    mask = _field_mask(start, end)
    return (_integer(dest) & ~(mask << start)) | ((_integer(source) & mask) << start)


def bit_field_rotate(value, count, start, end):
    field = bit_field(value, start, end)
    count = _integer(count)
    width = end - start
    if width == 0:
        return value
    shift = count % width
    rotated = (field << shift) | (field >> (width - shift))
    return bit_field_replace(value, rotated, start, end)


def bit_field_reverse(value, start, end):
    field = bit_field(value, start, end)
    width = end - start
    if width == 0:
        return value
    # Pad to the field's declared width before reversing; reversing the
    # minimal representation alone loses the field's leading zero bits.
    reversed_field = int(format(field, f"0{width}b")[::-1], 2)
    return bit_field_replace(value, reversed_field, start, end)


def _low_bits(value, length):
    for _ in range(length):
        yield bool(value & 1)
        value >>= 1


def bits_to_vector(value, length=None):
    if _integer(value) < 0:
        raise ValueError("bits->vector and bits->list require a non-negative integer")
    width = value.bit_length() if length is None else _index(length)
    return list(_low_bits(value, width))


def bits(*booleans):
    result = 0
    for index, boolean in enumerate(booleans):
        if type(boolean) is not bool:
            raise TypeError("expected a boolean in bit sequence")
        if boolean:
            result |= 1 << index
    return result


def bitwise_fold(proc, seed, value):
    if not callable(proc):
        raise TypeError("bitwise-fold requires a procedure")
    for bit in _low_bits(value, integer_length(value)):
        seed = proc(bit, seed)
    return seed


def bitwise_for_each(proc, value):
    if not callable(proc):
        raise TypeError("bitwise-for-each requires a procedure")
    for bit in _low_bits(value, integer_length(value)):
        proc(bit)


def bitwise_unfold(stop, mapper, successor, seed):
    if not all(map(callable, (stop, mapper, successor))):
        raise TypeError("bitwise-unfold requires three procedures")
    result = 0
    index = 0
    while stop(seed) is False:
        if mapper(seed) is not False:
            result |= 1 << index
        seed = successor(seed)
        index += 1
    return result


def make_bitwise_generator(value):
    value = _integer(value)

    def next_bit():
        nonlocal value
        bit = bool(value & 1)
        value >>= 1
        return bit

    return next_bit
