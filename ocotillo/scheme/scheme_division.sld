;;> Implements the six SRFI 141 division families: floor, ceiling, truncate, round, euclidean and balanced. Floor and truncate retain the canonical \code{(scheme base)} bindings.
;;>
;;> Operands are exact integers or finite inexact integral floats. Complex numbers and non-integral rationals are rejected. Inexact operands generally produce inexact results, except an exact zero numerator whose result is provably unaffected. \code{balanced/} follows the half-open remainder range with directional tie behavior; \code{round/} breaks ties by an even quotient.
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
