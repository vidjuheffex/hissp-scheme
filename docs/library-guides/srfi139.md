# Syntax parameters in macros

A macro can use syntax parameters to expose a keyword such as `return` to its caller's body:

```scheme
(import (scheme base) (srfi 139))

(define-syntax-parameter return
  (syntax-rules ()
    ((_ . _) (syntax-error "return used outside of define/return"))))

(define-syntax define/return
  (syntax-rules ()
    ((_ (name . formals) body ...)
     (define (name . formals)
       (call/cc
         (lambda (k)
           (syntax-parameterize ((return (syntax-rules () ((_ value) (k value)))))
             body ...)))))))

(define/return (first-negative numbers)
  (for-each (lambda (n) (when (negative? n) (return n))) numbers)
  #f)
(first-negative '(3 -1 4))  ; => -1
```

A template can't bind `return` for its user with `let-syntax`, since a name
a template binds is never the one its user wrote. `syntax-parameterize`
binds nothing: the keyword keeps its one binding, which has the new
transformer for every form of the body, also a form that another macro
expands to there. Outside the body it has the transformer it had. The
keyword is the same one under a renamed or prefixed import and in the
libraries that import it.
