;;> Re-exports the canonical SRFI 135 immutable text bindings.
(define-library (srfi 135 texts)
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
  (import (srfi 135)))
