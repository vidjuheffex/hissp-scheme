;; SRFI-211: Scheme macro libraries. Variable transformers.
;;
;;   (define-syntax place
;;     (make-variable-transformer
;;       (er-macro-transformer
;;         (lambda (form rename compare) ...))))
;;
;; The transformer is also called for `(set! place datum)`, with that form.
;; A keyword whose transformer isn't a variable transformer can't be
;; assigned.
;;
;; `make-variable-transformer` is a procedure. It takes a low-level procedure or
;; an explicit-renaming transformer and returns another, leaving the one it
;; was given as it was. `syntax-rules` and `identifier-syntax` aren't
;; expressions, so they have no value to give it: `identifier-syntax` says
;; what `set!` does with its second clause.

(define-library (srfi 211 variable-transformer)
  (export make-variable-transformer)
  (import (only ocotillo.lang.core make-variable-transformer)))
