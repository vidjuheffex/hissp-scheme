;;> \code{er-macro-transformer} accepts a procedure of \code{(form rename compare)}. Syntax definitions evaluate their transformer expressions and call their transformers at compile time. A transformer can use earlier module definitions but not procedure-local or let-local variables. One transformer can serve multiple keywords.
;;>
;;> The form's identifiers are syntax identifiers rather than symbols, so \code{symbol?} is false and comparison with a quoted symbol via \code{eq?} is false. Use \code{compare} and \code{rename} to recognize a binding, and the low-level \code{identifier->symbol} to recover its spelling. This library's \code{identifier?} also accepts ordinary symbols.
;;>
;;> \code{rename} gives symbols the meaning they have where the macro was defined, leaving existing identifiers untouched. A symbol the transformer returns unrenamed means what it does where the macro keyword was written. This also applies when another macro wrote that keyword. Numbers, strings and other data of the form remain themselves. Circular literal structure is preserved by renaming and by the returned form.
;;>
;;> For a keyword used alone, the transformer receives the identifier rather than a list; \code{identifier?} distinguishes the cases. A \code{syntax-rules} keyword used alone is a syntax error. Neither \code{syntax-rules} nor \code{identifier-syntax} is an expression.
(define-library (srfi 211 explicit-renaming)
  (export er-macro-transformer identifier?)
  (import (scheme base)
          (only ocotillo.lang.core er-macro-transformer)
          ocotillo.lang.dot_syntax)
  (begin
    (define (identifier? object)
      (ocotillo.lang.syntax..identifier_q object))))
