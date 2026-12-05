(import (scheme base) (scheme char) (scheme cxr) (scheme file)
        (scheme inexact) (scheme read) (scheme write) (srfi 64))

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
           (test-equal want expression))))))

(define-syntax test-values
  (syntax-rules ()
    ((_ expected expression)
     (test-equal (call-with-values (lambda () expected) list)
                 (call-with-values (lambda () expression) list)))))

;; Independent reference values for numeric read/write examples. The examples
;; testing (scheme complex) procedures themselves are excluded by the manifest.
(define (make-rectangular real imag)
  (if (and (exact? real) (exact? imag))
      (if (zero? imag) real
          (hissp_scheme.runtime.exact_complex..ExactComplex real imag))
      (builtins..complex real imag)))
