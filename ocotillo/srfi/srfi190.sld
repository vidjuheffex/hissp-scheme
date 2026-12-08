;; SRFI-190: Coroutine generators.
;;
;;   (coroutine-generator
;;     (do ((i 0 (+ i 1)))
;;         ((<= 3 i))
;;       (yield i)))
;;
;;   (define-coroutine-generator (count-to n)
;;     (do ((i 0 (+ i 1)))
;;         ((<= n i))
;;       (yield i)))
;;
;; `coroutine-generator` is `make-coroutine-generator` of SRFI 158 without
;; the procedure around the body. `yield` is a syntax parameter that's the
;; body's yielding procedure in the text of a body and an error anywhere
;; else, so a procedure that the body calls has to be given it.
;;
;; The body runs on a thread of its own, as that of
;; `make-coroutine-generator` does.

(define-library (srfi 190)
  (export coroutine-generator define-coroutine-generator yield)
  (import (scheme base)
          (only (srfi 139) define-syntax-parameter syntax-parameterize)
          (only (srfi 158) make-coroutine-generator)
          (only (srfi 211 explicit-renaming) er-macro-transformer)
          (only (srfi 211 identifier-syntax) identifier-syntax))
  (begin
    ;; An explicit-renaming transformer, since it's called for the keyword
    ;; alone as well as for a call of it.
    (define-syntax-parameter yield
      (er-macro-transformer
       (lambda (form rename compare)
         (list (rename 'syntax-error)
               "yield used outside of a coroutine generator"))))

    (define-syntax coroutine-generator
      (syntax-rules ()
        ((_ . body)
         (make-coroutine-generator
          (lambda (%yield)
            (syntax-parameterize ((yield (identifier-syntax %yield)))
              . body))))))

    (define-syntax define-coroutine-generator
      (syntax-rules ()
        ((_ name . body)
         (define name (coroutine-generator . body)))))))
