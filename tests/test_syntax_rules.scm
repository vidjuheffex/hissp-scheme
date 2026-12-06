(import (scheme base)
        (srfi 64))

;; Top-level macros still need to be defined before later top-level forms use
;; them, but full `scheme` body forms now support internal `define-syntax`.

(test-begin "syntax-rules")

(define-syntax when
  (syntax-rules ()
    ((when test body ...)
     (if test
       (begin body ...)
       #f))))

(test-equal "syntax-rules when true" 7 (when #t (+ 3 4)))
(test-equal "syntax-rules when false" #f (when #f (+ 3 4)))

(define-syntax unless
  (syntax-rules ()
    ((unless test body ...)
     (if test
       #f
       (begin body ...)))))

(test-equal "syntax-rules unless" 5 (unless #f 5))

(define-syntax choose
  (syntax-rules (else)
    ((choose else value)
     value)
    ((choose test value)
     (if test value #f))))

(test-equal "syntax-rules literal matches" "fallback" (choose else "fallback"))
(test-equal "syntax-rules nonliteral rule true" "value" (choose #t "value"))
(test-equal "syntax-rules nonliteral rule false" #f (choose #f "value"))

(define-syntax ignore-first
  (syntax-rules ()
    ((ignore-first _ value)
     value)))

(test-equal "syntax-rules wildcard" 12 (ignore-first anything 12))

(define-syntax list-of
  (syntax-rules ()
    ((list-of item ...)
     (list item ...))))

(test-equal "syntax-rules template ellipsis" '(1 2 3) (list-of 1 2 3))
(test-equal "syntax-rules template ellipsis empty" '() (list-of))

(define-syntax with-temp
  (syntax-rules ()
    ((with-temp value body)
     (let ((tmp value))
       body))))

(test-equal "syntax-rules introduced binding does not capture caller"
            100
            (let ((tmp 100))
              (with-temp 1 tmp)))

(define-syntax double-with-temp
  (syntax-rules ()
    ((double-with-temp value)
     (let ((tmp value))
       (+ tmp tmp)))))

(test-equal "syntax-rules introduced references stay linked"
            8
            (let ((tmp 100))
              (double-with-temp 4)))

(test-equal "let-syntax local macro"
            42
            (let-syntax ((answer
                           (syntax-rules ()
                             ((answer)
                              42))))
              (answer)))

(test-equal "let-syntax shadows global macro locally"
            "local"
            (let-syntax ((choose
                           (syntax-rules ()
                             ((choose anything)
                              "local"))))
              (choose ignored)))

(test-equal "let-syntax does not leak"
            "global"
            (choose #t "global"))

(test-equal "letrec-syntax mutual local macros"
            5
            (letrec-syntax ((a
                              (syntax-rules ()
                                ((a x)
                                 (b x))))
                            (b
                              (syntax-rules ()
                                ((b x)
                                 (+ x 1)))))
              (a 4)))

(test-equal "letrec-syntax shadows global macro locally"
            "recursive local"
            (letrec-syntax ((choose
                              (syntax-rules ()
                                ((choose ignored)
                                 "recursive local"))))
              (choose #f)))

(test-equal "letrec-syntax does not leak"
            "global"
            (choose #t "global"))

(test-equal "internal define-syntax in let"
            42
            (let ()
              (define-syntax answer
                (syntax-rules ()
                  ((answer)
                   42)))
              (answer)))

(define (use-internal-syntax x)
  (define-syntax twice
    (syntax-rules ()
      ((twice value)
       (+ value value))))
  (twice x))

(test-equal "internal define-syntax in function body"
            8
            (use-internal-syntax 4))

(test-equal "internal define-syntax in lambda body"
            12
            ((lambda (x)
               (define-syntax triple
                 (syntax-rules ()
                   ((triple value)
                    (+ value (+ value value)))))
               (triple x))
             4))

(test-equal "internal define-syntax in begin"
            "begun"
            (begin
              (define-syntax begun
                (syntax-rules ()
                  ((begun)
                   "begun")))
              (begun)))

(test-group "syntax-rules body expansion in test-group"
  (let ()
    (define-syntax group-answer
      (syntax-rules ()
        ((group-answer)
         99)))
    (test-equal "internal define-syntax in test-group" 99 (group-answer))))

(define-syntax rows
  (syntax-rules ()
    ((rows (item ...) ...)
     (list (list item ...) ...))))

(test-equal "syntax-rules nested template ellipsis"
            '((1 2) (3 4))
            (rows (1 2) (3 4)))

(test-equal "syntax-rules nested template ellipsis with empty inner row"
            '(() (5))
            (rows () (5)))

(test-equal "macro combines a captured parameter with a caller argument"
            '(outer inner)
            ((lambda (x)
               (let-syntax ((combine (syntax-rules ()
                                       ((_ arg) (list x arg)))))
                 ((lambda (x) (combine x)) 'inner)))
             'outer))

(test-equal "macro reads and writes the definition-site location"
            '(after caller)
            (let ((x 'before))
              (define-syntax set-outer!
                (syntax-rules () ((_ value) (set! x value))))
              (define-syntax get-outer (syntax-rules () ((_) x)))
              (let ((x 'caller))
                (set-outer! 'after)
                (list (get-outer) x))))

(test-equal "template bindings, pattern variables and quoted names keep their scopes"
            '(local arg x outer)
            (let ((x 'outer))
              (let-syntax ((collect
                             (syntax-rules ()
                               ((_ arg) (list (let ((x 'local)) x) arg 'x))))
                           (outer (syntax-rules () ((_) x))))
                (append (collect 'arg) (list (outer))))))

(define hygiene-global 'global)
(define-syntax read-hygiene-global (syntax-rules () ((_) hygiene-global)))
(test-equal "top-level macro keeps its module binding" 'global
            ((lambda (hygiene-global) (read-hygiene-global)) 'caller))

(define-syntax plus-helper
  (syntax-rules () ((_ x) (+ x (forward-helper)))))
(define (call-before-helper-definition forward-helper) (plus-helper 1))
(define (forward-helper) 5)
(test-equal "template calls a later top-level definition" 6 (plus-helper 1))
(test-equal "earlier compiled call ignores a same-named parameter"
            6 (call-before-helper-definition #f))

(define-syntax write-forward! (syntax-rules () ((_ x) (set! forward-value x))))
(define-syntax read-forward (syntax-rules () ((_) forward-value)))
(define forward-value 'initial)
(test-equal "forward references read and write the definition-site location"
            '(updated caller)
            (let ((forward-value 'caller))
              (write-forward! 'updated)
              (list (read-forward) forward-value)))

(define-syntax bind-one
  (syntax-rules () ((_ name value body) ((lambda (name) body) value))))
(define-syntax with-bound-temp
  (syntax-rules () ((_ arg) (bind-one private-temp arg (lambda () private-temp)))))
(define private-temp 'global)
(test-equal "a second macro can bind an introduced identifier"
            'local ((with-bound-temp 'local)))

(define-syntax make-late-reader
  (syntax-rules () ((_ reader)
                    (define-syntax reader (syntax-rules () ((_) generated-value))))))
(make-late-reader generated-reader)
(define generated-value 42)
(test-equal "generated transformer retains a forward reference"
            42 (generated-reader))

(test-equal "local macro retains its global procedure" 3
            (let-syntax ((add (syntax-rules () ((_) (+ 1 2)))))
              (let ((+ *)) (add))))

(test-equal "nearest internal definition wins" 'inner
            (let ((x 'outer))
              (let ()
                (define-syntax get (syntax-rules () ((_) x)))
                (define x 'inner)
                (let ((x 'caller)) (get)))))

(test-equal "nested transformer calls its definition-site keyword" 42
            (let-syntax ((select (syntax-rules (a) ((_ a) 42) ((_ arg) 0))))
              (let-syntax ((inner (syntax-rules () ((_ arg) (select arg)))))
                (let ((select #f)) (inner a)))))

(test-equal "pattern variable shadows an enclosing binding in its rule" '(caller outer)
            (let ((x 'outer))
              (let-syntax ((m (syntax-rules ()
                                ((_ x) x)
                                ((_) x))))
                (list (m 'caller) (m)))))

(begin
  (define-syntax batch-increment
    (syntax-rules () ((_ x) (+ x 1))))
  (define batch-incremented (batch-increment 10)))
(test-equal "begin makes syntax available inside and after the definition group"
            12 (batch-increment batch-incremented))

(define-syntax tails-of
  (syntax-rules more ()
    ((_ (head . tail) more) (list 'tail more))))
(test-equal "custom ellipsis repeats dotted patterns"
            '(() (b c) d) (tails-of (a) (a b c) (a . d)))
(test-equal "custom ellipsis permits zero repetitions" '() (tails-of))

(test-end "syntax-rules")
