;; SRFI-211: Scheme macro libraries. The `identifier-syntax` of R6RS 11.19.
;;
;;   (define-syntax first (identifier-syntax (car items)))
;;
;;   (define-syntax first
;;     (identifier-syntax
;;       (_ (car items))
;;       ((set! _ value) (set-car! items value))))
;;
;; The keyword is replaced by the template wherever it's an expression. With
;; the second form, `(set! first 1)` is replaced by the second template. With
;; the first form it's a syntax error.
;;
;; With this library, a keyword alone is a macro use, whatever transformer
;; the keyword has: the procedure of an `er-macro-transformer` is called
;; with the identifier as its form.

(define-library (srfi 211 identifier-syntax)
  (export identifier-syntax)
  (import (only ocotillo.lang.core identifier-syntax)))
