(define-library (scheme case-lambda)
  (export case-lambda)
  (import (scheme base))
  (begin
    (define transformer hissp_scheme.macro.derived..case_lambda_form)
    (define-syntax case-lambda (syntax-case transformer))))
