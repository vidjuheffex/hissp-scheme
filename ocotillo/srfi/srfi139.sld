;; SRFI-139: Syntax parameters.
;;
;;   (define-syntax-parameter abort
;;     (syntax-rules () ((_ . _) (syntax-error "abort used outside of a loop"))))
;;
;;   (syntax-parameterize ((abort (syntax-rules () ((_) (escape)))))
;;     body ...)
;;
;; `define-syntax-parameter` defines a keyword as `define-syntax` does.
;; `syntax-parameterize` gives such keywords other transformers for the
;; expansion of its body. The keyword isn't bound again, so a use of it that
;; another macro's template wrote has the new transformer too.
;;
;; The forms are core syntax: the expander keeps what a keyword is adjusted
;; to in the environment it expands the body in.

(define-library (srfi 139)
  (export define-syntax-parameter syntax-parameterize)
  (import (only ocotillo.lang.core define-syntax-parameter syntax-parameterize)))
