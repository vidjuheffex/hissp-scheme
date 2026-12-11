;;> Extends SRFI 177 with first-class dynamic keyword application.
(define-library (ocotillo keywords)
  (export call/kw lambda/kw define/kw apply/kw)
  (import (srfi 177)
          (only (scheme base) define)
          (prefix (only ocotillo.runtime.keywords apply_kw) rt-))
  (begin
    ;;> Calls a procedure with zero or more positional arguments and a final
    ;;> association list of symbol/value pairs or Python mapping. Scheme
    ;;> keyword names use source spelling; native mapping keys reach Python
    ;;> unchanged. Duplicate keywords and invalid argument lists raise errors.
    ;;> \code{(apply/kw procedure positional ... keywords)}
    (define apply/kw rt-apply_kw)))
