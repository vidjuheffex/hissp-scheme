;; R7RS-large `(scheme division)`, adopting SRFI 141's integer divisions.
;; Floor and truncate are the canonical `(scheme base)` procedures.
(define-library (scheme division)
  (export floor/ floor-quotient floor-remainder
          ceiling/ ceiling-quotient ceiling-remainder
          truncate/ truncate-quotient truncate-remainder
          round/ round-quotient round-remainder
          euclidean/ euclidean-quotient euclidean-remainder
          balanced/ balanced-quotient balanced-remainder)
  (import (scheme base) ocotillo.lang.dot_syntax)
  (begin
    (define ceiling/ ocotillo.runtime.base_runtime..ceiling_slash)
    (define ceiling-quotient ocotillo.runtime.base_runtime..ceiling_quotient)
    (define ceiling-remainder ocotillo.runtime.base_runtime..ceiling_remainder)
    (define round/ ocotillo.runtime.base_runtime..round_slash)
    (define round-quotient ocotillo.runtime.base_runtime..round_quotient)
    (define round-remainder ocotillo.runtime.base_runtime..round_remainder)
    (define euclidean/ ocotillo.runtime.base_runtime..euclidean_slash)
    (define euclidean-quotient ocotillo.runtime.base_runtime..euclidean_quotient)
    (define euclidean-remainder ocotillo.runtime.base_runtime..euclidean_remainder)
    (define balanced/ ocotillo.runtime.base_runtime..balanced_slash)
    (define balanced-quotient ocotillo.runtime.base_runtime..balanced_quotient)
    (define balanced-remainder ocotillo.runtime.base_runtime..balanced_remainder)))
