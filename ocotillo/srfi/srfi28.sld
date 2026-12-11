;;> Basic format strings: \code{~a}, \code{~s}, \code{~%}, and \code{~~}.
(define-library (srfi 28)
  (export format)
  (import (only (scheme base) define)
          ocotillo.lang.dot_syntax)
  (begin
    (define format ocotillo.runtime.format_runtime..format_basic)))
