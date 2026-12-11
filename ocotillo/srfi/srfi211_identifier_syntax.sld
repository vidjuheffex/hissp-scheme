;;> \code{identifier-syntax} expands a keyword to a template wherever it appears as an expression. In operator position, \code{(name 1 2)} becomes a call to that template. With a second clause, assignment expands to the second template; with one clause it is a syntax error. The assignment keyword in the pattern must be the \code{set!} from \code{(scheme base)}, under whatever name it is imported.
;;>
;;> An identifier alone can be a macro use, and a procedural transformer receives that identifier instead of a list form.
(define-library (srfi 211 identifier-syntax)
  (export identifier-syntax)
  (import (only ocotillo.lang.core identifier-syntax)))
