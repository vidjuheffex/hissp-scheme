;;> Character sets use compact, immutable Unicode scalar ranges. Linear-update procedures (names ending in !) return the updated set without mutating their inputs, as permitted by SRFI 14.
;;>
;;> The predefined Unicode sets follow the SRFI's 2019 Unicode addendum. The full set contains every scalar value representable by Ocotillo.
;;> \code{(scheme charset)} re-exports the same bindings.
(define-library (srfi 14)
  (export char-set? char-set= char-set<= char-set-hash char-set-cursor char-set-ref
          char-set-cursor-next end-of-char-set? char-set-fold char-set-unfold char-set-unfold!
          char-set-for-each char-set-map char-set-copy char-set list->char-set string->char-set
          list->char-set! string->char-set! char-set-filter ucs-range->char-set char-set-filter!
          ucs-range->char-set! ->char-set char-set->list char-set->string char-set-size
          char-set-count char-set-contains? char-set-every char-set-any char-set-adjoin
          char-set-delete char-set-adjoin! char-set-delete! char-set-complement char-set-union
          char-set-intersection char-set-complement! char-set-union! char-set-intersection!
          char-set-difference char-set-xor char-set-diff+intersection char-set-difference!
          char-set-xor! char-set-diff+intersection! char-set:lower-case char-set:upper-case
          char-set:title-case char-set:letter char-set:digit char-set:letter+digit
          char-set:graphic char-set:printing char-set:whitespace char-set:iso-control
          char-set:punctuation char-set:symbol char-set:hex-digit char-set:blank char-set:ascii
          char-set:empty char-set:full)
  (import (scheme base)
          (prefix ocotillo.runtime.srfi14_runtime rt-))
  (begin
    (define char-set? rt-char_set_q)
    (define char-set= rt-char_set_eq)
    (define char-set<= rt-char_set_le)
    (define char-set-hash rt-char_set_hash)
    (define char-set-cursor rt-char_set_cursor)
    (define char-set-ref rt-char_set_ref)
    (define char-set-cursor-next rt-char_set_cursor_next)
    (define end-of-char-set? rt-end_of_char_set_q)
    (define char-set-fold rt-char_set_fold)
    (define char-set-unfold rt-char_set_unfold)
    (define char-set-unfold! rt-char_set_unfold_bang)
    (define char-set-for-each rt-char_set_for_each)
    (define char-set-map rt-char_set_map)
    (define char-set-copy rt-char_set_copy)
    (define char-set rt-char_set)
    (define list->char-set rt-list_to_char_set)
    (define string->char-set rt-string_to_char_set)
    (define list->char-set! rt-list_to_char_set_bang)
    (define string->char-set! rt-string_to_char_set_bang)
    (define char-set-filter rt-char_set_filter)
    (define ucs-range->char-set rt-ucs_range_to_char_set)
    (define char-set-filter! rt-char_set_filter_bang)
    (define ucs-range->char-set! rt-ucs_range_to_char_set_bang)
    (define ->char-set rt-to_char_set)
    (define char-set->list rt-char_set_to_list)
    (define char-set->string rt-char_set_to_string)
    (define char-set-size rt-char_set_size)
    (define char-set-count rt-char_set_count)
    (define char-set-contains? rt-char_set_contains_q)
    (define char-set-every rt-char_set_every)
    (define char-set-any rt-char_set_any)
    (define char-set-adjoin rt-char_set_adjoin)
    (define char-set-delete rt-char_set_delete)
    (define char-set-adjoin! rt-char_set_adjoin)
    (define char-set-delete! rt-char_set_delete)
    (define char-set-complement rt-char_set_complement)
    (define char-set-union rt-char_set_union)
    (define char-set-intersection rt-char_set_intersection)
    (define char-set-complement! rt-char_set_complement)
    (define char-set-union! rt-char_set_union_bang)
    (define char-set-intersection! rt-char_set_intersection_bang)
    (define char-set-difference rt-char_set_difference)
    (define char-set-xor rt-char_set_xor)
    (define char-set-diff+intersection rt-char_set_diff_intersection)
    (define char-set-difference! rt-char_set_difference)
    (define char-set-xor! rt-char_set_xor_bang)
    (define char-set-diff+intersection! rt-char_set_diff_intersection_bang)
    (define char-set:lower-case rt-LOWER_CASE)
    (define char-set:upper-case rt-UPPER_CASE)
    (define char-set:title-case rt-TITLE_CASE)
    (define char-set:letter rt-LETTER)
    (define char-set:digit rt-DIGIT)
    (define char-set:letter+digit rt-LETTER_DIGIT)
    (define char-set:graphic rt-GRAPHIC)
    (define char-set:printing rt-PRINTING)
    (define char-set:whitespace rt-WHITESPACE)
    (define char-set:iso-control rt-ISO_CONTROL)
    (define char-set:punctuation rt-PUNCTUATION)
    (define char-set:symbol rt-SYMBOL)
    (define char-set:hex-digit rt-HEX_DIGIT)
    (define char-set:blank rt-BLANK)
    (define char-set:ascii rt-ASCII)
    (define char-set:empty rt-EMPTY)
    (define char-set:full rt-FULL)))
