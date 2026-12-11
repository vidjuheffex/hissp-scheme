;;> Re-exports the syntax parameters of \code{(srfi 139)}.
(define-library (srfi 211 syntax-parameter)
  (export define-syntax-parameter syntax-parameterize)
  (import (only ocotillo.lang.core define-syntax-parameter syntax-parameterize)))
