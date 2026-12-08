;; R7RS `(scheme eval)`.
;;
;; `eval` compiles a datum as the reader's form of the same source text and
;; runs it in an environment's bindings. `environment` makes a new environment
;; each time, so definitions evaluated in one stay in it.

(define-library (scheme eval)
  (export eval environment)
  (import (only ocotillo.runtime.eval_runtime eval environment)))
