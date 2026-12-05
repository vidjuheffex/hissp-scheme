(import (scheme base) (scheme char) (scheme cxr) (scheme file)
        (scheme case-lambda) (scheme time) (scheme process-context)
        (scheme complex) (scheme lazy) (scheme inexact) (scheme read) (scheme write) (srfi 64))

;; Chibi compares inexact real expectations with a relative epsilon of 1e-5.
(define (chibi-close? want got)
  (and (real? got)
       (or (= want got)
           (and (nan? want) (nan? got))
           (and (finite? want) (finite? got)
                (< (abs (- want got))
                   (* 1e-5 (if (or (zero? want) (zero? got))
                               1 (max (abs want) (abs got)))))))))

(define-syntax test
  (syntax-rules ()
    ((_ expected expression)
     (let ((want expected))
       (if (and (real? want) (inexact? want))
           (test-assert (chibi-close? want expression))
           (if (and (number? want) (inexact? want))
               (let ((got expression))
                 (test-assert (and (number? got)
                                   (chibi-close? (real-part want) (real-part got))
                                   (chibi-close? (imag-part want) (imag-part got)))))
               (test-equal want expression)))))))

(define-syntax test-values
  (syntax-rules ()
    ((_ expected expression)
     (test-equal (call-with-values (lambda () expected) list)
                 (call-with-values (lambda () expression) list)))))
