;;> Reduced string library. Indexes count Unicode code points, and string
;;> results are freshly allocated mutable strings. The comparisons accept
;;> zero or one arguments, and string-map can return characters or strings.
;;> The unchanged R7RS-small string-append binding is re-exported.
(define-library (srfi 152)
  (export string-append string-every string-any string-tabulate string-unfold
          string-unfold-right string-take string-drop string-take-right string-drop-right
          string-pad string-pad-right string-trim string-trim-right string-trim-both
          string-replace string-prefix-length string-suffix-length string-prefix? string-suffix?
          string-index string-index-right string-skip string-skip-right string-contains
          string-contains-right string-concatenate string-concatenate-reverse string-join
          string-fold string-fold-right string-map string-count string-filter string-remove
          string-replicate string-split string=? string<? string>? string<=? string>=?
          string-ci=? string-ci<? string-ci>? string-ci<=? string-ci>=? string-take-while
          string-take-while-right string-drop-while string-drop-while-right string-span
          string-break string-segment reverse-list->string string-null?)
  (import (only (scheme base) define string-append)
          ocotillo.lang.dot_syntax)
  (begin
    (define string-every ocotillo.runtime.srfi152_runtime..string_every)
    (define string-any ocotillo.runtime.srfi152_runtime..string_any)
    (define string-tabulate ocotillo.runtime.srfi152_runtime..string_tabulate)
    (define string-unfold ocotillo.runtime.srfi152_runtime..string_unfold)
    (define string-unfold-right ocotillo.runtime.srfi152_runtime..string_unfold_right)
    (define string-take ocotillo.runtime.srfi152_runtime..string_take)
    (define string-drop ocotillo.runtime.srfi152_runtime..string_drop)
    (define string-take-right ocotillo.runtime.srfi152_runtime..string_take_right)
    (define string-drop-right ocotillo.runtime.srfi152_runtime..string_drop_right)
    (define string-pad ocotillo.runtime.srfi152_runtime..string_pad)
    (define string-pad-right ocotillo.runtime.srfi152_runtime..string_pad_right)
    (define string-trim ocotillo.runtime.srfi152_runtime..string_trim)
    (define string-trim-right ocotillo.runtime.srfi152_runtime..string_trim_right)
    (define string-trim-both ocotillo.runtime.srfi152_runtime..string_trim_both)
    (define string-replace ocotillo.runtime.srfi152_runtime..string_replace)
    (define string-prefix-length ocotillo.runtime.srfi152_runtime..string_prefix_length)
    (define string-suffix-length ocotillo.runtime.srfi152_runtime..string_suffix_length)
    (define string-prefix? ocotillo.runtime.srfi152_runtime..string_prefix_q)
    (define string-suffix? ocotillo.runtime.srfi152_runtime..string_suffix_q)
    (define string-index ocotillo.runtime.srfi152_runtime..string_index)
    (define string-index-right ocotillo.runtime.srfi152_runtime..string_index_right)
    (define string-skip ocotillo.runtime.srfi152_runtime..string_skip)
    (define string-skip-right ocotillo.runtime.srfi152_runtime..string_skip_right)
    (define string-contains ocotillo.runtime.srfi152_runtime..string_contains)
    (define string-contains-right ocotillo.runtime.srfi152_runtime..string_contains_right)
    (define string-concatenate ocotillo.runtime.srfi152_runtime..string_concatenate)
    (define string-concatenate-reverse ocotillo.runtime.srfi152_runtime..string_concatenate_reverse)
    (define string-join ocotillo.runtime.srfi152_runtime..string_join)
    (define string-fold ocotillo.runtime.srfi152_runtime..string_fold)
    (define string-fold-right ocotillo.runtime.srfi152_runtime..string_fold_right)
    (define string-map ocotillo.runtime.srfi152_runtime..string_map)
    (define string-count ocotillo.runtime.srfi152_runtime..string_count)
    (define string-filter ocotillo.runtime.srfi152_runtime..string_filter)
    (define string-remove ocotillo.runtime.srfi152_runtime..string_remove)
    (define string-replicate ocotillo.runtime.srfi152_runtime..string_replicate)
    (define string-split ocotillo.runtime.srfi152_runtime..string_split)
    (define string=? ocotillo.runtime.srfi152_runtime..string_eq_q)
    (define string<? ocotillo.runtime.srfi152_runtime..string_lt_q)
    (define string>? ocotillo.runtime.srfi152_runtime..string_gt_q)
    (define string<=? ocotillo.runtime.srfi152_runtime..string_le_q)
    (define string>=? ocotillo.runtime.srfi152_runtime..string_ge_q)
    (define string-ci=? ocotillo.runtime.srfi152_runtime..string_ci_eq_q)
    (define string-ci<? ocotillo.runtime.srfi152_runtime..string_ci_lt_q)
    (define string-ci>? ocotillo.runtime.srfi152_runtime..string_ci_gt_q)
    (define string-ci<=? ocotillo.runtime.srfi152_runtime..string_ci_le_q)
    (define string-ci>=? ocotillo.runtime.srfi152_runtime..string_ci_ge_q)
    (define string-take-while ocotillo.runtime.srfi152_runtime..string_take_while)
    (define string-take-while-right ocotillo.runtime.srfi152_runtime..string_take_while_right)
    (define string-drop-while ocotillo.runtime.srfi152_runtime..string_drop_while)
    (define string-drop-while-right ocotillo.runtime.srfi152_runtime..string_drop_while_right)
    (define string-span ocotillo.runtime.srfi152_runtime..string_span)
    (define string-break ocotillo.runtime.srfi152_runtime..string_break_)
    (define string-segment ocotillo.runtime.srfi152_runtime..string_segment)
    (define reverse-list->string ocotillo.runtime.srfi152_runtime..reverse_list_to_string)
    (define string-null? ocotillo.runtime.srfi152_runtime..string_null_q)))
