;; SRFI-177-inspired keyword argument support.
;;
;;   (call/kw dumps payload (indent 2 sort-keys #t))
;;   (call/kw dumps payload (** options))
;;   (define/kw (describe name (color size)) ...)
;;
;; The forms are core syntax, since they compile to Python keyword-argument
;; calls and keyword-only parameters, which Scheme has no spelling for.

(define-library (srfi 177)
  (export call/kw lambda/kw define/kw)
  (import (only ocotillo.lang.core call/kw lambda/kw define/kw)))
