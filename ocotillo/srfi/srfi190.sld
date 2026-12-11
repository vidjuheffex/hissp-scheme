;;> Provides body-oriented coroutine generators using SRFI 158. Producers run on a separate thread or, in the browser, a separate WebAssembly stack.
;;>
;;> \codeblock{
;;> (import (scheme base) (srfi 158) (srfi 190))
;;> (define-coroutine-generator (leaves tree)
;;>   (let walk ((tree tree))
;;>     (cond ((pair? tree) (walk (car tree)) (walk (cdr tree)))
;;>           ((not (null? tree)) (yield tree)))))
;;> (generator->list (leaves '((a b) (c (d))))) ; => (a b c d)
;;> (generator->list (coroutine-generator (for-each yield '(2 4 6))))
;;> ; => (2 4 6)
;;> }
(define-library (srfi 190)
  (export coroutine-generator define-coroutine-generator yield)
  (import (scheme base)
          (only (srfi 139) define-syntax-parameter syntax-parameterize)
          (only (srfi 158) make-coroutine-generator)
          (only (srfi 211 explicit-renaming) er-macro-transformer)
          (only (srfi 211 identifier-syntax) identifier-syntax))
  (begin
    ;; An explicit-renaming transformer, since it's called for the keyword
    ;; alone as well as for a call of it.
    ;;> A syntax parameter bound to the innermost generator's one-argument yielding procedure throughout its body, including inside a procedure or macro use there. Outside a generator body it is a syntax error, as is assigning to it. A local variable named \code{yield} hides it like any keyword.
    (define-syntax-parameter yield
      (er-macro-transformer
       (lambda (form rename compare)
         (list (rename 'syntax-error)
               "yield used outside of a coroutine generator"))))

    ;;> Creates a generator for the values yielded by its body using \code{make-coroutine-generator} from SRFI 158.
    (define-syntax coroutine-generator
      (syntax-rules ()
        ((_ . body)
         (make-coroutine-generator
          (lambda (%yield)
            (syntax-parameterize ((yield (identifier-syntax %yield)))
              . body))))))

    ;;> Defines a coroutine generator, or a procedure returning one when the name includes formals.
    (define-syntax define-coroutine-generator
      (syntax-rules ()
        ((_ name . body)
         (define name (coroutine-generator . body)))))))
