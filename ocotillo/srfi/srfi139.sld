;;> Syntax parameters are core syntax: the expander tracks their adjustments in the environment used to expand the body. \code{define-syntax-parameter} defines a keyword as \code{define-syntax} does. \code{syntax-parameterize} changes its transformer without rebinding it, including uses written by other macro templates, renamed or prefixed imports, and imported libraries. The old transformer is restored outside the body.
;;>
;;> Any transformer accepted by \code{define-syntax} can be used, including identifier macros and variable transformers. The body has its own definition scope, even at the top level. Each keyword can be adjusted only once per form, and only a syntax parameter can be adjusted. A transformer's self-reference expands with the adjusted transformer, not the outer one.
(define-library (srfi 139)
  (export define-syntax-parameter syntax-parameterize)
  (import (only ocotillo.lang.core define-syntax-parameter syntax-parameterize)))
