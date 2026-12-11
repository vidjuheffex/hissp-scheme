"""SRFI 135 immutable texts with constant-time length and indexing."""

from ocotillo.runtime.pairs import list_to_py, py_to_list
from ocotillo.runtime.string_algorithms import operations, size
from ocotillo.runtime.string_runtime import _range, string_length, string_ref
from ocotillo.runtime.text import Character, MutableString, Text, char_text, string_q, string_text
from ocotillo.runtime.unicode_word_break import titlecase


def text_q(obj):
    return isinstance(obj, Text)


def textual_q(obj):
    return text_q(obj) or string_q(obj)


def _text(obj, who):
    if not text_q(obj):
        raise TypeError(f"{who} expected an immutable text")
    return obj.value


def _native(obj, who):
    return obj.value if text_q(obj) else string_text(obj, who)


def _slice(obj, start, end, who):
    s = _native(obj, who)
    start, end = _range(s, start, end, who)
    return s[start:end]


def textual_null_q(obj):
    return textual_length(obj) == 0


def make_text(length, char):
    return Text(char_text(char, "make-text") * size(length))


def text(*chars):
    return Text("".join(char_text(c, "text") for c in chars))


def textual_to_text(obj):
    return obj if text_q(obj) else Text(string_text(obj, "textual->text"))


def textual_to_string(obj, start=0, end=None):
    return MutableString(_slice(obj, start, end, "textual->string"))


def textual_to_vector(obj, start=0, end=None):
    return list(map(Character, _slice(obj, start, end, "textual->vector")))


def textual_to_list(obj, start=0, end=None):
    return py_to_list(map(Character, _slice(obj, start, end, "textual->list")))


def string_to_text(obj, start=0, end=None):
    s = string_text(obj, "string->text")
    start, end = _range(s, start, end, "string->text")
    return Text(s[start:end])


def vector_to_text(vector, start=0, end=None):
    if not isinstance(vector, list):
        raise TypeError("vector->text expected a vector")
    start, end = _range(vector, start, end, "vector->text")
    return Text("".join(char_text(c, "vector->text") for c in vector[start:end]))


def list_to_text(chars, start=0, end=None):
    items = list_to_py(chars)[0]
    start, end = _range(items, start, end, "list->text")
    return Text("".join(char_text(c, "list->text") for c in items[start:end]))


def text_length(obj):
    return len(_text(obj, "text-length"))


def textual_length(obj):
    return len(obj.value) if text_q(obj) else string_length(obj)


def text_ref(obj, index):
    s = _text(obj, "text-ref")
    if type(index) is not int or not 0 <= index < len(s):
        raise IndexError("text-ref index out of range")
    return Character(s[index])


def textual_ref(obj, index):
    return text_ref(obj, index) if text_q(obj) else string_ref(obj, index)


def subtext(obj, start, end):
    s = _text(obj, "subtext")
    start, end = _range(s, start, end, "subtext")
    return obj if start == 0 and end == len(s) else Text(s[start:end])


def subtextual(obj, start, end):
    return subtext(obj, start, end) if text_q(obj) else string_to_text(obj, start, end)


def textual_copy(obj, start=0, end=None):
    return Text(_slice(obj, start, end, "textual-copy"))


def _encode(obj, start, end, encoding, bom=b""):
    return bytearray(bom + _slice(obj, start, end, "textual encoding").encode(encoding))


def textual_to_utf8(obj, start=0, end=None):
    return _encode(obj, start, end, "utf-8")


def textual_to_utf16(obj, start=0, end=None):
    return _encode(obj, start, end, "utf-16-be", b"\xfe\xff")


def textual_to_utf16be(obj, start=0, end=None):
    return _encode(obj, start, end, "utf-16-be")


def textual_to_utf16le(obj, start=0, end=None):
    return _encode(obj, start, end, "utf-16-le")


def _octets(obj, start, end, *, utf16=False):
    if not isinstance(obj, bytearray):
        raise TypeError("text decoding expected a bytevector")
    start, end = _range(obj, start, end, "text decoding")
    if utf16 and (start % 2 or end % 2):
        raise ValueError("UTF-16 byte offsets must be even")
    return bytes(obj[start:end])


def utf8_to_text(obj, start=0, end=None):
    return Text(_octets(obj, start, end).decode("utf-8"))


def utf16_to_text(obj, start=0, end=None):
    data = _octets(obj, start, end, utf16=True)
    if data.startswith(b"\xff\xfe"):
        return Text(data[2:].decode("utf-16-le"))
    if data.startswith(b"\xfe\xff"):
        data = data[2:]
    return Text(data.decode("utf-16-be"))


def utf16be_to_text(obj, start=0, end=None):
    return Text(_octets(obj, start, end, utf16=True).decode("utf-16-be"))


def utf16le_to_text(obj, start=0, end=None):
    return Text(_octets(obj, start, end, utf16=True).decode("utf-16-le"))


def textual_upcase(obj):
    return Text(_native(obj, "textual-upcase").upper())


def textual_downcase(obj):
    return Text(_native(obj, "textual-downcase").lower())


def textual_foldcase(obj):
    return Text(_native(obj, "textual-foldcase").casefold())


def textual_titlecase(obj):
    return Text(titlecase(_native(obj, "textual-titlecase")))


_ops = operations(_native, Text, "textual")

textual_every = _ops.every
textual_any = _ops.any
text_tabulate = _ops.tabulate
text_unfold = _ops.unfold
text_unfold_right = _ops.unfold_right
textual_take = _ops.take
textual_drop = _ops.drop
textual_take_right = _ops.take_right
textual_drop_right = _ops.drop_right
textual_pad = _ops.pad
textual_pad_right = _ops.pad_right
textual_trim = _ops.trim
textual_trim_right = _ops.trim_right
textual_trim_both = _ops.trim_both
textual_replace = _ops.replace
textual_prefix_length = _ops.prefix_length
textual_suffix_length = _ops.suffix_length
textual_prefix_q = _ops.prefix_q
textual_suffix_q = _ops.suffix_q
textual_index = _ops.index
textual_index_right = _ops.index_right
textual_skip = _ops.skip
textual_skip_right = _ops.skip_right
textual_contains = _ops.contains
textual_contains_right = _ops.contains_right
textual_concatenate = _ops.concatenate
textual_concatenate_reverse = _ops.concatenate_reverse
textual_join = _ops.join
textual_fold = _ops.fold
textual_fold_right = _ops.fold_right
textual_map = _ops.map
textual_count = _ops.count
textual_filter = _ops.filter
textual_remove = _ops.remove
textual_replicate = _ops.replicate
textual_split = _ops.split
textual_eq_q = _ops.eq
textual_lt_q = _ops.lt
textual_gt_q = _ops.gt
textual_le_q = _ops.le
textual_ge_q = _ops.ge
textual_ci_eq_q = _ops.ci_eq
textual_ci_lt_q = _ops.ci_lt
textual_ci_gt_q = _ops.ci_gt
textual_ci_le_q = _ops.ci_le
textual_ci_ge_q = _ops.ci_ge
reverse_list_to_text = _ops.reverse_list
textual_append = _ops.append
textual_for_each = _ops.for_each
textual_map_index = _ops.map_index
textual_for_each_index = _ops.for_each_index
