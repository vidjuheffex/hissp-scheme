(import (scheme base)
        (scheme cxr)
        (scheme eval)
        (scheme write)
        (srfi 64)
        (srfi 211 explicit-renaming)
        (srfi 211 identifier-syntax)
        (srfi 211 variable-transformer)
        (srfi 211 syntax-parameter)
        (rename (srfi 211 low-level) (identifier? syntax-id?))
        (rename (only (scheme base) set!) (set! s211-assign!))
        (prefix (only builtins str isinstance SyntaxError TypeError) py-)
        (rename (only operator contains) (contains py-contains)))

(test-begin "srfi-211")

;; The message of the syntax error that evaluating `forms` raises, or #f.
(define (s211-error forms)
  (let ((env (environment '(scheme base)
                          '(srfi 211 explicit-renaming)
                          '(srfi 211 identifier-syntax)
                          '(srfi 211 variable-transformer))))
    (guard (e ((py-isinstance e py-SyntaxError) (py-str e)))
      (for-each (lambda (form) (eval form env)) forms)
      #f)))

(define (s211-rejects? text . forms)
  (let ((message (s211-error forms)))
    (and message (py-contains message text))))

;; Whether evaluating `forms` raises a type error whose message has `text`.
(define (s211-type-error? text . forms)
  (let ((env (environment '(scheme base)
                          '(srfi 211 explicit-renaming)
                          '(srfi 211 variable-transformer)
                          '(rename (srfi 211 low-level) (identifier? syntax-id?)))))
    (guard (e ((py-isinstance e py-TypeError) (py-contains (py-str e) text)))
      (for-each (lambda (form) (eval form env)) forms)
      #f)))

;; ---------------------------------------------------------------------------
;; The libraries
;; ---------------------------------------------------------------------------

(test-group "libraries"
  (test-equal "the four that are here" '(#t #t #t #t)
              (list (cond-expand ((library (srfi 211 explicit-renaming)) #t) (else #f))
                    (cond-expand ((library (srfi 211 identifier-syntax)) #t) (else #f))
                    (cond-expand ((library (srfi 211 variable-transformer)) #t) (else #f))
                    (cond-expand ((library (srfi 211 syntax-parameter)) #t) (else #f))))
  (test-equal "the ones that aren't" '(#f #f #f #f #f #f #f #f)
              (list (cond-expand ((library (srfi 211)) #t) (else #f))
                    (cond-expand ((library (srfi 211 implicit-renaming)) #t) (else #f))
                    (cond-expand ((library (srfi 211 syntax-case)) #t) (else #f))
                    (cond-expand ((library (srfi 211 with-ellipsis)) #t) (else #f))
                    (cond-expand ((library (srfi 211 define-macro)) #t) (else #f))
                    (cond-expand ((library (srfi 211 syntactic-closures)) #t) (else #f))
                    (cond-expand ((library (srfi 211 presyntax)) #t) (else #f))
                    (cond-expand ((library (srfi 211 er-macro-transformer)) #t) (else #f))))
  (test-equal "low-level is here" #t
              (cond-expand ((library (srfi 211 low-level)) #t) (else #f)))
  (test-equal "with identifier->symbol" 'a (identifier->symbol 'a))
  (test-equal "and construct-identifier" 'b (construct-identifier 'a 'b))
  (test-equal "the two identifier predicates" '(#t #f #t #t)
              (list (identifier? 'x) (syntax-id? 'x)
                    (identifier? #'x) (syntax-id? #'x)))
  (test-equal "the syntax parameters are SRFI 139's" 'adjusted
              (let ((env (environment '(scheme base)
                                      '(srfi 211 syntax-parameter)
                                      '(prefix (srfi 139) s139:))))
                (eval '(define-syntax-parameter p (syntax-rules () ((_) 'default))) env)
                (eval '(s139:syntax-parameterize ((p (syntax-rules () ((_) 'adjusted))))
                         (p))
                      env))))

;; ---------------------------------------------------------------------------
;; (srfi 211 identifier-syntax)
;; ---------------------------------------------------------------------------

;; The examples of R6RS 11.19, with a hyphen where the report has a dot.
(define s211-p (cons 4 5))
(define-syntax s211-p-car (identifier-syntax (car s211-p)))

(define s211-q (cons 4 5))
(define-syntax s211-q-car
  (identifier-syntax
   (_ (car s211-q))
   ((set! _ e) (set-car! s211-q e))))

(test-group "identifier-syntax: the report's examples"
  (test-equal "the keyword is replaced by the template" 4 s211-p-car)
  (test-equal "assigning it is a syntax violation" #t
              (s211-rejects? "set!: p-car is a syntax keyword"
                             '(define p (cons 4 5))
                             '(define-syntax p-car (identifier-syntax (car p)))
                             '(set! p-car 15)))
  (test-equal "the second form says what set! does" '(15 (15 . 5))
              (begin
                (set! s211-q-car 15)
                (list s211-q-car s211-q))))

(define s211-count 0)
(define-syntax s211-next
  (identifier-syntax
   (begin (set! s211-count (+ s211-count 1)) s211-count)))

(define-syntax s211-adder (identifier-syntax +))
(define-syntax s211-pick (identifier-syntax (if #t car cdr)))

(define-syntax s211-get
  (syntax-rules () ((_) s211-p-car)))
(define-syntax s211-twice
  (syntax-rules () ((_ e) (list e e))))
(define-syntax s211-define-alias
  (syntax-rules ()
    ((_ name expression) (define-syntax name (identifier-syntax expression)))))
(s211-define-alias s211-five (+ 2 3))

(define-syntax s211-indirect (identifier-syntax s211-p-car))
(define s211-touched 'no)
(define-syntax s211-touch (identifier-syntax (set! s211-touched 'yes)))
s211-touch

(define-syntax s211-dots (identifier-syntax '(... ...)))

(define-syntax s211-named
  (identifier-syntax
   (id 'id)
   ((set! id value) (list 'set 'id value))))
(define-syntax s211-pair
  (identifier-syntax
   (_ 'pair)
   ((set! _ (a b)) (list 'b 'a))))
(define-syntax s211-all
  (identifier-syntax
   (_ 'all)
   ((set! _ (x ...)) (list 'x ...))))
(define-syntax s211-operator
  (identifier-syntax
   (_ +)
   ((set! _ value) value)))

(define-syntax s211-store!
  (syntax-rules () ((_ place value) (set! place value))))

(define s211-was-variable 'variable)
(define-syntax s211-was-variable (identifier-syntax 'keyword))

(test-group "identifier-syntax"
  (test-equal "each reference is the template again" '(1 2 3)
              (let* ((a s211-next) (b s211-next) (c s211-next))
                (list a b c)))
  (test-equal "as an argument" '(1 2) (map s211-adder '(0 1) '(1 1)))
  (test-equal "where a procedure is called" 3 (s211-adder 1 2))
  (test-equal "where a procedure is called, with a template that's a form" 1
              (s211-pick '(1 2)))
  (test-equal "as the value that set! assigns" 4
              (let ((x 0)) (set! x s211-p-car) x))
  (test-equal "quoted, it's a symbol" #t (symbol? 's211-p-car))
  (test-equal "defined in a body" 10
              (let ()
                (define x 1)
                (define-syntax doubled (identifier-syntax (* x 2)))
                (set! x 5)
                doubled))
  (test-equal "bound by let-syntax" 4
              (let ((x 3))
                (let-syntax ((next (identifier-syntax (+ x 1))))
                  next)))
  (test-equal "bound by letrec-syntax" 2
              (letrec-syntax ((one (identifier-syntax 1))
                              (two (identifier-syntax (+ one 1))))
                two))
  (test-equal "a variable of its name is the variable" 'variable
              (let ((s211-p-car 'variable)) s211-p-car))
  (test-equal "defined where a variable of its name was" 'keyword
              s211-was-variable)
  (test-equal "the template's names mean what they do where it's written" 'outer
              (let ((x 'outer))
                (let-syntax ((get (identifier-syntax x)))
                  (let ((x 'inner))
                    get))))
  (test-equal "whatever they're bound to where the keyword is" 4
              (let ((car cdr) (s211-p '(no)))
                s211-p-car))
  (test-equal "in another macro's template" 4 (s211-get))
  (test-equal "given to another macro" '(4 4) (s211-twice s211-p-car))
  (test-equal "defined by a macro" 5 s211-five)
  (test-equal "a template that's another such keyword" 4 s211-indirect)
  (test-equal "alone as a top-level form" 'yes s211-touched)
  (test-equal "a template that's a definition, among a body's definitions" 3
              (let ()
                (define-syntax define-made (identifier-syntax (define made 'made)))
                (define a 1)
                define-made
                (define b 2)
                (+ a b)))
  (test-equal "a template with an escaped ellipsis" '... s211-dots)
  (test-equal "the first identifier is the keyword in its template"
              's211-named s211-named)
  (test-equal "and the second in the assignment's" '(set s211-named 5)
              (set! s211-named 5))
  (test-equal "the assigned form is matched against a pattern" '(2 1)
              (set! s211-pair (1 2)))
  (test-equal "a pattern with an ellipsis" '(1 2 3) (set! s211-all (1 2 3)))
  (test-equal "the second form where a procedure is called" 3 (s211-operator 1 2))
  (test-equal "set! under another name" 16
              (begin (s211-assign! s211-q-car 16) s211-q-car))
  (test-equal "set! in another macro's template" 17
              (begin (s211-store! s211-q-car 17) (car s211-q)))
  (test-equal "set! of a variable of its name is the variable's" '(2 17)
              (list (let ((s211-q-car 1)) (set! s211-q-car 2) s211-q-car)
                    s211-q-car)))

(test-group "identifier-syntax: malformed forms"
  (test-equal "no template" #t
              (s211-rejects? "identifier-syntax requires"
                             '(define-syntax k (identifier-syntax))))
  (test-equal "three parts" #t
              (s211-rejects? "identifier-syntax requires"
                             '(define-syntax k (identifier-syntax 1 2 3))))
  (test-equal "a first clause that isn't (id template)" #t
              (s211-rejects? "identifier-syntax requires"
                             '(define-syntax k (identifier-syntax 1 ((set! id v) v)))))
  (test-equal "a first clause whose id isn't an identifier" #t
              (s211-rejects? "identifier-syntax requires"
                             '(define-syntax k (identifier-syntax (5 1) ((set! id v) v)))))
  (test-equal "a second clause that doesn't start with set!" #t
              (s211-rejects? "identifier-syntax requires"
                             '(define-syntax k (identifier-syntax (id 1) ((put! id v) v)))))
  (test-equal "a second clause whose id isn't an identifier" #t
              (s211-rejects? "identifier-syntax requires"
                             '(define-syntax k (identifier-syntax (id 1) ((set! 5 v) v)))))
  (test-equal "a set! that the pattern doesn't match" #t
              (s211-rejects? "set!: no identifier-syntax pattern matched for k"
                             '(define-syntax k
                                (identifier-syntax (_ 1) ((set! _ (a b)) (list a b))))
                             '(set! k 5)))
  (test-equal "where an expression goes" #t
              (s211-rejects?
               "identifier-syntax is only allowed as the transformer of a syntax definition"
               '(list (identifier-syntax 1)))))

;; ---------------------------------------------------------------------------
;; (srfi 211 variable-transformer)
;; ---------------------------------------------------------------------------

(define-syntax s211-traced
  (make-variable-transformer
   (er-macro-transformer
    (lambda (form rename compare)
      (cond ((identifier? form)
             (list (rename 'quote) 'referenced))
            ((compare (car form) (rename 'set!))
             (list (rename 'list) (list (rename 'quote) 'assigned) (caddr form)))
            (else
             (list (rename 'list)
                   (list (rename 'quote) 'called)
                   (cons (rename 'list) (cdr form)))))))))

(define s211-cell (vector 1))
(define (s211-cell-transformer form rename compare)
  (let ((value (list (rename 'vector-ref) (rename 's211-cell) 0)))
    (cond ((identifier? form) value)
          ((compare (car form) (rename 'set!))
           (list (rename 'vector-set!) (rename 's211-cell) 0 (caddr form)))
          (else (cons value (cdr form))))))
(define-syntax s211-value
  (make-variable-transformer (er-macro-transformer s211-cell-transformer)))

(define-syntax s211-twice-wrapped
  (make-variable-transformer
   (make-variable-transformer
    (er-macro-transformer
     (lambda (form rename compare)
       (list (rename 'quote) form))))))

(test-group "make-variable-transformer"
  (test-equal "the keyword alone" 'referenced s211-traced)
  (test-equal "the keyword assigned" '(assigned 3) (set! s211-traced (+ 1 2)))
  (test-equal "the keyword with operands" '(called (1 2)) (s211-traced 1 2))
  (test-equal "assigned by set! under another name" '(assigned 4)
              (s211-assign! s211-traced 4))
  (test-equal "assigned in another macro's template" '(assigned 5)
              (s211-store! s211-traced 5))
  (test-equal "the transformer gets the forms as they're written"
              '(s211-twice-wrapped
                (set! s211-twice-wrapped 1)
                (s211-assign! s211-twice-wrapped 2)
                (s211-twice-wrapped 3))
              (list s211-twice-wrapped
                    (set! s211-twice-wrapped 1)
                    (s211-assign! s211-twice-wrapped 2)
                    (s211-twice-wrapped 3)))
  (test-equal "a keyword that stands for a place" '(2 #(2))
              (begin
                (set! s211-value (+ s211-value 1))
                (list s211-value s211-cell)))
  (test-equal "bound by let-syntax" '(set! place 1)
              (let-syntax ((place (make-variable-transformer
                                   (er-macro-transformer
                                    (lambda (form rename compare)
                                      (list (rename 'quote) form))))))
                (set! place 1)))
  (test-equal "defined in a body" '(set! place 1)
              (let ()
                (define-syntax place
                  (make-variable-transformer
                   (er-macro-transformer
                    (lambda (form rename compare)
                      (list (rename 'quote) form)))))
                (set! place 1)))
  (test-equal "a variable of its name is the variable" 2
              (let ((s211-traced 1))
                (set! s211-traced 2)
                s211-traced)))

(test-group "make-variable-transformer: errors"
  (test-equal "a keyword that isn't one, assigned" #t
              (s211-rejects? "set!: k is a syntax keyword"
                             '(define-syntax k
                                (er-macro-transformer (lambda (form rename compare) 1)))
                             '(set! k 2)))
  (test-equal "a syntax-rules keyword assigned" #t
              (s211-rejects? "set!: k is a syntax keyword"
                             '(define-syntax k (syntax-rules () ((_ a b) 1)))
                             '(set! k 2)))
  (test-equal "a core form assigned" #t
              (s211-rejects? "set!: if is a syntax keyword" '(set! if 2)))
  (test-equal "no transformer" #t
              (s211-type-error? "" '(define-syntax k (make-variable-transformer))))
  (test-equal "two transformers" #t
              (s211-type-error?
               ""
               '(define t (er-macro-transformer (lambda (form rename compare) 1)))
               '(define-syntax k (make-variable-transformer t t))))
  (test-equal "something that isn't a transformer" #t
              (s211-type-error?
               "make-variable-transformer expected a transformer, got 5"
               '(define-syntax k (make-variable-transformer 5))))
  (test-equal "a procedure that isn't a transformer" #t
              (s211-type-error?
               "make-variable-transformer expected a transformer, got "
               '(define-syntax k
                  (make-variable-transformer (lambda (form rename compare) 1)))))
  ;; `syntax-rules` isn't an expression in R7RS, so it has no value to pass.
  (test-equal "syntax-rules" #t
              (s211-rejects?
               "syntax-rules is only allowed as the transformer of a syntax definition"
               '(define-syntax k
                  (make-variable-transformer (syntax-rules () ((_) 1))))))
  (test-equal "identifier-syntax" #t
              (s211-rejects?
               "identifier-syntax is only allowed as the transformer of a syntax definition"
               '(define-syntax k (make-variable-transformer (identifier-syntax 1))))))

;; ---------------------------------------------------------------------------
;; Transformers are values
;; ---------------------------------------------------------------------------

;; `er-macro-transformer` and `make-variable-transformer` are procedures. A
;; keyword's transformer is an expression, evaluated as the program is
;; compiled, whose value one of them returned.

(define s211-make er-macro-transformer)
(define-syntax s211-made
  (s211-make (lambda (form rename compare) 1)))

(define (s211-constant value)
  (er-macro-transformer
   (lambda (form rename compare) (list (rename 'quote) value))))
(define-syntax s211-seven (s211-constant 7))

(define-syntax s211-closed
  (let ((answer 42))
    (er-macro-transformer (lambda (form rename compare) answer))))

(define-syntax s211-chosen
  (if (memq 'r7rs (features))
      (s211-constant 'r7rs)
      (s211-constant 'other)))

(define-syntax s211-applied
  (apply er-macro-transformer
         (list (lambda (form rename compare) (list (rename 'quote) 'applied)))))

(define s211-shared
  (er-macro-transformer
   (lambda (form rename compare) (list (rename 'quote) form))))
(define-syntax s211-shared-one s211-shared)
(define-syntax s211-shared-two (make-variable-transformer s211-shared))

;; A transformer with a variable of its own, which each use changes.
(define-syntax s211-counting
  (let ((count 0))
    (er-macro-transformer
     (lambda (form rename compare)
       (set! count (+ count 1))
       count))))

(define s211-variable-maker make-variable-transformer)
(define-syntax s211-made-variable (s211-variable-maker s211-shared))

(define-syntax s211-defines-with
  (syntax-rules ()
    ((_ name maker) (define-syntax name (maker 'made)))))
(s211-defines-with s211-by-template s211-constant)

(test-group "transformers are values"
  (test-equal "the two are procedures" '(#t #t)
              (list (procedure? er-macro-transformer)
                    (procedure? make-variable-transformer)))
  (test-equal "er-macro-transformer under a variable's name" 1 (s211-made))
  (test-equal "a transformer that a procedure returns" 7 (s211-seven))
  (test-equal "an expression around er-macro-transformer" 42 (s211-closed))
  (test-equal "an expression that chooses one" 'r7rs (s211-chosen))
  (test-equal "er-macro-transformer applied" 'applied (s211-applied))
  (test-equal "a transformer isn't a procedure" #f (procedure? s211-shared))
  (test-equal "a transformer written" "#<transformer>"
              (let ((port (open-output-string)))
                (write s211-shared port)
                (get-output-string port)))
  (test-equal "one transformer for two keywords"
              '((s211-shared-one 1) (s211-shared-two 2))
              (list (s211-shared-one 1) (s211-shared-two 2)))
  (test-equal "of which one is a variable transformer"
              '(set! s211-shared-two 3)
              (set! s211-shared-two 3))
  (test-equal "and the other isn't" #t
              (s211-rejects?
               "set!: one is a syntax keyword"
               '(define shared (er-macro-transformer (lambda (form rename compare) 1)))
               '(define-syntax one shared)
               '(define-syntax two (make-variable-transformer shared))
               '(set! two 1)
               '(set! one 1)))
  (test-equal "nor is a keyword given the transformer afterwards" #t
              (s211-rejects?
               "set!: one is a syntax keyword"
               '(define shared (er-macro-transformer (lambda (form rename compare) 1)))
               '(define-syntax two (make-variable-transformer shared))
               '(define-syntax one shared)
               '(set! two 1)
               '(set! one 1)))
  (test-equal "a transformer's own variable, which it assigns" '(1 2 3)
              (list (s211-counting) (s211-counting) (s211-counting)))
  (test-equal "the same in a body" '(1 2)
              (let ()
                (define-syntax counting
                  (let ((count 0))
                    (er-macro-transformer
                     (lambda (form rename compare)
                       (set! count (+ count 1))
                       count))))
                (list (counting) (counting))))
  (test-equal "make-variable-transformer under a variable's name"
              '(set! s211-made-variable 4)
              (set! s211-made-variable 4))
  (test-equal "a variable transformer made one again" '(set! k 5)
              (let-syntax ((k (make-variable-transformer
                               (make-variable-transformer s211-shared))))
                (set! k 5)))
  (test-equal "a keyword whose transformer a template's user names" 'made
              (s211-by-template))
  (test-equal "in let-syntax" '(7 (j))
              (let-syntax ((k (s211-constant 7))
                           (j (begin s211-shared)))
                (list (k) (j))))
  (test-equal "in letrec-syntax" 8
              (letrec-syntax ((k (s211-constant 8)))
                (k)))
  (test-equal "in a body" 9
              (let ()
                (define-syntax k (s211-constant 9))
                (k)))
  (test-equal "in a procedure's body" '(10 10)
              (let ()
                (define (f)
                  (define-syntax k (let ((ten 10)) (s211-constant ten)))
                  (k))
                (list (f) (f))))
  (test-equal "a local variable in the expression" #t
              (s211-rejects?
               "k: a transformer is evaluated when the program is compiled, so it can't use the local variable n"
               '(define (constant value)
                  (er-macro-transformer (lambda (form rename compare) value)))
               '(let ((n 3))
                  (let-syntax ((k (constant n)))
                    (k))))))

(test-group "transformers are values: errors"
  (test-equal "a keyword defined as a number" #t
              (s211-rejects? "k: a transformer must be" '(define-syntax k 5)))
  (test-equal "the message says what it got" #t
              (s211-rejects? "got 5" '(define-syntax k 5)))
  (test-equal "a keyword defined as a procedure" #t
              (s211-rejects? "k: a transformer must be"
                             '(define-syntax k (lambda (form rename compare) 1))))
  (test-equal "a local keyword defined as a number" #t
              (s211-rejects? "k: a transformer must be"
                             '(let-syntax ((k (+ 2 3))) (k))))
  (test-equal "er-macro-transformer of something that isn't a procedure" #t
              (s211-type-error? "er-macro-transformer expected a procedure, got 5"
                                '(define-syntax k (er-macro-transformer 5))))
  (test-equal "er-macro-transformer of nothing" #t
              (s211-type-error? "" '(define-syntax k (er-macro-transformer))))
  (test-equal "the procedure's error is the use's" #t
              (guard (e ((error-object? e)
                         (equal? (error-object-message e) "from the transformer")))
                (eval '(begin
                         (define-syntax k
                           (er-macro-transformer
                            (lambda (form rename compare)
                              (error "from the transformer"))))
                         (k))
                      (environment '(scheme base) '(srfi 211 explicit-renaming)))
                #f)))

;; ---------------------------------------------------------------------------
;; (srfi 211 explicit-renaming)
;; ---------------------------------------------------------------------------

(define-syntax s211-kinds
  (er-macro-transformer
   (lambda (form rename compare)
     (list (rename 'quote)
           (map identifier?
                (list 'a (rename 'a) (cadr form) "a" 1 '(a) (vector 'a) #t '()))))))
(define-syntax s211-kinds-via
  (syntax-rules () ((_ x) (s211-kinds x))))

;; The example of the SRFI's rationale.
(define-syntax s211-skip
  (er-macro-transformer
   (lambda (e r c)
     `(,(r 'letrec*) () ,@(list-tail (cddr e) (cadr e))))))

(define-syntax s211-pair-of
  (er-macro-transformer
   (lambda (form rename compare)
     (list (rename '(lambda (x) (cons x x))) (cadr form)))))

(define-syntax s211-renamed-data
  (er-macro-transformer
   (lambda (form rename compare)
     (list (rename 'quote)
           (rename '(a "b" 1.5 #(c (d)) (e . f) #\g #t ()))))))

(define-syntax s211-same-rename
  (er-macro-transformer
   (lambda (form rename compare)
     (list (rename 'quote)
           (list (eq? (rename 'a) (rename 'a))
                 (eq? (car (rename '(a))) (rename 'a))
                 (eq? (rename 'a) 'a)
                 (eq? (rename 'a) (rename 'b)))))))

;; `rename` gives a symbol the meaning it has where the macro is defined,
;; and leaves an identifier of the form as its user wrote it.
(define s211-here 'global)
(define-syntax s211-global-here
  (er-macro-transformer
   (lambda (form rename compare) (rename 's211-here))))
(define-syntax s211-global-of
  (er-macro-transformer
   (lambda (form rename compare) (rename (cadr form)))))
(define-syntax s211-listed
  (er-macro-transformer
   (lambda (form rename compare)
     (rename `(list ,(cadr form) ,@(cddr form))))))
(define-syntax s211-listed-via
  (syntax-rules () ((_ . items) (s211-listed . items))))
(define-syntax s211-renamed-again
  (er-macro-transformer
   (lambda (form rename compare)
     (let ((once (rename 'a)) (form-once (rename '(a b))))
       (list (rename 'quote)
             (list (eq? (rename once) once)
                   (eq? (car (rename form-once)) once)))))))
(define-syntax s211-global-of-via
  (syntax-rules () ((_ name) (s211-global-of name))))
;; (keyword name value body): binds the renamed name, which is the user's.
(define-syntax s211-bind-renamed
  (er-macro-transformer
   (lambda (form rename compare)
     `(,(rename 'let) ((,(rename (cadr form)) ,(caddr form)))
       ,(cadddr form)))))
(define-syntax s211-bind-renamed-via
  (syntax-rules () ((_ name value body) (s211-bind-renamed name value body))))

(define-syntax s211-swap!
  (er-macro-transformer
   (lambda (form rename compare)
     (let ((a (cadr form)) (b (caddr form)))
       `(,(rename 'let) ((,(rename 'tmp) ,a))
         (,(rename 'set!) ,a ,b)
         (,(rename 'set!) ,b ,(rename 'tmp)))))))

(test-group "explicit renaming: identifier? and rename"
  (test-equal "identifier?" '(#t #t #t #f #f #f #f #f #f) (s211-kinds x))
  (test-equal "identifier?, for a form from a template"
              '(#t #t #t #f #f #f #f #f #f)
              (s211-kinds-via x))
  (test-equal "identifier? is a procedure" '(#t #f) (map identifier? '(a "a")))
  (test-equal "the rationale's skip" 'three
              (s211-skip 2 (error "one") (error "two") 'three))
  (test-equal "rename takes a form" '(5 . 5)
              (let ((cons list) (x 5))
                (s211-pair-of x)))
  (test-equal "rename leaves what isn't a symbol"
              '(a "b" 1.5 #(c (d)) (e . f) #\g #t ())
              (s211-renamed-data))
  (test-equal "a symbol renamed twice is one identifier" '(#t #t #f #f)
              (s211-same-rename))
  (test-equal "rename of a symbol the procedure wrote" 'global
              (let ((s211-here 'local))
                (s211-global-here)))
  (test-equal "rename leaves an identifier of the form as it is" 'local
              (let ((s211-here 'local))
                (s211-global-of s211-here)))
  (test-equal "also in a form from a template" 'local
              (let ((s211-here 'local))
                (s211-global-of-via s211-here)))
  (test-equal "rename of a form that has the user's parts in it" '(local a)
              (let ((s211-here 'local) (list vector))
                (s211-listed s211-here 'a)))
  (test-equal "the same from a template" '(local a)
              (let ((s211-here 'local) (list vector))
                (s211-listed-via s211-here 'a)))
  (test-equal "renaming what rename returned changes nothing" '(#t #t)
              (s211-renamed-again))
  (test-equal "a renamed identifier of the form binds the user's" 2
              (let ((n 1))
                (s211-bind-renamed n 2 n)))
  (test-equal "also from a template" 2
              (let ((n 1))
                (s211-bind-renamed-via n 2 n)))
  (test-equal "a renamed variable isn't the user's" '(2 1)
              (let ((tmp 1) (other 2))
                (s211-swap! tmp other)
                (list tmp other))))

;; What a procedure can tell about an identifier of its form. It's an
;; identifier and not a symbol, whoever wrote the macro's keyword.
(define-syntax s211-form-identifier
  (er-macro-transformer
   (lambda (form rename compare)
     (let ((name (cadr form)))
       (list (rename 'quote)
             (list (identifier? name)
                   (symbol? name)
                   (eq? name 'else)
                   (compare name 'else)
                   (eq? name (caddr form))
                   (identifier->symbol name)
                   (symbol? (identifier->symbol name))))))))
(define-syntax s211-form-identifier-via
  (syntax-rules () ((_ a b) (s211-form-identifier a b))))

(define-syntax s211-quoted-data?
  (er-macro-transformer
   (lambda (form rename compare)
     ;; (keyword 'datum): the datum is the form's, so its symbols aren't ones.
     (let ((datum (cadr (cadr form))))
       (list (rename 'quote)
             (list (symbol? (car datum))
                   (identifier->symbol (car datum))
                   (cadr datum)
                   (string? (car (cddr datum)))))))))

;; A name made from one of the form's, which is the keyword's user's.
(define-syntax s211-define-maker
  (er-macro-transformer
   (lambda (form rename compare)
     (let ((name (cadr form)))
       `(,(rename 'define)
         (,(string->symbol
            (string-append "s211-make-" (symbol->string (identifier->symbol name))))
          value)
         (,(rename 'list) (,(rename 'quote) ,name) value))))))
(s211-define-maker point)
(define-syntax s211-made-in-template
  (syntax-rules ()
    ((_ v) (let ()
             (s211-define-maker thing)
             (s211-make-thing v)))))

(define-syntax s211-names
  (er-macro-transformer
   (lambda (form rename compare)
     (list (rename 'quote)
           (list (identifier->symbol 'a)
                 (identifier->symbol (rename 'car))
                 (identifier->symbol (rename (rename 'cdr))))))))

(test-group "explicit renaming: the form's identifiers"
  (test-equal "an identifier of the form" '(#t #f #f #t #t else #t)
              (s211-form-identifier else else))
  (test-equal "the same in a form from a template" '(#t #f #f #t #t else #t)
              (s211-form-identifier-via else else))
  (test-equal "two that aren't the same" #f
              (car (cddddr (s211-form-identifier else other))))
  (test-equal "quoted data in the form" '(#f a 1 #t)
              (s211-quoted-data? '(a 1 "b")))
  (test-equal "identifier->symbol of a symbol and of renamed ones" '(a car cdr)
              (s211-names))
  (test-equal "a name made from an identifier's" '(point 3) (s211-make-point 3))
  (test-equal "is the template's, for a keyword a template wrote" '(thing 5)
              (s211-made-in-template 5))
  (test-equal "and isn't its user's" #t
              (guard (e (#t #t))
                (eval '(begin
                         (define-syntax maker
                           (er-macro-transformer
                            (lambda (form rename compare)
                              (list (rename 'define)
                                    (string->symbol
                                     (string-append
                                      "make-"
                                      (symbol->string (identifier->symbol (cadr form)))))
                                    1))))
                         (define-syntax maker-via
                           (syntax-rules () ((_ name) (maker name))))
                         (maker-via thing)
                         make-thing)
                      (environment '(scheme base)
                                   '(srfi 211 explicit-renaming)
                                   '(rename (srfi 211 low-level) (identifier? syntax-id?))))
                #f))
  (test-equal "identifier->symbol of what isn't an identifier" #t
              (s211-type-error? "identifier->symbol expected an identifier, got 5"
                                '(identifier->symbol 5))))

;; construct-identifier: a name made for whoever wrote another identifier.
(define (s211-getter-name name)
  (string->symbol (string-append "s211-get-" (symbol->string (identifier->symbol name)))))
;; (keyword name value) defines s211-get-name where `name` was written.
(define-syntax s211-define-getter
  (er-macro-transformer
   (lambda (form rename compare)
     (let ((name (cadr form)))
       `(,(rename 'define) (,(construct-identifier name (s211-getter-name name)))
         ,(caddr form))))))
(s211-define-getter direct 'direct)
(define-syntax s211-define-getter-via
  (syntax-rules () ((_ name value) (s211-define-getter name value))))
(s211-define-getter-via user 'user)
;; The template writes the name, so the getter is the template's.
(define-syntax s211-getter-in-template
  (syntax-rules ()
    ((_ value) (let ()
                 (s211-define-getter mine value)
                 (s211-get-mine)))))
;; The same where the template that writes the name is one that a template wrote.
(define-syntax s211-getter-in-inner-template
  (syntax-rules ()
    ((_ value)
     (let ()
       (define-syntax inner
         (syntax-rules ()
           ((_) (let ()
                  (s211-define-getter mine value)
                  (s211-get-mine)))))
       (inner)))))
;; The user of this template writes the name, two templates away from the keyword.
(define-syntax s211-define-getter-via-two
  (syntax-rules () ((_ name value) (s211-define-getter-via name value))))
(s211-define-getter-via-two far 'far)
;; (keyword name) is the variable `other` where `name` was written.
(define-syntax s211-other-of
  (er-macro-transformer
   (lambda (form rename compare)
     (construct-identifier (cadr form) 'other))))
(define-syntax s211-other-of-via
  (syntax-rules () ((_ name) (s211-other-of name))))
;; A name where the macro was defined, made from a renamed identifier.
(define-syntax s211-vector-of
  (er-macro-transformer
   (lambda (form rename compare)
     `(,(construct-identifier (rename 'list) 'vector) ,@(cdr form)))))
;; A name where the keyword was written, made from the keyword.
(define-syntax s211-with-it
  (er-macro-transformer
   (lambda (form rename compare)
     `(,(rename 'let) ((,(construct-identifier (car form) 'it) ,(cadr form)))
       ,(caddr form)))))
(define-syntax s211-with-it-via
  (syntax-rules () ((_ value body) (s211-with-it value body))))
(define-syntax s211-constructed
  (er-macro-transformer
   (lambda (form rename compare)
     (let* ((name (cadr form))
            (made (construct-identifier name 'other)))
       (list (rename 'quote)
             (list (identifier? made)
                   (symbol? made)
                   (identifier->symbol made)
                   (compare made (construct-identifier name 'other))
                   (compare made name)
                   (compare (construct-identifier name (identifier->symbol name)) name)
                   (compare (construct-identifier (rename 'car) 'cdr) (rename 'cdr))
                   (identifier->symbol name)))))))
(define-syntax s211-constructed-via
  (syntax-rules () ((_ name) (s211-constructed name))))

(test-group "construct-identifier"
  (test-equal "a name for the user of the macro" 'direct (s211-get-direct))
  (test-equal "a name for the user of a template that wrote the keyword" 'user
              (s211-get-user))
  (test-equal "two templates away" 'far (s211-get-far))
  (test-equal "a name for the template, from a name the template wrote" 'inner
              (s211-getter-in-template 'inner))
  (test-equal "which isn't its user's" #t
              (guard (e (#t #t))
                (eval 's211-get-mine (environment '(scheme base)))
                #f))
  (test-equal "from a name that a template's template wrote" 'deep
              (s211-getter-in-inner-template 'deep))
  (test-equal "the same in a fresh program" '(1 2)
              (let ((env (environment '(scheme base)
                                      '(scheme cxr)
                                      '(srfi 211 explicit-renaming)
                                      '(rename (srfi 211 low-level) (identifier? syntax-id?)))))
                (eval '(begin
                         (define-syntax maker
                           (er-macro-transformer
                            (lambda (form rename compare)
                              (list (rename 'define)
                                    (construct-identifier
                                     (cadr form)
                                     (string->symbol
                                      (string-append
                                       "make-"
                                       (symbol->string (identifier->symbol (cadr form))))))
                                    (caddr form)))))
                         (define-syntax maker-via
                           (syntax-rules () ((_ name value) (maker name value))))
                         (maker thing 1)
                         (maker-via other 2))
                      env)
                (eval '(list make-thing make-other) env)))
  (test-equal "from a renamed identifier, a name where the macro was defined"
              #(1 2)
              (let ((vector list))
                (s211-vector-of 1 2)))
  (test-equal "from the keyword, a name where the keyword was written" 6
              (s211-with-it 5 (+ it 1)))
  (test-equal "which a template's user doesn't see" 'outer
              (let ((it 'outer))
                (s211-with-it-via 5 it)))
  (test-equal "what it returns" '(#t #f other #t #f #t #t name)
              (s211-constructed name))
  (test-equal "for a form from a template" '(#t #f other #t #f #t #t name)
              (s211-constructed-via name))
  (test-equal "a name bound where the identifier was" 'local
              (let ((other 'local))
                (s211-other-of name)))
  (test-equal "also from a template" 'local
              (let ((other 'local))
                (s211-other-of-via name)))
  (test-assert "an identifier that isn't one"
               (s211-type-error? "construct-identifier expected an identifier, got 5"
                                 '(construct-identifier 5 'a)))
  (test-assert "a symbol that isn't one"
               (s211-type-error? "construct-identifier expected a symbol, got \"a\""
                                 '(construct-identifier 'a "a")))
  (test-assert "no arguments" (s211-type-error? "" '(construct-identifier)))
  (test-assert "one argument" (s211-type-error? "" '(construct-identifier 'a)))
  (test-assert "three arguments" (s211-type-error? "" '(construct-identifier 'a 'b 'c))))

;; The loop of the SRFI's second note, with `leave` where it has `exit`.
(define-syntax s211-loop
  (er-macro-transformer
   (lambda (x r c)
     (let ((body (cdr x)))
       `(,(r 'call-with-current-continuation)
         (,(r 'lambda) (leave)
          (,(r 'let) ,(r 'f) () ,@body (,(r 'f)))))))))

(define-syntax s211-foo
  (syntax-rules ()
    ((_ x) (s211-loop (leave x)))))

(define-syntax s211-loop-via
  (syntax-rules ()
    ((_ body) (s211-loop body))))

(define-syntax s211-define
  (er-macro-transformer
   (lambda (form rename compare)
     (list (rename 'define) (cadr form) (caddr form)))))
(define-syntax s211-define-via
  (syntax-rules () ((_ name value) (s211-define name value))))
(s211-define-via s211-defined-via 7)

(define-syntax s211-quote
  (er-macro-transformer
   (lambda (form rename compare)
     (list (rename 'quote) (cadr form)))))
(define-syntax s211-quote-via
  (syntax-rules () ((_ x) (s211-quote x))))

(define-syntax s211-identity
  (er-macro-transformer
   (lambda (form rename compare) (cadr form))))
(define-syntax s211-identity-via
  (syntax-rules () ((_ x) (s211-identity x))))
(define-syntax s211-both
  (syntax-rules () ((_ v) (s211-identity (let ((t 1)) (+ t v))))))

(test-group "explicit renaming: a symbol in the output is the keyword's user's"
  (test-equal "where the keyword is written" 1 (s211-loop (leave 1)))
  (test-equal "beside that user's variables" 2
              (let ((n 0))
                (s211-loop
                 (set! n (+ n 1))
                 (when (= n 2) (leave n)))))
  (test-equal "a template that writes the keyword" 42 (s211-foo 42))
  (test-equal "whose user's variable of that name is another" 42
              (let ((leave 42))
                (s211-foo leave)))
  (test-equal "a template's user doesn't see the symbol" '(users 3)
              (call-with-current-continuation
               (lambda (k)
                 (let ((leave (lambda (value) (k (list 'users value)))))
                   (s211-loop-via (leave 3)))))))

(test-group "explicit renaming: what the form has stays what it was"
  (test-equal "a name to define" 7 s211-defined-via)
  (test-equal "data" '(a "b" #(c d) (e . f) 1.5)
              (s211-quote-via (a "b" #(c d) (e . f) 1.5)))
  (test-equal "binding forms" 4
              (s211-identity-via
               (let ((a 1))
                 (let loop ((n a))
                   (if (> n 3) n (loop (+ n 1)))))))
  (test-equal "the template's names beside its user's" 11
              (let ((t 10))
                (s211-both t)))
  (test-equal "a bundled form in a template, around its user's forms" '(caught 5)
              (let-syntax ((try (syntax-rules ()
                                  ((_ body) (guard (e (#t (list 'caught e))) body)))))
                (let ((e 5))
                  (try (raise e))))))

(define-syntax s211-else?
  (er-macro-transformer
   (lambda (form rename compare) (compare (cadr form) 'else))))
(define-syntax s211-else-via?
  (syntax-rules () ((_ x) (s211-else? x))))
(define-syntax s211-real-else?
  (er-macro-transformer
   (lambda (form rename compare) (compare (cadr form) (rename 'else)))))

(define-syntax s211-compared
  (er-macro-transformer
   (lambda (form rename compare)
     (list (rename 'quote)
           (list (compare 'a 'a)
                 (compare 'a 'b)
                 (compare 'a (rename 'a))
                 (compare 1 1)
                 (compare "a" "a"))))))

(test-group "explicit renaming: compare"
  (test-equal "a symbol is the keyword's user's" '(#t #f #t)
              (list (s211-else? else)
                    (s211-else? other)
                    (let ((else 1)) (s211-else? else))))
  (test-equal "a renamed symbol is the macro's" '(#t #f #f)
              (list (s211-real-else? else)
                    (s211-real-else? other)
                    (let ((else 1)) (s211-real-else? else))))
  (test-equal "the keyword's user is a template" '(#t #f #f)
              (list (s211-else-via? else)
                    (s211-else-via? other)
                    (let ((else 1)) (s211-else-via? else))))
  (test-equal "symbols, and what isn't an identifier" '(#t #f #t #f #f)
              (s211-compared)))

;; A transformer's procedure is called as the program is compiled, before the
;; variables of the procedures around it have values.
(test-group "explicit renaming: local transformers"
  (test-equal "a procedure with variables of its own" 42
              (let ((n 1))
                (let-syntax ((m (er-macro-transformer
                                 (lambda (form rename compare)
                                   (let ((n 2)) (* n 21))))))
                  (m))))
  (test-equal "a local variable in what it returns" 3
              (let ((n 3))
                (let-syntax ((m (er-macro-transformer
                                 (lambda (form rename compare) (rename 'n)))))
                  (m))))
  (test-equal "a local variable that it reads" #t
              (s211-rejects?
               "m: a transformer is evaluated when the program is compiled, so it can't use the local variable n"
               '(let ((n 3))
                  (let-syntax ((m (er-macro-transformer
                                   (lambda (form rename compare) n))))
                    (m)))))
  (test-equal "a local variable that it assigns" #t
              (s211-rejects?
               "can't use the local variable n"
               '(let ((n 3))
                  (letrec-syntax ((m (er-macro-transformer
                                      (lambda (form rename compare) (set! n 4) 5))))
                    (m)))))
  (test-equal "a local procedure that it calls" #t
              (s211-rejects?
               "can't use the local variable twice"
               '(let ()
                  (define (twice x) (* 2 x))
                  (define-syntax m
                    (er-macro-transformer
                     (lambda (form rename compare) (twice 4))))
                  (m))))
  (test-equal "a named let's tag that it calls" #t
              (s211-rejects?
               "can't use the local variable again"
               '(let again ((i 0))
                  (let-syntax ((m (er-macro-transformer
                                   (lambda (form rename compare) (again 1)))))
                    (m)))))
  (test-equal "a parameter of the procedure it's in" #t
              (s211-rejects?
               "can't use the local variable n"
               '(define (f n)
                  (define-syntax m
                    (make-variable-transformer
                     (er-macro-transformer
                      (lambda (form rename compare) n))))
                  m))))

(define-syntax s211-answer
  (er-macro-transformer
   (lambda (form rename compare)
     (if (identifier? form)
         42
         (cons (rename 'list) (cdr form))))))

(define s211-was-variable-too 'variable)
(define-syntax s211-was-variable-too
  (er-macro-transformer
   (lambda (form rename compare) (list (rename 'quote) 'keyword))))

(test-group "macro uses"
  (test-equal "a keyword defined where a variable of its name was" 'keyword
              s211-was-variable-too)
  (test-equal "the keyword alone calls the transformer" 42 s211-answer)
  (test-equal "the keyword with operands" '(1 2) (s211-answer 1 2))
  (test-equal "the keyword alone, in a template" 42
              (let-syntax ((get (syntax-rules () ((_) s211-answer))))
                (get)))
  (test-equal "a syntax-rules keyword alone matches no rule" #t
              (s211-rejects? "k: syntax keyword used as a variable"
                             '(define-syntax k (syntax-rules () ((_ . _) 1)))
                             'k))
  (test-equal "a bundled form's keyword alone" #t
              (s211-rejects? "guard: syntax keyword used as a variable"
                             '(list guard)))
  (test-equal "a core form's keyword alone" #t
              (s211-rejects? "if: syntax keyword used as a variable"
                             '(list if))))

(define (s211-list-id) #'list)

(define-syntax s211-singleton
  (lambda (form)
    (list (s211-list-id) (cadr (unwrap-syntax form)))))

(define-syntax s211-via-singleton
  (syntax-rules () ((_ arg) (let ((arg-name 99)) (s211-singleton arg)))))

(define-syntax s211-temporaries
  (lambda (form)
    (let ((a (generate-identifier 'tmp)) (b (generate-identifier 'tmp)))
      (list #'let (list (list a 1) (list b 2))
            (list #'list a b (cadr form))))))

(define-syntax s211-low-variable
  (make-variable-transformer
   (lambda (form)
     (if (syntax-id? form)
         #'s211-cell
         (list #'set! #'s211-cell (caddr form))))))
(define s211-cell 0)

(test-group "low-level syntax"
  (test-equal "caller operand, definition-site operator" '(42)
              (let ((list #f) (x 42)) (s211-singleton x)))
  (test-equal "wrapper introduces its own binder" '(37)
              (let ((arg-name 37)) (s211-via-singleton arg-name)))
  (test-equal "helper retains its own lexical environment" '(42)
              (let ((list #f))
                (let-syntax ((one (lambda (form) (cons (s211-list-id) (cdr form)))))
                  (one 42))))
  (test-equal "template retains enclosing local variable" 17
              (let ((held 17))
                (let-syntax ((get (lambda (form) #'held)))
                  (let ((held 99)) (get)))))
  (test-equal "separately computed syntax binds references in the same expansion" 1
              (let-syntax ((one (lambda (form)
                                  (list #'let #'((x 1)) #'x))))
                (let ((x 2)) (one))))
  (test-equal "same spelling for separate temporaries" '(1 2 3)
              (let ((tmp 3)) (s211-temporaries tmp)))
  (test-equal "recursive local transformer can refer to a later keyword" 12
              (letrec-syntax ((first (let ((id #'second)) (lambda (_) (list id))))
                              (second (lambda (_) 12)))
                (first)))
  (test-equal "cycle in a quoted caller operand survives transcription" #t
              (let ((result (car (s211-singleton '#0=(a . #0#)))))
                (eq? result (cdr result))))
  (test-equal "datum-label sharing in a caller operand" #t
              (let ((result (car (s211-singleton '#(#0=(a b) #0#)))))
                (eq? (vector-ref result 0) (vector-ref result 1))))
  (test-equal "escaped template ellipsis" '...
              (identifier->symbol #'(... ...)))
  (test-equal "unbound fresh identifier" '(#t #f #f)
              (let ((a (generate-identifier)) (b (generate-identifier)))
                (list (free-identifier=? a a) (free-identifier=? a b)
                      (bound-identifier=? a b))))
  (test-equal "free and binding occurrences under shadowing" '(#f #t)
              (let ((x 1))
                (let ((outer #'x))
                  (let ((x 2))
                    (list (free-identifier=? outer #'x) (bound-identifier=? outer #'x))))))
  (test-equal "renamed binding" #t (free-identifier=? #'s211-assign! #'set!))
  (test-equal "outer pair, dotted tail and vector" '(a b c)
              (let ((pair (unwrap-syntax #'(a . #(b c)))))
                (cons (identifier->symbol (car pair))
                      (map identifier->symbol (vector->list (unwrap-syntax (cdr pair)))))))
  (test-equal "variable transformer assignment and reference" 42
              (begin (set! s211-low-variable 42) s211-low-variable))
  (test-assert "out-of-scope variable cannot accidentally resolve to a global"
               (s211-rejects? "identifier out of context"
                              '(import (only (srfi 211 low-level) syntax))
                              '(define x 8)
                              '(define (lost x) #'x)
                              '(define-syntax m (lambda (_) (lost 4)))
                              '(m)))
  (test-assert "ordinary symbol in a transformer result"
               (s211-rejects? "raw symbol" '(define-syntax m (lambda (f) 'a)) '(m))))

(test-end "srfi-211")
