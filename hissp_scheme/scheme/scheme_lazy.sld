(define-library (scheme lazy)
  (export delay delay-force force promise? make-promise)
  (import (scheme base))
  (begin
    (define force hissp_scheme.runtime.promises..force)
    (define promise? hissp_scheme.runtime.promises..promise_q)
    (define make-promise hissp_scheme.runtime.promises..make_promise)
    (define-syntax delay-force
      (syntax-rules ()
        ((_ expr) (hissp_scheme.runtime.promises..Promise (lambda () expr)))))
    (define-syntax delay
      (syntax-rules ()
        ((_ expr) (hissp_scheme.runtime.promises..Promise
                   (lambda () (hissp_scheme.runtime.promises..Promise expr #t))))))))
