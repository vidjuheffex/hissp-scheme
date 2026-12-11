;;> Implements the withdrawn SRFI 177 specification. Keyword calls and definitions are core forms because they compile to Python keyword arguments and keyword-only parameters. Dynamic keyword application is available separately in \code{(ocotillo keywords)}.
;;>
;;> A keyword in a \code{syntax-rules} template keeps its written name in calls and formal parameters. In a procedure, the written name is its local parameter, so an expression supplied by the macro's caller cannot access an outer variable of that name. \code{define/kw} introduces a global at the top level or a local variable in a body. The body of \code{lambda/kw} or \code{define/kw} is a Scheme body with local definitions. Keyword names such as \code{else}, \code{if}, and \code{class} reach Python as written.
;;>
;;> \codeblock{
;;> (call/kw dumps payload (indent 2 sort-keys #t))
;;> (define/kw (describe name (color size)) ...)
;;> }
(define-library (srfi 177)
  (export call/kw lambda/kw define/kw)
  (import (only ocotillo.lang.core call/kw lambda/kw define/kw)))
