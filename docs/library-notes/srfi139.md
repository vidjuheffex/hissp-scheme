# SRFI 139

`(srfi 139)` provides syntax parameters. `define-syntax-parameter` defines a
keyword as `define-syntax` does, and `syntax-parameterize` gives the keyword
another transformer in its body. A macro uses the pair to hand its user a
keyword that means something only inside the macro's body:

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

- The transformer is any kind that `define-syntax` takes, so a parameter can
  be an identifier macro or a variable transformer of SRFI 211, below.
- The body is a scope of its own, as a `let-syntax` body is: its definitions
  are local to it, also at the top level.
- A keyword can be adjusted once in one form. A keyword that isn't a syntax
  parameter can't be adjusted, and neither can a local variable or macro of
  a parameter's name.
- A transformer whose expansion uses its own keyword uses itself, not the
  transformer the keyword had outside. So
  `(syntax-parameterize ((k (syntax-rules () ((_) (k))))) (k))` expands
  without end, as a `syntax-rules` macro that expands to itself does.
