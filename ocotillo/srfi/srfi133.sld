;;> Ordinary vectors use Python lists and hold arbitrary Scheme values, unlike pairs or packed numeric vectors. Shared R7RS-small operations retain the canonical \code{(scheme base)} bindings, including string conversions using Scheme characters. \code{(scheme vector)} re-exports this interface.
;;>
;;> Traversal helpers use iterative Python loops. Copies are shallow, and overlapping copies preserve the source. Existing base procedures have generally permissive argument checking; \code{vector-copy!} checks bounds to avoid resizing a vector. New operations diagnose common range and type errors, not every erroneous callback behavior. The implementation follows the final specification including the errata through 2024-01-26.
(define-library (srfi 133)
  (export make-vector vector vector-unfold vector-unfold-right
          vector-copy vector-reverse-copy vector-append vector-concatenate
          vector-append-subvectors vector? vector-empty? vector=
          vector-ref vector-length vector-fold vector-fold-right
          vector-map vector-map! vector-for-each vector-count vector-cumulate
          vector-index vector-index-right vector-skip vector-skip-right
          vector-binary-search vector-any vector-every vector-partition
          vector-set! vector-swap! vector-fill! vector-reverse!
          vector-copy! vector-reverse-copy! vector-unfold! vector-unfold-right!
          vector->list reverse-vector->list list->vector reverse-list->vector
          vector->string string->vector)
  (import (scheme base)
          (prefix ocotillo.runtime.srfi133_runtime rt-))
  (begin
    (define vector-unfold rt-vector-unfold)
    (define vector-unfold-right rt-vector-unfold-right)
    (define vector-reverse-copy rt-vector-reverse-copy)
    (define vector-concatenate rt-vector-concatenate)
    (define vector-append-subvectors rt-vector-append-subvectors)
    (define vector-empty? rt-vector-empty-q)
    (define vector= rt-vector-equal)
    (define vector-fold rt-vector-fold)
    (define vector-fold-right rt-vector-fold-right)
    (define vector-map! rt-vector-map-bang)
    (define vector-count rt-vector-count)
    (define vector-cumulate rt-vector-cumulate)
    (define vector-index rt-vector-index)
    (define vector-index-right rt-vector-index-right)
    (define vector-skip rt-vector-skip)
    (define vector-skip-right rt-vector-skip-right)
    (define vector-binary-search rt-vector-binary-search)
    (define vector-any rt-vector-any)
    (define vector-every rt-vector-every)
    (define vector-partition rt-vector-partition)
    (define vector-swap! rt-vector-swap-bang)
    (define vector-reverse! rt-vector-reverse-bang)
    (define vector-reverse-copy! rt-vector-reverse-copy-bang)
    (define vector-unfold! rt-vector-unfold-bang)
    (define vector-unfold-right! rt-vector-unfold-right-bang)
    (define reverse-vector->list rt-reverse-vector-to-list)
    (define reverse-list->vector rt-reverse-list-to-vector)))
