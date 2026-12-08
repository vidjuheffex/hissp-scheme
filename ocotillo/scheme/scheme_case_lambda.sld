(define-library (scheme case-lambda)
  (export case-lambda)
  (import (scheme base)
          (only ocotillo.lang.core er-macro-transformer)
          ocotillo.lang.dot_syntax)
  (begin
    (define-syntax case-lambda
      (er-macro-transformer ocotillo.lang.derived..case_lambda))))
