# SRFI 190

`(srfi 190)` writes a coroutine generator of `(srfi 158)` as a body.
`(coroutine-generator body ...)` is a generator of the values the body
yields, and `(define-coroutine-generator name body ...)` defines one, or with
`(name . formals)` a procedure that makes one. In the body, `yield` is a
procedure of one argument:

```scheme
(import (scheme base) (srfi 158) (srfi 190))

(define-coroutine-generator (leaves tree)
  (let walk ((tree tree))
    (cond ((pair? tree) (walk (car tree)) (walk (cdr tree)))
          ((not (null? tree)) (yield tree)))))
(generator->list (leaves '((a b) (c (d)))))                       ; => (a b c d)
(generator->list (coroutine-generator (for-each yield '(2 4 6))))  ; => (2 4 6)
```

`yield` is a syntax parameter that the two forms adjust, so it's the
innermost generator's wherever it's written in the body, also in a procedure
or a macro use there. Anywhere else it's a syntax error, and so is assigning
it. A variable named `yield` hides it as it would any keyword. The body runs
as a procedure given to `make-coroutine-generator` does, on a thread of its
own or in the browser on a stack of its own. See the [SRFI 158 implementation
notes](srfi158.md) for details.
