"""SRFI 133 ordinary vectors (Python lists, not Scheme Pair lists).

Contracts follow the final specification, including errata through 2024-01-26:
https://srfi.schemers.org/srfi-133/srfi-133.html
R7RS-small operations are re-exported unchanged by the Scheme library.
"""

from ocotillo.runtime.control_runtime import Values, values
from ocotillo.runtime.pairs import _require_vector, list_to_py, py_to_list


def _vector(value):
    return _require_vector(value, "SRFI 133")


def _procedure(proc):
    if not callable(proc):
        raise TypeError("SRFI 133 expected a procedure")


def _bounds(vec, start, end):
    _vector(vec)
    end = len(vec) if end is None else end
    if (
        type(start) is not int
        or type(end) is not int
        or not 0 <= start <= end <= len(vec)
    ):
        raise IndexError("SRFI 133: invalid vector range")
    return start, end


def _length(length):
    if type(length) is not int or length < 0:
        raise ValueError("SRFI 133 expected a nonnegative exact integer length")
    return length


def _parallel(proc, vectors, *, equal=False):
    _procedure(proc)
    if not vectors:
        raise TypeError("SRFI 133 expected at least one vector")
    lengths = [len(_vector(vec)) for vec in vectors]
    if equal and any(length != lengths[0] for length in lengths):
        raise ValueError("SRFI 133 expected vectors of equal length")
    return min(lengths)


def _unfold(proc, vec, start, end, seeds, right=False):
    _procedure(proc)
    start, end = _bounds(vec, start, end)
    count = len(seeds) + 1
    indices = range(end - 1, start - 1, -1) if right else range(start, end)
    for index in indices:
        result = proc(index, *seeds)
        items = result.items if isinstance(result, Values) else (result,)
        if len(items) != count:
            raise ValueError("vector-unfold: callback returned wrong number of values")
        vec[index] = items[0]
        seeds = items[1:]


def vector_unfold(proc, length, *seeds):
    vec = [False] * _length(length)
    _unfold(proc, vec, 0, length, seeds)
    return vec


def vector_unfold_right(proc, length, *seeds):
    vec = [False] * _length(length)
    _unfold(proc, vec, 0, length, seeds, right=True)
    return vec


def vector_unfold_bang(proc, vec, start, end, *seeds):
    _unfold(proc, vec, start, end, seeds)


def vector_unfold_right_bang(proc, vec, start, end, *seeds):
    _unfold(proc, vec, start, end, seeds, right=True)


def vector_reverse_copy(vec, start=0, end=None):
    start, end = _bounds(vec, start, end)
    return vec[start:end][::-1]


def vector_concatenate(vectors):
    result = []
    for vec in list_to_py(vectors)[0]:
        result.extend(_vector(vec))
    return result


def vector_append_subvectors(*triples):
    if len(triples) % 3:
        raise TypeError("vector-append-subvectors expected vector/start/end triples")
    result = []
    for offset in range(0, len(triples), 3):
        vec, start, end = triples[offset : offset + 3]
        start, end = _bounds(vec, start, end)
        result.extend(vec[start:end])
    return result


def vector_empty_q(vec):
    return len(_vector(vec)) == 0


def vector_equal(proc, *vectors):
    _procedure(proc)
    for vec in vectors:
        _vector(vec)
    for left, right in zip(vectors, vectors[1:]):
        if len(left) != len(right):
            return False
        for x, y in zip(left, right):
            # Even identical vectors must be compared: proc need not be reflexive.
            if proc(x, y) is False:
                return False
    return True


def vector_fold(proc, state, *vectors):
    length = _parallel(proc, vectors)
    for index in range(length):
        state = proc(state, *(vec[index] for vec in vectors))
    return state


def vector_fold_right(proc, state, *vectors):
    length = _parallel(proc, vectors)
    for index in range(length - 1, -1, -1):
        state = proc(state, *(vec[index] for vec in vectors))
    return state


def vector_map_bang(proc, vec, *more):
    vectors = (vec, *more)
    length = _parallel(proc, vectors)
    if len(vec) != length:
        raise ValueError("vector-map!: destination longer than an input")
    for index in range(length):
        vec[index] = proc(*(item[index] for item in vectors))


def vector_count(proc, *vectors):
    length = _parallel(proc, vectors)
    count = 0
    for index in range(length):
        if proc(*(vec[index] for vec in vectors)) is not False:
            count += 1
    return count


def vector_cumulate(proc, state, vec):
    _procedure(proc)
    result = []
    for item in _vector(vec):
        state = proc(state, item)
        result.append(state)
    return result


def _search(proc, vectors, *, right=False, skip=False):
    length = _parallel(proc, vectors, equal=right)
    indices = range(length - 1, -1, -1) if right else range(length)
    for index in indices:
        truth = proc(*(vec[index] for vec in vectors)) is not False
        if truth != skip:
            return index
    return False


def vector_index(proc, *vectors):
    return _search(proc, vectors)


def vector_index_right(proc, *vectors):
    return _search(proc, vectors, right=True)


def vector_skip(proc, *vectors):
    return _search(proc, vectors, skip=True)


def vector_skip_right(proc, *vectors):
    return _search(proc, vectors, right=True, skip=True)


def vector_binary_search(vec, value, compare):
    _vector(vec)
    _procedure(compare)
    low, high = 0, len(vec)
    while low < high:
        middle = (low + high) // 2
        order = compare(vec[middle], value)
        if type(order) is not int:
            raise TypeError(
                "vector-binary-search comparator must return an exact integer"
            )
        if order < 0:
            low = middle + 1
        elif order > 0:
            high = middle
        else:
            return middle
    return False


def vector_any(proc, *vectors):
    length = _parallel(proc, vectors)
    for index in range(length):
        result = proc(*(vec[index] for vec in vectors))
        if result is not False:
            return result
    return False


def vector_every(proc, *vectors):
    length = _parallel(proc, vectors)
    result = True
    for index in range(length):
        result = proc(*(vec[index] for vec in vectors))
        if result is False:
            return False
    return result


def vector_partition(proc, vec):
    _procedure(proc)
    yes, no = [], []
    for item in _vector(vec):
        (yes if proc(item) is not False else no).append(item)
    return values(yes + no, len(yes))


def vector_swap_bang(vec, i, j):
    _vector(vec)
    for index in (i, j):
        if type(index) is not int or not 0 <= index < len(vec):
            raise IndexError("vector-swap!: index out of range")
    vec[i], vec[j] = vec[j], vec[i]


def vector_reverse_bang(vec, start=0, end=None):
    start, end = _bounds(vec, start, end)
    while start < end - 1:
        end -= 1
        vec[start], vec[end] = vec[end], vec[start]
        start += 1


def vector_reverse_copy_bang(to, at, source, start=0, end=None):
    _vector(to)
    start, end = _bounds(source, start, end)
    if type(at) is not int or not 0 <= at <= len(to) - (end - start):
        raise IndexError("vector-reverse-copy!: source range does not fit destination")
    # Snapshot before mutation; overlapping ranges in either direction are safe.
    copied = source[start:end][::-1]
    for index, item in enumerate(copied, at):
        to[index] = item


def reverse_vector_to_list(vec, start=0, end=None):
    start, end = _bounds(vec, start, end)
    return py_to_list(reversed(vec[start:end]))


def reverse_list_to_vector(items):
    return list_to_py(items)[0][::-1]
