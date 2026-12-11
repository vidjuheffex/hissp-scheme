"""SRFI 152's extended string procedures."""

from ocotillo.runtime.string_algorithms import operations
from ocotillo.runtime.string_runtime import string_length
from ocotillo.runtime.text import MutableString, string_text

_ops = operations(string_text, MutableString, "string")


def string_null_q(s):
    return string_length(s) == 0


string_every = _ops.every
string_any = _ops.any
string_tabulate = _ops.tabulate
string_unfold = _ops.unfold
string_unfold_right = _ops.unfold_right
string_take = _ops.take
string_drop = _ops.drop
string_take_right = _ops.take_right
string_drop_right = _ops.drop_right
string_pad = _ops.pad
string_pad_right = _ops.pad_right
string_trim = _ops.trim
string_trim_right = _ops.trim_right
string_trim_both = _ops.trim_both
string_replace = _ops.replace
string_prefix_length = _ops.prefix_length
string_suffix_length = _ops.suffix_length
string_prefix_q = _ops.prefix_q
string_suffix_q = _ops.suffix_q
string_index = _ops.index
string_index_right = _ops.index_right
string_skip = _ops.skip
string_skip_right = _ops.skip_right
string_contains = _ops.contains
string_contains_right = _ops.contains_right
string_concatenate = _ops.concatenate
string_concatenate_reverse = _ops.concatenate_reverse
string_join = _ops.join
string_fold = _ops.fold
string_fold_right = _ops.fold_right
string_map = _ops.map
string_count = _ops.count
string_filter = _ops.filter
string_remove = _ops.remove
string_replicate = _ops.replicate
string_split = _ops.split
string_eq_q = _ops.eq
string_lt_q = _ops.lt
string_gt_q = _ops.gt
string_le_q = _ops.le
string_ge_q = _ops.ge
string_ci_eq_q = _ops.ci_eq
string_ci_lt_q = _ops.ci_lt
string_ci_gt_q = _ops.ci_gt
string_ci_le_q = _ops.ci_le
string_ci_ge_q = _ops.ci_ge
string_take_while = _ops.take_while
string_take_while_right = _ops.take_while_right
string_drop_while = _ops.drop_while
string_drop_while_right = _ops.drop_while_right
string_span = _ops.span
string_break_ = _ops.break_
string_segment = _ops.segment
reverse_list_to_string = _ops.reverse_list
