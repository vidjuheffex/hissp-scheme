"""Shared SRFI 152 string and SRFI 135 text algorithms.

Specialize the same operations with an input reader and result constructor.
Native str supplies code-point indexing, slicing and substring search.
"""

from operator import eq, ge, gt, le, lt
from types import SimpleNamespace

from ocotillo.runtime.control_runtime import values
from ocotillo.runtime.pairs import list_to_py, py_to_list
from ocotillo.runtime.string_runtime import _range, char_whitespace_q
from ocotillo.runtime.symbols import Symbol
from ocotillo.runtime.text import Character, char_text


def size(n):
    if type(n) is not int or n < 0:
        raise ValueError("expected a nonnegative exact integer")
    return n


def _scan(text, pred, start, end, *, right=False, skip=False):
    indices = range(end - 1, start - 1, -1) if right else range(start, end)
    for i in indices:
        if (pred(Character(text[i])) is not False) != skip:
            return i
    return False


def _edge(text, pred, *, right=False, skip=True):
    i = _scan(text, pred, 0, len(text), right=right, skip=skip)
    if i is False:
        return 0 if right else len(text)
    return i + 1 if right else i


def _common_length(left, right):
    for i, (a, b) in enumerate(zip(left, right)):
        if a != b:
            return i
    return min(len(left), len(right))


def _grammar(grammar):
    if not isinstance(grammar, Symbol) or grammar.name not in (
        "infix", "strict-infix", "prefix", "suffix",
    ):
        raise ValueError("expected infix, strict-infix, prefix, or suffix")
    return grammar.name


def _join(texts, delimiter, grammar):
    if not texts:
        if grammar == "strict-infix":
            raise ValueError("strict-infix requires a nonempty list")
        return ""
    result = delimiter.join(texts)
    if grammar == "prefix":
        return delimiter + result
    if grammar == "suffix":
        return result + delimiter
    return result


def _replicate(text, first, last):
    if type(first) is not int or type(last) is not int or first > last:
        raise ValueError("expected ordered exact integer replication endpoints")
    length = last - first
    if not length:
        return ""
    if not text:
        raise ValueError("cannot replicate an empty substring")
    offset = first % len(text)
    repetitions = (offset + length + len(text) - 1) // len(text)
    return (text * repetitions)[offset:offset + length]


def _split(text, delimiter, grammar, limit):
    if limit is not False:
        size(limit)
    if not text:
        if grammar == "strict-infix":
            raise ValueError("strict-infix cannot split an empty sequence")
        return []
    if not delimiter:
        if limit is False or limit >= len(text):
            return list(text)
        return [*text[:limit], text[limit:]]
    parts = text.split(delimiter, -1 if limit is False else limit)
    if grammar == "prefix" and parts[0] == "":
        parts = parts[1:]
    if grammar == "suffix" and parts and parts[-1] == "":
        parts.pop()
    return parts


