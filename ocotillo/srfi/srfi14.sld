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
    (define char-set? rt-char-set-q)
    (define char-set= rt-char-set-eq)
    (define char-set<= rt-char-set-le)
    (define char-set-hash rt-char-set-hash)
    (define char-set-cursor rt-char-set-cursor)
    (define char-set-ref rt-char-set-ref)
    (define char-set-cursor-next rt-char-set-cursor-next)
    (define end-of-char-set? rt-end-of-char-set-q)
    (define char-set-fold rt-char-set-fold)
    (define char-set-unfold rt-char-set-unfold)
    (define char-set-unfold! rt-char-set-unfold-bang)
    (define char-set-for-each rt-char-set-for-each)
    (define char-set-map rt-char-set-map)
    (define char-set-copy rt-char-set-copy)
    (define char-set rt-char-set)
    (define list->char-set rt-list-to-char-set)
    (define string->char-set rt-string-to-char-set)
    (define list->char-set! rt-list-to-char-set-bang)
    (define string->char-set! rt-string-to-char-set-bang)
    (define char-set-filter rt-char-set-filter)
    (define ucs-range->char-set rt-ucs-range-to-char-set)
    (define char-set-filter! rt-char-set-filter-bang)
    (define ucs-range->char-set! rt-ucs-range-to-char-set-bang)
    (define ->char-set rt-to-char-set)
    (define char-set->list rt-char-set-to-list)
    (define char-set->string rt-char-set-to-string)
    (define char-set-size rt-char-set-size)
    (define char-set-count rt-char-set-count)
    (define char-set-contains? rt-char-set-contains-q)
    (define char-set-every rt-char-set-every)
    (define char-set-any rt-char-set-any)
    (define char-set-adjoin rt-char-set-adjoin)
    (define char-set-delete rt-char-set-delete)
    (define char-set-adjoin! rt-char-set-adjoin)
    (define char-set-delete! rt-char-set-delete)
    (define char-set-complement rt-char-set-complement)
    (define char-set-union rt-char-set-union)
    (define char-set-intersection rt-char-set-intersection)
    (define char-set-complement! rt-char-set-complement)
    (define char-set-union! rt-char-set-union-bang)
    (define char-set-intersection! rt-char-set-intersection-bang)
    (define char-set-difference rt-char-set-difference)
    (define char-set-xor rt-char-set-xor)
    (define char-set-diff+intersection rt-char-set-diff-intersection)
    (define char-set-difference! rt-char-set-difference)
    (define char-set-xor! rt-char-set-xor-bang)
    (define char-set-diff+intersection! rt-char-set-diff-intersection-bang)
    (define char-set:lower-case rt-LOWER-CASE)
    (define char-set:upper-case rt-UPPER-CASE)
    (define char-set:title-case rt-TITLE-CASE)
    (define char-set:letter rt-LETTER)
    (define char-set:digit rt-DIGIT)
    (define char-set:letter+digit rt-LETTER-DIGIT)
    (define char-set:graphic rt-GRAPHIC)
    (define char-set:printing rt-PRINTING)
    (define char-set:whitespace rt-WHITESPACE)
    (define char-set:iso-control rt-ISO-CONTROL)
    (define char-set:punctuation rt-PUNCTUATION)
    (define char-set:symbol rt-SYMBOL)
    (define char-set:hex-digit rt-HEX-DIGIT)
    (define char-set:blank rt-BLANK)
    (define char-set:ascii rt-ASCII)
    (define char-set:empty rt-EMPTY)
    (define char-set:full rt-FULL)))
