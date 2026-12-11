;;; SPDX-FileCopyrightText: 2015 John Cowan <cowan@ccil.org>
;;;
;;; SPDX-License-Identifier: MIT

;;> Comparators, including those used by the numeric vector libraries, come from John Cowan's MIT-licensed Scheme implementation. The adopted \code{(scheme comparator)} is a thin re-export of the SRFI 128 interface, without the SRFI 162 and 228 enhancements. \hyperlink["https://github.com/scheme-requests-for-implementation/srfi-128/tree/3ec333638e787d75a16de83fcf9645c998e4d976/comparators"]{Upstream source}.
(define-library (srfi 128)
  (export comparator? comparator-ordered? comparator-hashable?
          make-comparator
          make-pair-comparator make-list-comparator make-vector-comparator
          make-eq-comparator make-eqv-comparator make-equal-comparator
          boolean-hash char-hash char-ci-hash
          string-hash string-ci-hash symbol-hash number-hash
          make-default-comparator default-hash comparator-register-default!
          comparator-type-test-predicate comparator-equality-predicate
          comparator-ordering-predicate comparator-hash-function
          comparator-test-type comparator-check-type comparator-hash
          hash-bound hash-salt
          =? <? >? <=? >=?
          comparator-if<=>
          )
  (import (scheme base)
          (scheme case-lambda)
          (scheme char)
          (scheme inexact)
          (scheme complex))

  (include "128.body1.scm")
  (include "128.body2.scm")
)