def operations(read, make, prefix):
    """Construct shared operations with the specified input/output policies."""

    def native(s, start, end, who):
        text = read(s, who)
        start, end = _range(text, start, end, who)
        return text[start:end]

    def piece(value, who):
        return value.value if isinstance(value, Character) else read(value, who)

    def every(pred, s, start=0, end=None):
        result = True
        for c in native(s, start, end, prefix + "-every"):
            result = pred(Character(c))
            if result is False:
                break
        return result

    def any_(pred, s, start=0, end=None):
        for c in native(s, start, end, prefix + "-any"):
            result = pred(Character(c))
            if result is not False:
                return result
        return False

    def tabulate(proc, length):
        return make("".join(char_text(proc(i), prefix + "-tabulate")
                            for i in range(size(length))))

    def unfold_(stop, mapper, successor, seed, base, make_final, *, right):
        who = prefix + "-unfold"
        pieces = [piece(base, who)]
        while stop(seed) is False:
            pieces.append(piece(mapper(seed), who))
            seed = successor(seed)
        pieces.append(piece(make_final(seed), who))
        if right:
            pieces.reverse()
        return make("".join(pieces))

    def empty_final(seed):
        return ""

    def unfold(stop, mapper, successor, seed, base="", make_final=empty_final):
        return unfold_(stop, mapper, successor, seed, base, make_final, right=False)

    def unfold_right(stop, mapper, successor, seed, base="", make_final=empty_final):
        return unfold_(stop, mapper, successor, seed, base, make_final, right=True)

    def reverse_list(chars):
        return make("".join(char_text(c, "reverse-list conversion")
                            for c in reversed(list_to_py(chars)[0])))

    def cut(s, n, who):
        text = read(s, who)
        size(n)
        _range(text, 0, n, who)
        return text

    def take(s, n):
        return make(cut(s, n, prefix + "-take")[:n])

    def drop(s, n):
        return make(cut(s, n, prefix + "-drop")[n:])

    def take_right(s, n):
        text = cut(s, n, prefix + "-take-right")
        return make(text[len(text) - n:])

    def drop_right(s, n):
        text = cut(s, n, prefix + "-drop-right")
        return make(text[:len(text) - n])

    def pad(s, length, char=Character(" "), start=0, end=None):
        text = native(s, start, end, prefix + "-pad")
        length = size(length)
        fill = char_text(char, prefix + "-pad")
        return make(text.rjust(length, fill)[-length:] if length else "")

    def pad_right(s, length, char=Character(" "), start=0, end=None):
        text = native(s, start, end, prefix + "-pad-right")
        return make(text.ljust(size(length), char_text(char, prefix + "-pad-right"))[:length])

    def index_(s, pred, start, end, *, right=False, skip=False):
        who = prefix + ("-skip" if skip else "-index") + ("-right" if right else "")
        text = read(s, who)
        start, end = _range(text, start, end, who)
        return _scan(text, pred, start, end, right=right, skip=skip)

    def index(s, pred, start=0, end=None):
        return index_(s, pred, start, end)

    def index_right(s, pred, start=0, end=None):
        return index_(s, pred, start, end, right=True)

    def skip(s, pred, start=0, end=None):
        return index_(s, pred, start, end, skip=True)

    def skip_right(s, pred, start=0, end=None):
        return index_(s, pred, start, end, right=True, skip=True)

    def partition(s, pred, start, end, who, *, right=False, skip=True):
        text = native(s, start, end, who)
        edge = _edge(text, pred, right=right, skip=skip)
        return text[:edge], text[edge:]

    def take_while(s, pred, start=0, end=None):
        return make(partition(s, pred, start, end, prefix + "-take-while")[0])

    def take_while_right(s, pred, start=0, end=None):
        return make(partition(s, pred, start, end, prefix + "-take-while-right", right=True)[1])

    def drop_while(s, pred, start=0, end=None):
        return make(partition(s, pred, start, end, prefix + "-drop-while")[1])

    def drop_while_right(s, pred, start=0, end=None):
        return make(partition(s, pred, start, end, prefix + "-drop-while-right", right=True)[0])

    def span(s, pred, start=0, end=None):
        return values(*map(make, partition(s, pred, start, end, prefix + "-span")))

    def break_(s, pred, start=0, end=None):
        return values(*map(make, partition(s, pred, start, end, prefix + "-break", skip=False)))

    def trim(s, pred=char_whitespace_q, start=0, end=None):
        return drop_while(s, pred, start, end)

    def trim_right(s, pred=char_whitespace_q, start=0, end=None):
        return drop_while_right(s, pred, start, end)

    def trim_both(s, pred=char_whitespace_q, start=0, end=None):
        text = native(s, start, end, prefix + "-trim-both")
        left = _edge(text, pred)
        i = _scan(text, pred, left, len(text), right=True, skip=True)
        return make(text[left:i + 1] if i is not False else "")

    def replace(s1, s2, start1, end1, start2=0, end2=None):
        who = prefix + "-replace"
        text = read(s1, who)
        start1, end1 = _range(text, start1, end1, who)
        return make(text[:start1] + native(s2, start2, end2, who) + text[end1:])

    def compare_with(compare, key=None):
        def compare_strings(*strings):
            texts = [read(s, prefix + " comparison") for s in strings]
            if key is not None:
                texts = [key(s) for s in texts]
            return all(compare(a, b) for a, b in zip(texts, texts[1:]))
        return compare_strings

    def pair(s1, s2, start1, end1, start2, end2, who):
        return native(s1, start1, end1, who), native(s2, start2, end2, who)

    def prefix_length(s1, s2, start1=0, end1=None, start2=0, end2=None):
        a, b = pair(s1, s2, start1, end1, start2, end2, prefix + "-prefix-length")
        return _common_length(a, b)

    def suffix_length(s1, s2, start1=0, end1=None, start2=0, end2=None):
        a, b = pair(s1, s2, start1, end1, start2, end2, prefix + "-suffix-length")
        return _common_length(a[::-1], b[::-1])

    def prefix_q(s1, s2, start1=0, end1=None, start2=0, end2=None):
        a, b = pair(s1, s2, start1, end1, start2, end2, prefix + "-prefix?")
        return b.startswith(a)

    def suffix_q(s1, s2, start1=0, end1=None, start2=0, end2=None):
        a, b = pair(s1, s2, start1, end1, start2, end2, prefix + "-suffix?")
        return b.endswith(a)

    def contains_(s1, s2, start1, end1, start2, end2, *, right=False):
        who = prefix + ("-contains-right" if right else "-contains")
        text = read(s1, who)
        start1, end1 = _range(text, start1, end1, who)
        needle = native(s2, start2, end2, who)
        i = (text.rfind if right else text.find)(needle, start1, end1)
        return i if i >= 0 else False

    def contains(s1, s2, start1=0, end1=None, start2=0, end2=None):
        return contains_(s1, s2, start1, end1, start2, end2)

    def contains_right(s1, s2, start1=0, end1=None, start2=0, end2=None):
        return contains_(s1, s2, start1, end1, start2, end2, right=True)

    def append(*strings):
        return make("".join(read(s, prefix + "-append") for s in strings))

    def concatenate(items):
        return make("".join(read(s, prefix + "-concatenate") for s in list_to_py(items)[0]))

    def concatenate_reverse(items, final="", end=None):
        who = prefix + "-concatenate-reverse"
        texts = [read(s, who) for s in reversed(list_to_py(items)[0])]
        texts.append(native(final, 0, end, who))
        return make("".join(texts))

    def join(items, delimiter=" ", grammar=None):
        who = prefix + "-join"
        mode = "infix" if grammar is None else _grammar(grammar)
        return make(_join([read(s, who) for s in list_to_py(items)[0]],
                          read(delimiter, who), mode))

    def fold_(kons, knil, chars):
        for char in chars:
            knil = kons(Character(char), knil)
        return knil

    def fold(kons, knil, s, start=0, end=None):
        return fold_(kons, knil, native(s, start, end, prefix + "-fold"))

    def fold_right(kons, knil, s, start=0, end=None):
        return fold_(kons, knil, reversed(native(s, start, end, prefix + "-fold-right")))

    def rows(s, more, who):
        return zip(*(map(Character, read(x, who)) for x in (s, *more)))

    def map_(proc, s, *more):
        who = prefix + "-map"
        return make("".join(piece(proc(*row), who) for row in rows(s, more, who)))

    def for_each(proc, s, *more):
        for row in rows(s, more, prefix + "-for-each"):
            proc(*row)

    def indices(s, start, end, who):
        return range(*_range(read(s, who), start, end, who))

    def map_index(proc, s, start=0, end=None):
        who = prefix + "-map-index"
        return make("".join(piece(proc(i), who) for i in indices(s, start, end, who)))

    def for_each_index(proc, s, start=0, end=None):
        for i in indices(s, start, end, prefix + "-for-each-index"):
            proc(i)

    def count(s, pred, start=0, end=None):
        return sum(pred(Character(c)) is not False
                   for c in native(s, start, end, prefix + "-count"))

    def filter_(pred, s, start, end, *, remove=False):
        who = prefix + ("-remove" if remove else "-filter")
        return make("".join(c for c in native(s, start, end, who)
                            if (pred(Character(c)) is not False) != remove))

    def filter_chars(pred, s, start=0, end=None):
        return filter_(pred, s, start, end)

    def remove(pred, s, start=0, end=None):
        return filter_(pred, s, start, end, remove=True)

    def replicate(s, first, last, start=0, end=None):
        return make(_replicate(native(s, start, end, prefix + "-replicate"), first, last))

    def segment(s, k):
        text = read(s, prefix + "-segment")
        if not size(k):
            raise ValueError("segment size must be positive")
        return py_to_list(make(text[i:i + k]) for i in range(0, len(text), k))

    def split(s, delimiter, grammar=None, limit=False, start=0, end=None):
        who = prefix + "-split"
        mode = "infix" if grammar is None else _grammar(grammar)
        parts = _split(native(s, start, end, who), read(delimiter, who), mode, limit)
        return py_to_list(map(make, parts))

    return SimpleNamespace(
        every=every, any=any_, tabulate=tabulate, unfold=unfold,
        unfold_right=unfold_right, reverse_list=reverse_list, take=take,
        drop=drop, take_right=take_right, drop_right=drop_right, pad=pad,
        pad_right=pad_right, trim=trim, trim_right=trim_right, trim_both=trim_both,
        replace=replace, eq=compare_with(eq), lt=compare_with(lt),
        gt=compare_with(gt), le=compare_with(le), ge=compare_with(ge),
        ci_eq=compare_with(eq, str.casefold), ci_lt=compare_with(lt, str.casefold),
        ci_gt=compare_with(gt, str.casefold), ci_le=compare_with(le, str.casefold),
        ci_ge=compare_with(ge, str.casefold), prefix_length=prefix_length,
        suffix_length=suffix_length, prefix_q=prefix_q, suffix_q=suffix_q,
        index=index, index_right=index_right, skip=skip, skip_right=skip_right,
        contains=contains, contains_right=contains_right,
        take_while=take_while, take_while_right=take_while_right,
        drop_while=drop_while, drop_while_right=drop_while_right, span=span,
        break_=break_, append=append, concatenate=concatenate,
        concatenate_reverse=concatenate_reverse, join=join, fold=fold,
        fold_right=fold_right, map=map_, for_each=for_each, map_index=map_index,
        for_each_index=for_each_index, count=count, filter=filter_chars, remove=remove,
        replicate=replicate, segment=segment, split=split,
    )
