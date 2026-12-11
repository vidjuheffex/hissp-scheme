;;> \code{make-variable-transformer} accepts a low-level transformation procedure or explicit-renaming transformer and returns a new transformer, leaving the original unchanged. The new transformer is also called for \code{(set! keyword datum)}, receiving the complete assignment form. A keyword whose transformer is not a variable transformer cannot be assigned. \code{syntax-rules} and \code{identifier-syntax} are not expressions and cannot be passed to this procedure; use the second clause of \code{identifier-syntax} to specify assignment expansion instead.
(define-library (srfi 211 variable-transformer)
  (export make-variable-transformer)
  (import (only ocotillo.lang.core make-variable-transformer)))
