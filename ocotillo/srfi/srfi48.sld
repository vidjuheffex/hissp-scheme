;;> Intermediate format strings with case-independent directives, port
;;> output, numeric formatting, recursive templates, and shared-structure
;;> writing. The original SRFI 28 binding remains separate.
(define-library (srfi 48)
  (export format)
  (import (only (scheme base) define)
          ocotillo.lang.dot_syntax)
  (begin
    (define format ocotillo.runtime.format_runtime..format_intermediate)))
