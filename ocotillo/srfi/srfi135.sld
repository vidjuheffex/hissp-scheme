;;> Immutable texts distinct from ordinary Scheme strings, backed by Python
;;> Unicode strings. Text indexing and length are constant-time. Textual
;;> procedures accept both strings and immutable texts; text-only procedures
;;> require immutable texts. The same bindings are available in
;;> \code{(scheme text)} and \code{(srfi 135 texts)}.
(define-library (srfi 135)
  (export textual-every textual-any text-tabulate text-unfold text-unfold-right textual-take
          textual-drop textual-take-right textual-drop-right textual-pad textual-pad-right
          textual-trim textual-trim-right textual-trim-both textual-replace
          textual-prefix-length textual-suffix-length textual-prefix? textual-suffix?
          textual-index textual-index-right textual-skip textual-skip-right textual-contains
          textual-contains-right textual-concatenate textual-concatenate-reverse textual-join
          textual-fold textual-fold-right textual-map textual-count textual-filter
          textual-remove textual-replicate textual-split textual=? textual<? textual>?
          textual<=? textual>=? textual-ci=? textual-ci<? textual-ci>? textual-ci<=?
          textual-ci>=? reverse-list->text textual-append textual-for-each textual-map-index
          textual-for-each-index text? textual? textual-null? make-text text textual->text
          textual->string textual->vector textual->list string->text vector->text list->text
          text-length textual-length text-ref textual-ref subtext subtextual textual-copy
          textual->utf8 utf8->text textual->utf16 utf16->text textual->utf16be utf16be->text
          textual->utf16le utf16le->text textual-upcase textual-downcase textual-foldcase
          textual-titlecase)
  (import (only (scheme base) define)
          ocotillo.lang.dot_syntax)
  (begin
    (define textual-every ocotillo.runtime.srfi135_runtime..textual_every)
    (define textual-any ocotillo.runtime.srfi135_runtime..textual_any)
    (define text-tabulate ocotillo.runtime.srfi135_runtime..text_tabulate)
    (define text-unfold ocotillo.runtime.srfi135_runtime..text_unfold)
    (define text-unfold-right ocotillo.runtime.srfi135_runtime..text_unfold_right)
    (define textual-take ocotillo.runtime.srfi135_runtime..textual_take)
    (define textual-drop ocotillo.runtime.srfi135_runtime..textual_drop)
    (define textual-take-right ocotillo.runtime.srfi135_runtime..textual_take_right)
    (define textual-drop-right ocotillo.runtime.srfi135_runtime..textual_drop_right)
    (define textual-pad ocotillo.runtime.srfi135_runtime..textual_pad)
    (define textual-pad-right ocotillo.runtime.srfi135_runtime..textual_pad_right)
    (define textual-trim ocotillo.runtime.srfi135_runtime..textual_trim)
    (define textual-trim-right ocotillo.runtime.srfi135_runtime..textual_trim_right)
    (define textual-trim-both ocotillo.runtime.srfi135_runtime..textual_trim_both)
    (define textual-replace ocotillo.runtime.srfi135_runtime..textual_replace)
    (define textual-prefix-length ocotillo.runtime.srfi135_runtime..textual_prefix_length)
    (define textual-suffix-length ocotillo.runtime.srfi135_runtime..textual_suffix_length)
    (define textual-prefix? ocotillo.runtime.srfi135_runtime..textual_prefix_q)
    (define textual-suffix? ocotillo.runtime.srfi135_runtime..textual_suffix_q)
    (define textual-index ocotillo.runtime.srfi135_runtime..textual_index)
    (define textual-index-right ocotillo.runtime.srfi135_runtime..textual_index_right)
    (define textual-skip ocotillo.runtime.srfi135_runtime..textual_skip)
    (define textual-skip-right ocotillo.runtime.srfi135_runtime..textual_skip_right)
    (define textual-contains ocotillo.runtime.srfi135_runtime..textual_contains)
    (define textual-contains-right ocotillo.runtime.srfi135_runtime..textual_contains_right)
    (define textual-concatenate ocotillo.runtime.srfi135_runtime..textual_concatenate)
    (define textual-concatenate-reverse ocotillo.runtime.srfi135_runtime..textual_concatenate_reverse)
    (define textual-join ocotillo.runtime.srfi135_runtime..textual_join)
    (define textual-fold ocotillo.runtime.srfi135_runtime..textual_fold)
    (define textual-fold-right ocotillo.runtime.srfi135_runtime..textual_fold_right)
    (define textual-map ocotillo.runtime.srfi135_runtime..textual_map)
    (define textual-count ocotillo.runtime.srfi135_runtime..textual_count)
    (define textual-filter ocotillo.runtime.srfi135_runtime..textual_filter)
    (define textual-remove ocotillo.runtime.srfi135_runtime..textual_remove)
    (define textual-replicate ocotillo.runtime.srfi135_runtime..textual_replicate)
    (define textual-split ocotillo.runtime.srfi135_runtime..textual_split)
    (define textual=? ocotillo.runtime.srfi135_runtime..textual_eq_q)
    (define textual<? ocotillo.runtime.srfi135_runtime..textual_lt_q)
    (define textual>? ocotillo.runtime.srfi135_runtime..textual_gt_q)
    (define textual<=? ocotillo.runtime.srfi135_runtime..textual_le_q)
    (define textual>=? ocotillo.runtime.srfi135_runtime..textual_ge_q)
    (define textual-ci=? ocotillo.runtime.srfi135_runtime..textual_ci_eq_q)
    (define textual-ci<? ocotillo.runtime.srfi135_runtime..textual_ci_lt_q)
    (define textual-ci>? ocotillo.runtime.srfi135_runtime..textual_ci_gt_q)
    (define textual-ci<=? ocotillo.runtime.srfi135_runtime..textual_ci_le_q)
    (define textual-ci>=? ocotillo.runtime.srfi135_runtime..textual_ci_ge_q)
    (define reverse-list->text ocotillo.runtime.srfi135_runtime..reverse_list_to_text)
    (define textual-append ocotillo.runtime.srfi135_runtime..textual_append)
    (define textual-for-each ocotillo.runtime.srfi135_runtime..textual_for_each)
    (define textual-map-index ocotillo.runtime.srfi135_runtime..textual_map_index)
    (define textual-for-each-index ocotillo.runtime.srfi135_runtime..textual_for_each_index)
    (define text? ocotillo.runtime.srfi135_runtime..text_q)
    (define textual? ocotillo.runtime.srfi135_runtime..textual_q)
    (define textual-null? ocotillo.runtime.srfi135_runtime..textual_null_q)
    (define make-text ocotillo.runtime.srfi135_runtime..make_text)
    (define text ocotillo.runtime.srfi135_runtime..text)
    (define textual->text ocotillo.runtime.srfi135_runtime..textual_to_text)
    (define textual->string ocotillo.runtime.srfi135_runtime..textual_to_string)
    (define textual->vector ocotillo.runtime.srfi135_runtime..textual_to_vector)
    (define textual->list ocotillo.runtime.srfi135_runtime..textual_to_list)
    (define string->text ocotillo.runtime.srfi135_runtime..string_to_text)
    (define vector->text ocotillo.runtime.srfi135_runtime..vector_to_text)
    (define list->text ocotillo.runtime.srfi135_runtime..list_to_text)
    (define text-length ocotillo.runtime.srfi135_runtime..text_length)
    (define textual-length ocotillo.runtime.srfi135_runtime..textual_length)
    (define text-ref ocotillo.runtime.srfi135_runtime..text_ref)
    (define textual-ref ocotillo.runtime.srfi135_runtime..textual_ref)
    (define subtext ocotillo.runtime.srfi135_runtime..subtext)
    (define subtextual ocotillo.runtime.srfi135_runtime..subtextual)
    (define textual-copy ocotillo.runtime.srfi135_runtime..textual_copy)
    (define textual->utf8 ocotillo.runtime.srfi135_runtime..textual_to_utf8)
    (define utf8->text ocotillo.runtime.srfi135_runtime..utf8_to_text)
    (define textual->utf16 ocotillo.runtime.srfi135_runtime..textual_to_utf16)
    (define utf16->text ocotillo.runtime.srfi135_runtime..utf16_to_text)
    (define textual->utf16be ocotillo.runtime.srfi135_runtime..textual_to_utf16be)
    (define utf16be->text ocotillo.runtime.srfi135_runtime..utf16be_to_text)
    (define textual->utf16le ocotillo.runtime.srfi135_runtime..textual_to_utf16le)
    (define utf16le->text ocotillo.runtime.srfi135_runtime..utf16le_to_text)
    (define textual-upcase ocotillo.runtime.srfi135_runtime..textual_upcase)
    (define textual-downcase ocotillo.runtime.srfi135_runtime..textual_downcase)
    (define textual-foldcase ocotillo.runtime.srfi135_runtime..textual_foldcase)
    (define textual-titlecase ocotillo.runtime.srfi135_runtime..textual_titlecase)))
