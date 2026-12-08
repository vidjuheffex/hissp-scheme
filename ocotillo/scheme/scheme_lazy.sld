(define-library (scheme lazy)
  (export delay delay-force force promise? make-promise)
  (import ocotillo.lang.dot_syntax)
  (import (scheme base))
  (begin
    (define force ocotillo.runtime.promises..force)
    (define promise? ocotillo.runtime.promises..promise_q)
    (define make-promise ocotillo.runtime.promises..make_promise)
    (define-syntax delay-force
      (syntax-rules ()
        ((_ expr) (ocotillo.runtime.promises..Promise (lambda () expr)))))
    (define-syntax delay
      (syntax-rules ()
        ((_ expr) (ocotillo.runtime.promises..Promise
                   (lambda () (ocotillo.runtime.promises..Promise expr #t))))))))
