(import (scheme base)
        (scheme eval)
        (scheme write)
        (srfi 64)
        (srfi 139)
        (only (srfi 211 explicit-renaming) er-macro-transformer)
        (only (srfi 211 identifier-syntax) identifier-syntax)
        (only (srfi 211 variable-transformer) make-variable-transformer)
        (rename (only (srfi 139) define-syntax-parameter syntax-parameterize)
                (define-syntax-parameter s139-define-parameter)
                (syntax-parameterize s139-adjust))
        (prefix (only builtins str isinstance SyntaxError) py-)
        (rename (only operator contains) (contains py-contains)))

(test-begin "srfi-139")

;; The value of the last of `forms` and what they displayed, evaluated one
;; after another in an environment of their own.
(define (s139-run forms)
  (let ((env (environment '(scheme base) '(scheme write) '(srfi 1) '(srfi 139)))
        (port (open-output-string)))
    (let ((value (parameterize ((current-output-port port))
                   (let next ((forms forms) (value #f))
                     (if (null? forms)
                         value
                         (next (cdr forms) (eval (car forms) env)))))))
      (list value (get-output-string port)))))

;; The message of the syntax error that evaluating `forms` raises, or #f.
(define (s139-error forms)
  (let ((env (environment '(scheme base)
                          '(srfi 139)
                          '(srfi 211 identifier-syntax))))
    (guard (e ((py-isinstance e py-SyntaxError) (py-str e)))
      (for-each (lambda (form) (eval form env)) forms)
      #f)))

(define (s139-rejects? text . forms)
  (let ((message (s139-error forms)))
    (and message (py-contains message text))))

;; ---------------------------------------------------------------------------
;; The examples of the SRFI document, as it has them
;; ---------------------------------------------------------------------------

(define s139-abort-example
  '((define-syntax-parameter abort
      (syntax-rules ()
        ((_ . _)
         (syntax-error "abort used outside of a loop"))))

    (define-syntax forever
      (syntax-rules ()
        ((forever body1 body2 ...)
         (call-with-current-continuation
          (lambda (escape)
            (syntax-parameterize
                ((abort
                  (syntax-rules ()
                    ((abort value (... ...))
                     (escape value (... ...))))))
              (let loop ()
                body1 body2 ... (loop))))))))

    (define i 0)
    (forever
      (display i)
      (newline)
      (set! i (+ 1 i))
      (when (= i 10)
        (abort)))))

(define s139-return-example
  '((define-syntax-parameter return
      (syntax-rules ()
        ((_ . _)
         (syntax-error "return used outside of a lambda^"))))

    (define-syntax lambda^
      (syntax-rules ()
        ((lambda^ formals body1 body2 ...)
         (lambda formals
           (call-with-current-continuation
            (lambda (escape)
              (syntax-parameterize
                  ((return
                    (syntax-rules ()
                      ((return value (... ...))
                       (escape value (... ...))))))
                body1 body2 ...)))))))

    (define product
      (lambda^ (list)
        (fold (lambda (n o)
                (if (zero? n)
                    (return 0)
                    (* n o)))
              1 list)))))

(test-group "the document's examples"
  (test-equal "forever and abort"
              "0\n1\n2\n3\n4\n5\n6\n7\n8\n9\n"
              (cadr (s139-run s139-abort-example)))
  (test-equal "abort outside of a loop" #t
              (apply s139-rejects? "abort used outside of a loop"
                     (append (list (car s139-abort-example)) '((abort)))))
  (test-equal "lambda^ and return" '(24 0 1)
              (car (s139-run
                    (append s139-return-example
                            '((list (product '(1 2 3 4))
                                    (product '(1 2 0 3 4))
                                    (product '())))))))
  (test-equal "return outside of a lambda^" #t
              (apply s139-rejects? "return used outside of a lambda^"
                     (append (list (car s139-return-example)) '((return 1))))))

;; ---------------------------------------------------------------------------
;; define-syntax-parameter
;; ---------------------------------------------------------------------------

(define-syntax-parameter s139-it
  (syntax-rules ()
    ((_) 'default)
    ((_ x) (list 'default x))))

(define-syntax s139-use-it
  (syntax-rules () ((_) (s139-it))))

(define (s139-call-it) (s139-it))

(define-syntax s139-is-it?
  (syntax-rules (s139-it) ((_ s139-it) #t) ((_ other) #f)))

(begin
  (define-syntax-parameter s139-begun (syntax-rules () ((_) 'begun))))

;; A macro that defines the parameter it's given.
(define-syntax s139-define-flag
  (syntax-rules ()
    ((_ name value)
     (define-syntax-parameter name (syntax-rules () ((_) 'value))))))
(s139-define-flag s139-flag off)

;; A macro that defines a parameter only its own expansion can name.
(define-syntax s139-define-hidden
  (syntax-rules ()
    ((_ reader adjusted-reader)
     (begin
       (define-syntax-parameter hidden (syntax-rules () ((_) 'hidden-default)))
       (define (reader) (hidden))
       (define (adjusted-reader)
         (syntax-parameterize ((hidden (syntax-rules () ((_) 'hidden-adjusted))))
           (hidden)))))))
(s139-define-hidden s139-hidden s139-hidden-adjusted)

(define-syntax-parameter s139-twice (syntax-rules () ((_) 'first)))
(define s139-twice-before (s139-twice))
(define-syntax-parameter s139-twice (syntax-rules () ((_) 'second)))

(define-syntax-parameter s139-becomes-variable (syntax-rules () ((_) 'syntax)))
(define (s139-becomes-variable) 'variable)

(s139-define-parameter s139-renamed (syntax-rules () ((_) 'renamed-default)))

(test-group "define-syntax-parameter"
  (test-equal "the keyword means its transformer" 'default (s139-it))
  (test-equal "the transformer gets the whole form" '(default 1) (s139-it 1))
  (test-equal "through another macro" 'default (s139-use-it))
  (test-equal "in a procedure" 'default (s139-call-it))
  (test-equal "in a top-level begin" 'begun (s139-begun))
  (test-equal "in a body" '(inner default)
              (list (let ()
                      (define-syntax-parameter local (syntax-rules () ((_) 'inner)))
                      (local))
                    (s139-it)))
  (test-equal "a body's parameter of an outer one's name is another parameter"
              '(inner default)
              (let ()
                (define-syntax-parameter s139-it (syntax-rules () ((_) 'inner)))
                (list (s139-it) (s139-use-it))))
  (test-equal "among a body's definitions" '(1 2)
              (let ()
                (define a 1)
                (define-syntax-parameter both (syntax-rules () ((_) (list a b))))
                (define b 2)
                (both)))
  (test-equal "defined by a macro that's given the keyword" 'off (s139-flag))
  (test-equal "defined by a macro that makes the keyword"
              '(hidden-default hidden-adjusted)
              (list (s139-hidden) (s139-hidden-adjusted)))
  (test-equal "defined again" '(first second)
              (list s139-twice-before (s139-twice)))
  (test-equal "a definition of its name makes it a variable" 'variable
              (s139-becomes-variable))
  (test-equal "under another name" 'renamed-default (s139-renamed)))

;; ---------------------------------------------------------------------------
;; syntax-parameterize
;; ---------------------------------------------------------------------------

(test-group "syntax-parameterize"
  (test-equal "the keyword has the new transformer in the body" 'adjusted
              (syntax-parameterize ((s139-it (syntax-rules () ((_) 'adjusted))))
                (s139-it)))
  (test-equal "and its own outside it" '(adjusted default)
              (list (syntax-parameterize ((s139-it (syntax-rules () ((_) 'adjusted))))
                      (s139-it))
                    (s139-it)))
  (test-equal "no keywords" 3 (syntax-parameterize () (+ 1 2)))
  (test-equal "several keywords" '(a b)
              (syntax-parameterize ((s139-it (syntax-rules () ((_) 'a)))
                                    (s139-flag (syntax-rules () ((_) 'b))))
                (list (s139-it) (s139-flag))))
  (test-equal "the innermost wins, and the outer one comes back"
              '(outer inner outer)
              (syntax-parameterize ((s139-it (syntax-rules () ((_) 'outer))))
                (list (s139-it)
                      (syntax-parameterize ((s139-it (syntax-rules () ((_) 'inner))))
                        (s139-it))
                      (s139-it))))
  (test-equal "adjusting one keyword leaves another's adjustment" '(outer b)
              (syntax-parameterize ((s139-it (syntax-rules () ((_) 'outer))))
                (syntax-parameterize ((s139-flag (syntax-rules () ((_) 'b))))
                  (list (s139-it) (s139-flag)))))
  (test-equal "a new transformer's template uses a keyword adjusted beside it"
              '(flag inner)
              (syntax-parameterize ((s139-it (syntax-rules () ((_) 'outer))))
                (syntax-parameterize
                    ((s139-it (syntax-rules () ((_) 'inner)))
                     (s139-flag (syntax-rules () ((_) (list 'flag (s139-it))))))
                  (s139-flag))))
  (test-equal "the body has definitions" '(adjusted adjusted)
              (syntax-parameterize ((s139-it (syntax-rules () ((_) 'adjusted))))
                (define first (s139-it))
                (define (second) (s139-it))
                (list first (second))))
  (test-equal "the body's definitions are its own" 'outer
              (let ((value 'outer))
                (syntax-parameterize ()
                  (define value 'inner)
                  value)
                value))
  (test-equal "the body's definitions are its own at the top level too"
              '(outer "")
              (s139-run '((define value 'outer)
                          (syntax-parameterize ()
                            (define value 'inner)
                            value)
                          value)))
  (test-equal "the body's last expression is in tail position" 100000
              (let loop ((n 0))
                (if (= n 100000)
                    n
                    (syntax-parameterize ((s139-it (syntax-rules () ((_) 1))))
                      (loop (+ n (s139-it)))))))
  (test-equal "a parameter of a body" '(adjusted inner)
              (let ()
                (define-syntax-parameter local (syntax-rules () ((_) 'inner)))
                (list (syntax-parameterize ((local (syntax-rules () ((_) 'adjusted))))
                        (local))
                      (local))))
  (test-equal "a parameter that a macro was given" 'on
              (syntax-parameterize ((s139-flag (syntax-rules () ((_) 'on))))
                (s139-flag)))
  (test-equal "under another name" '(renamed-adjusted renamed-default)
              (list (s139-adjust ((s139-renamed (syntax-rules () ((_) 'renamed-adjusted))))
                      (s139-renamed))
                    (s139-renamed))))

(test-group "the keyword is adjusted, not shadowed"
  (test-equal "another macro's template has the new transformer" 'adjusted
              (syntax-parameterize ((s139-it (syntax-rules () ((_) 'adjusted))))
                (s139-use-it)))
  (test-equal "which let-syntax doesn't give it" 'default
              (let-syntax ((s139-it (syntax-rules () ((_) 'shadowed))))
                (s139-use-it)))
  (test-equal "a macro defined in the body" 'adjusted
              (syntax-parameterize ((s139-it (syntax-rules () ((_) 'adjusted))))
                (define-syntax inner (syntax-rules () ((_) (s139-it))))
                (inner)))
  (test-equal "a procedure written outside has the keyword's own transformer"
              'default
              (syntax-parameterize ((s139-it (syntax-rules () ((_) 'adjusted))))
                (s139-call-it)))
  (test-equal "a procedure written in the body keeps the new one" 'adjusted
              ((syntax-parameterize ((s139-it (syntax-rules () ((_) 'adjusted))))
                 (lambda () (s139-it)))))
  (test-equal "the keyword is still the same binding" #t
              (syntax-parameterize ((s139-it (syntax-rules () ((_) 'adjusted))))
                (s139-is-it? s139-it)))
  (test-equal "a variable of its name is the variable" 'variable
              (syntax-parameterize ((s139-it (syntax-rules () ((_) 'adjusted))))
                (let ((s139-it (lambda () 'variable)))
                  (s139-it))))
  (test-equal "a local macro of its name is the local macro" '(shadowed adjusted)
              (syntax-parameterize ((s139-it (syntax-rules () ((_) 'adjusted))))
                (let-syntax ((s139-it (syntax-rules () ((_) 'shadowed))))
                  (list (s139-it) (s139-use-it))))))

;; ---------------------------------------------------------------------------
;; Hygiene
;; ---------------------------------------------------------------------------

(define-syntax-parameter s139-exit
  (syntax-rules ()
    ((_ . _) (syntax-error "s139-exit used outside of s139-with-exit"))))

(define-syntax s139-with-exit
  (syntax-rules ()
    ((_ body ...)
     (call-with-current-continuation
      (lambda (escape)
        (syntax-parameterize ((s139-exit (syntax-rules () ((_ value) (escape value)))))
          body ...))))))

(test-group "hygiene"
  (test-equal "the new transformer's names mean what they do where it's written"
              'outer
              (let ((x 'outer))
                (syntax-parameterize ((s139-it (syntax-rules () ((_) x))))
                  (let ((x 'inner))
                    (s139-it)))))
  (test-equal "the keyword's own transformer's names mean what they did"
              '(default 1)
              (let ((list vector))
                (s139-it 1)))
  (test-equal "a keyword adjusted by a macro" 2
              (s139-with-exit (+ 1 (s139-exit 2))))
  (test-equal "the caller's variable of a name the macro uses" '(user 1)
              (let ((escape (lambda (value) (list 'user value))))
                (s139-with-exit (escape 1))))
  (test-equal "beside the keyword" 2
              (let ((escape (lambda (value) (list 'user value))))
                (s139-with-exit (escape (s139-exit 2)))))
  (test-equal "the innermost use of the macro is the one left" 11
              (s139-with-exit (+ 1 (s139-with-exit (s139-exit 10) 5))))
  (test-equal "from a procedure written in the body" 2
              (s139-with-exit
                (for-each (lambda (x) (when (> x 1) (s139-exit x))) '(1 2 3))
                'none)))

;; ---------------------------------------------------------------------------
;; Each kind of transformer
;; ---------------------------------------------------------------------------

(define-syntax-parameter s139-er
  (er-macro-transformer
   (lambda (form rename compare)
     (list (rename 'quote) (cons 'er-default (cdr form))))))

(define-syntax-parameter s139-self (identifier-syntax 'nobody))

(define s139-was-variable 'variable)
(define-syntax-parameter s139-was-variable (identifier-syntax 'keyword))

(define s139-box (vector 0))
(define-syntax-parameter s139-slot
  (identifier-syntax
   (_ (vector-ref s139-box 0))
   ((set! _ value) (vector-set! s139-box 0 value))))

(test-group "transformers"
  (test-equal "an explicit-renaming transformer" '(er-default 1 2) (s139-er 1 2))
  (test-equal "adjusted to syntax-rules" '(rules 1)
              (syntax-parameterize ((s139-er (syntax-rules () ((_ x) (list 'rules x)))))
                (s139-er 1)))
  (test-equal "adjusted to an explicit-renaming transformer" '(er-adjusted 1)
              (syntax-parameterize
                  ((s139-er (er-macro-transformer
                             (lambda (form rename compare)
                               (list (rename 'quote) (cons 'er-adjusted (cdr form)))))))
                (s139-er 1)))
  (test-equal "syntax-rules adjusted to explicit renaming" '(er 2)
              (syntax-parameterize
                  ((s139-it (er-macro-transformer
                             (lambda (form rename compare)
                               (list (rename 'quote) (cons 'er (cdr form)))))))
                (s139-it 2)))
  (test-equal "an identifier macro" 'nobody s139-self)
  (test-equal "adjusted to another" 'me
              (syntax-parameterize ((s139-self (identifier-syntax 'me)))
                s139-self))
  (test-equal "adjusted to a variable around the form" 5
              (let ((x 5))
                (syntax-parameterize ((s139-self (identifier-syntax x)))
                  (let ((x 6))
                    s139-self))))
  (test-equal "an identifier macro adjusted to syntax-rules" '(self 1)
              (syntax-parameterize ((s139-self (syntax-rules () ((_ x) (list 'self x)))))
                (s139-self 1)))
  (test-equal "syntax-rules adjusted to an identifier macro" 'identifier
              (syntax-parameterize ((s139-it (identifier-syntax 'identifier)))
                s139-it))
  (test-equal "an identifier macro defined where a variable of its name was"
              '(keyword adjusted)
              (list s139-was-variable
                    (syntax-parameterize ((s139-was-variable (identifier-syntax 'adjusted)))
                      s139-was-variable)))
  (test-equal "an identifier macro in another macro's template" 'me
              (let-syntax ((who (syntax-rules () ((_) s139-self))))
                (syntax-parameterize ((s139-self (identifier-syntax 'me)))
                  (who))))
  (test-equal "a keyword that set! assigns" 7
              (begin (set! s139-slot 7) s139-slot))
  (test-equal "adjusted to assign something else" '((set 1) 7)
              (let ((other (vector 'other)))
                (list (syntax-parameterize
                          ((s139-slot
                            (identifier-syntax
                             (_ (vector-ref other 0))
                             ((set! _ value) (vector-set! other 0 (list 'set value))))))
                        (set! s139-slot 1)
                        s139-slot)
                      s139-slot)))
  (test-equal "adjusted to a variable transformer"
              '(s139-slot (set! s139-slot 1) (s139-slot 2))
              (syntax-parameterize
                  ((s139-slot (make-variable-transformer
                               (er-macro-transformer
                                (lambda (form rename compare)
                                  (list (rename 'quote) form))))))
                (list s139-slot (set! s139-slot 1) (s139-slot 2)))))

;; ---------------------------------------------------------------------------
;; Errors
;; ---------------------------------------------------------------------------

(define s139-p '(define-syntax-parameter p (syntax-rules () ((_) 1))))

(test-group "what syntax-parameterize adjusts must be a syntax parameter"
  (test-equal "a macro" #t
              (s139-rejects? "syntax-parameterize: m is not a syntax parameter"
                             '(define-syntax m (syntax-rules () ((_) 1)))
                             '(syntax-parameterize ((m (syntax-rules () ((_) 2)))) (m))))
  (test-equal "a variable" #t
              (s139-rejects? "syntax-parameterize: v is not a syntax parameter"
                             '(define v 1)
                             '(syntax-parameterize ((v (syntax-rules () ((_) 2)))) v)))
  (test-equal "a name with no binding" #t
              (s139-rejects? "syntax-parameterize: nothing is not a syntax parameter"
                             '(syntax-parameterize ((nothing (syntax-rules () ((_) 2)))) 1)))
  (test-equal "a core form" #t
              (s139-rejects? "syntax-parameterize: if is not a syntax parameter"
                             '(syntax-parameterize ((if (syntax-rules () ((_) 2)))) 1)))
  (test-equal "a local variable of a parameter's name" #t
              (s139-rejects? "syntax-parameterize: p is not a syntax parameter"
                             s139-p
                             '(let ((p 2))
                                (syntax-parameterize ((p (syntax-rules () ((_) 3)))) 1))))
  (test-equal "a local macro of a parameter's name" #t
              (s139-rejects? "syntax-parameterize: p is not a syntax parameter"
                             s139-p
                             '(let-syntax ((p (syntax-rules () ((_) 2))))
                                (syntax-parameterize ((p (syntax-rules () ((_) 3)))) 1))))
  (test-equal "a parameter that define-syntax has replaced" #t
              (s139-rejects? "syntax-parameterize: p is not a syntax parameter"
                             s139-p
                             '(define-syntax p (syntax-rules () ((_) 2)))
                             '(syntax-parameterize ((p (syntax-rules () ((_) 3)))) 1)))
  (test-equal "something that isn't an identifier" #t
              (s139-rejects? "syntax-parameterize: a keyword must be an identifier, got 5"
                             '(syntax-parameterize ((5 (syntax-rules () ((_) 3)))) 1))))

(test-group "malformed forms"
  (test-equal "syntax-parameterize alone" #t
              (s139-rejects? "syntax-parameterize requires bindings"
                             '(syntax-parameterize)))
  (test-equal "bindings that aren't a list" #t
              (s139-rejects? "syntax-parameterize bindings must be a list"
                             s139-p '(syntax-parameterize p 1)))
  (test-equal "a binding without a transformer" #t
              (s139-rejects? "syntax-parameterize bindings must be (keyword transformer) pairs"
                             s139-p '(syntax-parameterize ((p)) 1)))
  (test-equal "a keyword adjusted twice" #t
              (s139-rejects? "syntax-parameterize: p is adjusted twice"
                             s139-p
                             '(syntax-parameterize ((p (syntax-rules () ((_) 2)))
                                                    (p (syntax-rules () ((_) 3))))
                                (p))))
  (test-equal "a transformer spec that isn't one" #t
              (s139-rejects? "p: a transformer must be"
                             s139-p '(syntax-parameterize ((p 5)) 1)))
  (test-equal "no body" #t
              (s139-rejects? "a body needs an expression"
                             s139-p
                             '(syntax-parameterize ((p (syntax-rules () ((_) 2)))))))
  (test-equal "define-syntax-parameter alone" #t
              (s139-rejects? "define-syntax-parameter requires a name and a transformer"
                             '(define-syntax-parameter)))
  (test-equal "define-syntax-parameter without a transformer" #t
              (s139-rejects? "define-syntax-parameter requires a name and a transformer"
                             '(define-syntax-parameter p)))
  (test-equal "define-syntax-parameter of something that isn't an identifier" #t
              (s139-rejects? "define-syntax-parameter requires a name and a transformer"
                             '(define-syntax-parameter 5 (syntax-rules ()))))
  (test-equal "define-syntax-parameter with something that isn't a transformer" #t
              (s139-rejects? "p: a transformer must be"
                             '(define-syntax-parameter p 5)))
  (test-equal "define-syntax-parameter where an expression goes" #t
              (s139-rejects? "a syntax definition must be at the top level or start a body"
                             '(list (define-syntax-parameter p (syntax-rules ())))))
  (test-equal "define-syntax-parameter after a body's expressions" #t
              (s139-rejects? "a definition must come before its body's expressions"
                             '(let ()
                                1
                                (define-syntax-parameter p (syntax-rules ()))
                                2))))

(test-group "misused keywords"
  (test-equal "a syntax-rules keyword as a variable" #t
              (s139-rejects? "p: syntax keyword used as a variable" s139-p 'p))
  (test-equal "a syntax-rules keyword assigned" #t
              (s139-rejects? "set!: p is a syntax keyword" s139-p '(set! p 1)))
  (test-equal "a use no rule matches" #t
              (s139-rejects? "no syntax-rules pattern matched for p" s139-p '(p 1 2)))
  (test-equal "a use the new transformer doesn't match" #t
              (s139-rejects? "no syntax-rules pattern matched for p"
                             s139-p
                             '(syntax-parameterize ((p (syntax-rules () ((_ x) x))))
                                (p))))
  (test-equal "an identifier macro without set! assigned" #t
              (s139-rejects? "set!: p is a syntax keyword"
                             '(define-syntax-parameter p (identifier-syntax 1))
                             '(set! p 2)))
  (test-equal "an assignable keyword adjusted to one that isn't" #t
              (s139-rejects? "set!: p is a syntax keyword"
                             '(define cell 0)
                             '(define-syntax-parameter p
                                (identifier-syntax (_ cell) ((set! _ value) (set! cell value))))
                             '(syntax-parameterize ((p (identifier-syntax 1)))
                                (set! p 2)))))

(test-end "srfi-139")
