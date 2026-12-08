;; SRFI-211: Scheme macro libraries. The syntax parameters of SRFI 139.

(define-library (srfi 211 syntax-parameter)
  (export define-syntax-parameter syntax-parameterize)
  (import (only ocotillo.lang.core define-syntax-parameter syntax-parameterize)))
