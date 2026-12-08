;; R7RS `(scheme cxr)` library: the three- and four-level `car`/`cdr`
;; compositions. `(scheme base)` has only the two-level ones.

(define-library (scheme cxr)
  (export caaar
          caadr
          cadar
          caddr
          cdaar
          cdadr
          cddar
          cdddr
          caaaar
          caaadr
          caadar
          caaddr
          cadaar
          cadadr
          caddar
          cadddr
          cdaaar
          cdaadr
          cdadar
          cdaddr
          cddaar
          cddadr
          cdddar
          cddddr)
  (import ocotillo.lang.dot_syntax)
  (import (scheme base))
  (begin
    (define caaar ocotillo.runtime.pairs..caaar)
    (define caadr ocotillo.runtime.pairs..caadr)
    (define cadar ocotillo.runtime.pairs..cadar)
    (define caddr ocotillo.runtime.pairs..caddr)
    (define cdaar ocotillo.runtime.pairs..cdaar)
    (define cdadr ocotillo.runtime.pairs..cdadr)
    (define cddar ocotillo.runtime.pairs..cddar)
    (define cdddr ocotillo.runtime.pairs..cdddr)
    (define caaaar ocotillo.runtime.pairs..caaaar)
    (define caaadr ocotillo.runtime.pairs..caaadr)
    (define caadar ocotillo.runtime.pairs..caadar)
    (define caaddr ocotillo.runtime.pairs..caaddr)
    (define cadaar ocotillo.runtime.pairs..cadaar)
    (define cadadr ocotillo.runtime.pairs..cadadr)
    (define caddar ocotillo.runtime.pairs..caddar)
    (define cadddr ocotillo.runtime.pairs..cadddr)
    (define cdaaar ocotillo.runtime.pairs..cdaaar)
    (define cdaadr ocotillo.runtime.pairs..cdaadr)
    (define cdadar ocotillo.runtime.pairs..cdadar)
    (define cdaddr ocotillo.runtime.pairs..cdaddr)
    (define cddaar ocotillo.runtime.pairs..cddaar)
    (define cddadr ocotillo.runtime.pairs..cddadr)
    (define cdddar ocotillo.runtime.pairs..cdddar)
    (define cddddr ocotillo.runtime.pairs..cddddr)))
