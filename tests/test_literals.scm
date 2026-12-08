(import (scheme base)
        (scheme cxr)
        (scheme eval)
        (scheme read)
        (scheme write)
        (srfi 64)
        (srfi 211 explicit-renaming)
        (prefix (only builtins str isinstance SyntaxError) py-)
        (rename (only operator contains) (contains py-contains)))

;; R7RS 2.4: a literal can have datum labels in it, and a literal is the one
;; part of a program that can be circular. These compare parts with `eq?`
;; and compare what `write` gives, and never a circular datum with `equal?`.

(define (lit-written datum)
  (let ((out (open-output-string)))
    (write datum out)
    (get-output-string out)))

(define lit-ring '#0=(a b . #0#))
(define (lit-ring-of-body) '#0=(a b . #0#))
(define lit-vector '#0=#(a #0#))
(define lit-unquoted-vector #0=#(a #0#))

(test-group "circular literals"
  (test-equal "a circular list" '(a b a b)
              (list (car lit-ring) (cadr lit-ring)
                    (caddr lit-ring) (car (cdddr lit-ring))))
  (test-assert "is one list" (eq? lit-ring (cddr lit-ring)))
  (test-equal "as write has it" "#0=(a b . #0#)" (lit-written lit-ring))
  (test-equal "in a procedure" '(a #t)
              (let ((ring (lit-ring-of-body)))
                (list (caddr ring) (eq? ring (cddr ring)))))
  (test-equal "in an expression" 'b (cadr (cddr '#0=(a b . #0#))))
  (test-assert "a vector that has itself in it"
               (eq? lit-vector (vector-ref lit-vector 1)))
  (test-equal "as write has it" "#0=#(a #0#)" (lit-written lit-vector))
  (test-assert "a vector that isn't quoted"
               (eq? lit-unquoted-vector (vector-ref lit-unquoted-vector 1)))
  (test-equal "a list that is its own first element" '(#t b)
              (let ((x '#0=(#0# b)))
                (list (eq? x (car x)) (cadr x))))
  (test-equal "a cycle through a list and a vector" "(1 #0=(a #(b #0#)) 2)"
              (lit-written '(1 #0=(a #(b #0#)) 2)))
  (test-equal "a cycle that starts inside a list" "(x y . #0=(a b . #0#))"
              (lit-written '(x y . #0=(a b . #0#))))
  (test-equal "two labels" "#0=(a #1=(b #0# . #1#))"
              (lit-written '#0=(a #1=(b #0# . #1#))))
  (test-equal "a cycle with a string, a character and numbers in it"
              "#0=(\"s\" #\\c 1.5 1/2 . #0#)"
              (lit-written '#0=("s" #\c 1.5 1/2 . #0#)))
  (test-equal "a long one" '(10000 0 #t)
              (let* ((ring (eval (list 'quote
                                       (let ((items (make-list 10000 0)))
                                         (set-cdr! (list-tail items 9999) items)
                                         items))
                                 (environment '(scheme base))))
                     (last (list-tail ring 9999)))
                (list (let count ((n 1) (rest (cdr ring)))
                        (if (eq? rest ring) n (count (+ n 1) (cdr rest))))
                      (car last)
                      (eq? (cdr last) ring)))))

(test-group "shared parts of a literal"
  (test-assert "a part with a label is one object"
               (let ((x '(#0=(a) #0#)))
                 (eq? (car x) (cadr x))))
  (test-assert "a vector with a label is one object"
               (let ((x '(#0=#(a) . #0#)))
                 (eq? (car x) (cdr x))))
  (test-assert "the tail of a list"
               (let ((x '((1 . #0=(2 3)) #0#)))
                 (eq? (cdar x) (cadr x))))
  (test-equal "as write has it" "((a) (a))" (lit-written '(#0=(a) #0#))))

(define-syntax lit-second
  (syntax-rules () ((_ first second) second)))
(define-syntax lit-quoted
  (syntax-rules () ((_ datum) 'datum)))
(define-syntax lit-quoted-twice
  (syntax-rules () ((_ datum) '(datum datum))))
(define-syntax lit-er-second
  (er-macro-transformer
   (lambda (form rename compare) (caddr form))))
(define-syntax lit-er-quoted
  (er-macro-transformer
   (lambda (form rename compare) (rename `(quote ,(cadr form))))))
;; The procedure takes the datum apart and puts a part of it in what it returns.
(define-syntax lit-er-quoted-tail
  (er-macro-transformer
   (lambda (form rename compare) `(,(rename 'quote) ,(cdr (cadr form))))))
(define-syntax lit-er-in-template
  (syntax-rules () ((_ datum) (lit-er-quoted datum))))
(define lit-here 'global)
(define-syntax lit-er-listed
  (er-macro-transformer
   (lambda (form rename compare)
     (rename `(list ,(cadr form) (car (quote ,(caddr form))))))))
;; (keyword name datum body): the body with name as the datum's first element.
(define-syntax lit-er-bound
  (er-macro-transformer
   (lambda (form rename compare)
     `(let ((,(cadr form) (car (quote ,(caddr form))))) ,(cadddr form)))))
(define-syntax lit-er-bound-via
  (syntax-rules () ((_ name datum body) (lit-er-bound name datum body))))
(define-syntax lit-shared-template
  (syntax-rules () ((_) '(#0=(a) #0#))))
(define-syntax lit-er-ring
  (er-macro-transformer
   (lambda (form rename compare) (list (rename 'quote) '#0=(a b . #0#)))))

(test-group "circular literals in the uses of macros"
  (test-equal "in the body of when" 'a (when #t (caddr '#0=(a b . #0#))))
  (test-equal "in a let binding" 'a
              (let ((ring '#0=(a b . #0#))) (caddr ring)))
  (test-equal "in a clause of cond" 'a
              (cond (#f 1) (else (caddr '#0=(a b . #0#)))))
  (test-equal "in a clause of case" 'a
              (case 'x ((y) 1) ((x) (caddr '#0=(a b . #0#)))))
  (test-equal "in the body of guard" 'a
              (guard (e (#t 'raised)) (caddr '#0=(a b . #0#))))
  (test-equal "in the body of parameterize" 'a
              (parameterize () (caddr '#0=(a b . #0#))))
  (test-equal "as an argument of a syntax-rules macro" 'a
              (caddr (lit-second 1 '#0=(a b . #0#))))
  (test-equal "quoted by a syntax-rules macro" "#0=(a b . #0#)"
              (lit-written (lit-quoted #0=(a b . #0#))))
  (test-equal "a datum that a template has twice" '((a) (a))
              (lit-quoted-twice (a)))
  (test-equal "a circular one that a template has twice" "(#0=(a . #0#) #0#)"
              (lit-written (lit-quoted-twice #0=(a . #0#))))
  (test-equal "as an argument of an er-macro-transformer macro" 'a
              (caddr (lit-er-second 1 '#0=(a b . #0#))))
  (test-equal "quoted by one" "#0=(a b . #0#)"
              (lit-written (lit-er-quoted #0=(a b . #0#))))
  (test-equal "a vector quoted by one" "#0=#(a (b #0#))"
              (lit-written (lit-er-quoted #0=#(a (b #0#)))))
  (test-equal "a vector that has only itself in it, quoted by one" "#0=#(a #0#)"
              (lit-written (lit-er-quoted #0=#(a #0#))))
  (test-equal "rename leaves the identifiers of a form that has a cycle in it"
              '(local a)
              (let ((lit-here 'local))
                (lit-er-listed lit-here #0=(a . #0#))))
  (test-equal "a name of such a form binds its user's variable" '(a)
              (lit-er-bound v #0=(a . #0#) (list v)))
  (test-equal "also from a template" '(a)
              (lit-er-bound-via v #0=(a . #0#) (list v)))
  (test-equal "with a symbol that names a variable here" "#0=(car lit-ring . #0#)"
              (lit-written (lit-er-quoted #0=(car lit-ring . #0#))))
  (test-equal "a part of the datum" "#0=(b a . #0#)"
              (lit-written (lit-er-quoted-tail #0=(a b . #0#))))
  (test-equal "from a template" "#0=(a b . #0#)"
              (lit-written (lit-er-in-template #0=(a b . #0#)))))

;; R7RS 2.4 has a cycle anywhere else in a program as an error, quasiquote
;; included. These are syntax errors that say so.
(define (lit-syntax-error? text form)
  (guard (e ((py-isinstance e py-SyntaxError) (py-contains (py-str e) text)))
    (eval form (environment '(scheme base) '(srfi 211 identifier-syntax)))
    #f))

(test-group "a cycle that isn't in a literal"
  (test-assert "in a syntax-rules template"
               (lit-syntax-error?
                "syntax-rules can't have a cycle in it"
                '(define-syntax ring (syntax-rules () ((_) '#0=(a b . #0#))))))
  (test-assert "in a syntax-rules pattern"
               (lit-syntax-error?
                "syntax-rules can't have a cycle in it"
                '(define-syntax ring (syntax-rules () ((_ . #0=(a . #0#)) 1)))))
  (test-assert "in the rules of syntax-rules"
               (lit-syntax-error?
                "syntax-rules can't have a cycle in it"
                '(define-syntax ring (syntax-rules () . #0=(((_) 1) . #0#)))))
  (test-assert "in let-syntax"
               (lit-syntax-error?
                "syntax-rules can't have a cycle in it"
                '(let-syntax ((ring (syntax-rules () ((_) '#0=(a b . #0#)))))
                   (ring))))
  (test-assert "in identifier-syntax"
               (lit-syntax-error?
                "identifier-syntax can't have a cycle in it"
                '(define-syntax ring (identifier-syntax '#0=(a b . #0#)))))
  (test-assert "in a quasiquote"
               (lit-syntax-error? "a quasiquote template can't have a cycle in it"
                                  '(quasiquote #0=(a b . #0#))))
  (test-assert "a list in a quasiquote that is its own first element"
               (lit-syntax-error? "a quasiquote template can't have a cycle in it"
                                  '(quasiquote (1 #0=(#0# b)))))
  (test-assert "a vector in a quasiquote"
               (lit-syntax-error? "a quasiquote template can't have a cycle in it"
                                  '(quasiquote #0=#(a #0#))))
  (test-assert "in a quasiquote with an unquote in it"
               (lit-syntax-error? "a quasiquote template can't have a cycle in it"
                                  '(quasiquote #0=((unquote (+ 1 2)) b . #0#))))
  (test-equal "a part a syntax-rules template has twice" '((a) (a))
              (lit-shared-template))
  (test-equal "a part a quasiquote has twice" '((a) (a) 3)
              `(#0=(a) #0# ,(+ 1 2)))
  (test-equal "a circular literal in an expression that a quasiquote unquotes"
              '(1 a)
              `(1 ,(caddr '#0=(a b . #0#))))
  (test-equal "a transformer's procedure can return one" "#0=(a b . #0#)"
              (lit-written (lit-er-ring))))

(test-group "circular literals given to eval"
  (test-equal "read with the program" 'a
              (caddr (eval ''#0=(a b . #0#) (environment '(scheme base)))))
  (test-equal "built by the program" "#0=(a b . #0#)"
              (let ((ring (list 'a 'b)))
                (set-cdr! (cdr ring) ring)
                (lit-written (eval (list 'quote ring) (environment '(scheme base)))))))

;; R7RS 6.1: equal? must always terminate, even if its arguments are
;; circular. Two data are equal? when they'd be written the same way with
;; every datum label written out, however far that goes.
(define (lit-ring-of count item)
  (let ((ring (make-list count item)))
    (set-cdr! (list-tail ring (- count 1)) ring)
    ring))
(define (lit-nested depth bottom)
  (let loop ((depth depth) (nested bottom))
    (if (= depth 0) nested (loop (- depth 1) (list nested)))))

(test-group "equal? of data with cycles in it"
  (test-assert "two circular lists"
               (equal? '#0=(a b . #0#) '#0=(a b . #0#)))
  (test-assert "one written with the cycle twice around"
               (equal? '#0=(a b . #0#) '#0=(a b a b . #0#)))
  (test-assert "one written with a part ahead of the cycle"
               (equal? '#0=(a b . #0#) '(a . #0=(b a . #0#))))
  (test-equal "that differ in an element" #f
              (equal? '#0=(a b . #0#) '#0=(a c . #0#)))
  (test-equal "that differ the second time around" #f
              (equal? '#0=(a b . #0#) '#0=(a b a c . #0#)))
  (test-equal "a circular list and a list that ends" '(#f #f)
              (list (equal? '#0=(a b . #0#) '(a b a b))
                    (equal? '(a b a b) '#0=(a b . #0#))))
  (test-assert "vectors that have themselves in them"
               (equal? '#0=#(a #0#) '#0=#(a #0#)))
  (test-equal "that differ" '(#f #f)
              (list (equal? '#0=#(a #0#) '#0=#(b #0#))
                    (equal? '#0=#(a #0#) '#0=#(a #0# a))))
  (test-assert "vectors that are their own first elements"
               (equal? '#0=#(#0# a) '#0=#(#0# a)))
  (test-equal "that differ after them" '(#f #f #f)
              (list (equal? '#0=#(#0# a) '#0=#(#0# b))
                    (equal? '#0=#(#0# a) '#0=#(#0# a a))
                    (equal? '#0=#(#0# a a) '#0=#(#0# a))))
  (test-equal "that have vectors of different lengths after them" '(#f #f)
              (list (equal? '#0=#(#0# #(a)) '#0=#(#0# #(a a)))
                    (equal? '#0=#(#0# #(a a)) '#0=#(#0# #(a)))))
  (test-equal "vectors of different lengths" '(#f #f)
              (list (equal? #(1 2) #(1 2 3)) (equal? #(1 2 3) #(1 2))))
  (test-assert "circular lists with a long part ahead of the cycle"
               (equal? (append (make-list 100 'a) '#0=(a b . #0#))
                       (append (make-list 101 'a) '#0=(b a . #0#))))
  (test-equal "that differ in the cycle" #f
              (equal? (append (make-list 100 'a) '#0=(a b . #0#))
                      (append (make-list 101 'a) '#0=(b c . #0#))))
  (test-assert "lists that are their own first elements"
               (equal? '#0=(#0# b) '#0=(#0# b)))
  (test-equal "that differ" #f (equal? '#0=(#0# b) '#0=(#0# c)))
  (test-assert "cycles through a list and a vector"
               (equal? '(1 #0=(a #(b #0#)) 2) '(1 #0=(a #(b (a #(b #0#)))) 2)))
  (test-equal "that differ" #f
              (equal? '(1 #0=(a #(b #0#)) 2) '(1 #0=(a #(c #0#)) 2)))
  (test-assert "long circular lists of different lengths"
               (equal? (lit-ring-of 9999 0) (lit-ring-of 10000 0)))
  (test-equal "that differ in their last elements" #f
              (let ((ring (lit-ring-of 10000 0)))
                (set-car! (list-tail ring 9999) 1)
                (equal? (lit-ring-of 10000 0) ring)))
  (test-assert "lists nested deeper than procedure calls go"
               (equal? (lit-nested 200000 'a) (lit-nested 200000 'a)))
  (test-equal "that differ at the bottom" #f
              (equal? (lit-nested 200000 'a) (lit-nested 200000 'b)))
  (test-equal "member and assoc of a circular list" '(#t #t)
              (let ((ring '#0=(a b . #0#)))
                (list (pair? (member '#0=(a b . #0#) (list 1 ring 2)))
                      (pair? (assoc '#0=(a b . #0#) (list (cons 1 2) (cons ring 3)))))))
  (test-equal "test-equal of circular lists" '#0=(a b . #0#) lit-ring))

;; R7RS 2.4: it is an error for a program to have a circular reference
;; except in a literal. The compiler says so where it would otherwise never
;; end. Each form is read from its text, as `eval` can be given a form that
;; a program built, and is one that needs a list where it has a cycle.
(define lit-env
  (environment '(scheme base) '(scheme case-lambda) '(scheme lazy)
               '(srfi 139) '(srfi 177) '(srfi 211 explicit-renaming)))
(eval '(begin
         (define x 0)
         (define p (make-parameter 0))
         (define-syntax many (syntax-rules () ((_ x ...) '(x ...))))
         (define-syntax pairs (syntax-rules () ((_ (x y) ...) '(x ...))))
         (define-syntax quote-rest (syntax-rules () ((_ . rest) 'rest)))
         (define-syntax er-rest
           (er-macro-transformer
            (lambda (form rename compare) (list (rename 'quote) (cdr form)))))
         (define-syntax-parameter sp (syntax-rules () ((_) 0)))
         ;; `(inside count datum)` is `datum`, after `count` uses that each
         ;; return the form they were given inside a `begin`.
         (define inside-uses 0)
         (define-syntax inside
           (er-macro-transformer
            (lambda (form rename compare)
              (set! inside-uses (+ inside-uses 1))
              (if (> inside-uses (cadr form))
                  (car (cddr form))
                  (list (rename 'begin) form)))))
         (define-syntax both (syntax-rules () ((_ e) (list e e))))
         (define-syntax both-forms (syntax-rules () ((_ e) (begin e e)))))
      lit-env)

;; What compiling the form written as `text` says: the message of its syntax
;; error, or the form's value.
(define (lit-compile text)
  (lit-compile-form (read (open-input-string text))))
(define (lit-compile-form form)
  (eval '(set! inside-uses 0) lit-env)
  (guard (e ((py-isinstance e py-SyntaxError) (py-str e)))
    (eval form lit-env)))
;; A list of `count` zeros that ends in a circular list of one.
(define (lit-lasso count)
  (let ((ring (list 0)))
    (set-cdr! ring ring)
    (append (make-list count 0) ring)))
;; Whether each is a syntax error, whatever it says: #t, or the ones that aren't.
(define (lit-syntax-errors? . texts)
  (let loop ((texts texts) (wrong '()))
    (cond ((null? texts) (if (null? wrong) #t (reverse wrong)))
          ((string? (lit-compile (car texts))) (loop (cdr texts) wrong))
          (else (loop (cdr texts) (cons (car texts) wrong))))))

(test-group "a circular list where the program has a list"
  (test-equal "the arguments of a call"
              "a procedure call must be a proper list: (+ . #0=(1 . #0#))"
              (lit-compile "(+ . #0=(1 . #0#))"))
  (test-equal "the forms of begin" "begin can't be a circular list"
              (lit-compile "(begin . #0=((car '(1)) . #0#))"))
  (test-equal "a body" "let body can't be a circular list"
              (lit-compile "(let ((a 1)) . #0=(a . #0#))"))
  (test-equal "the formals of a procedure that's called where it's written"
              "the formals of lambda can't be a circular list"
              (lit-compile "((lambda #0=(a . #0#) a) 1)"))
  (test-equal "the formals of define-values"
              "the formals of define-values can't be a circular list"
              (lit-compile "(define-values #0=(a . #0#) (values 1))"))
  (test-equal "what a syntax-rules pattern repeats"
              "a use of many can't be a circular list"
              (lit-compile "(many . #0=(a . #0#))"))
  (test-equal "the same in the body of when"
              "a use of when can't be a circular list"
              (lit-compile "(when #t . #0=(1 . #0#))"))
  (test-equal "core forms" #t
              (lit-syntax-errors?
               "(define (f a) . #0=(a . #0#))"
               "(lambda #0=(a . #0#) a)"
               "(define (f . #0=(a . #0#)) a)"
               "(let #0=((a 1) . #0#) a)"
               "(let loop #0=((a 1) . #0#) a)"
               "(let* #0=((a 1) . #0#) a)"
               "(letrec #0=((a 1) . #0#) a)"
               "(letrec* #0=((a 1) . #0#) a)"
               "(if #t 1 . #0=(2 . #0#))"
               "(set! x . #0=(1 . #0#))"
               "(quote . #0=(a . #0#))"
               "(case 1 . #0=(((2) 1) . #0#))"
               "(case 1 (#0=(2 . #0#) 1) (else 3))"
               "(do #0=((i 0 (+ i 1)) . #0#) ((= i 1) i))"
               "(do ((i 0 (+ i 1))) ((= i 1) i) . #0=(i . #0#))"
               "(define-syntax m . #0=(1 . #0#))"
               "(let-syntax #0=((m (syntax-rules () ((_) 1))) . #0#) (m))"
               "(letrec-syntax #0=((m (syntax-rules () ((_) 1))) . #0#) (m))"
               "(define-syntax-parameter sp2 . #0=(1 . #0#))"
               "(syntax-parameterize #0=((sp (syntax-rules () ((_) 1))) . #0#) 1)"
               "(include . #0=(\"nothing.scm\" . #0#))"
               "((lambda (a) a) . #0=(1 . #0#))"
               "(string-append . #0=(\"a\" . #0#))"))
  (test-equal "derived forms" #t
              (lit-syntax-errors?
               "(unless #f . #0=(1 . #0#))"
               "(cond . #0=((#f 1) . #0#))"
               "(cond (#f . #0=(1 . #0#)) (else 2))"
               "(and . #0=(1 . #0#))"
               "(or . #0=(#f . #0#))"
               "(guard (e . #0=((#f 1) . #0#)) 1)"
               "(guard (e (#t 1)) . #0=(1 . #0#))"
               "(parameterize #0=((p 1) . #0#) 1)"
               "(let-values #0=(((a) 1) . #0#) a)"
               "(let*-values #0=(((a) 1) . #0#) a)"
               "(case-lambda . #0=(((a) a) . #0#))"
               "(define-record-type point . #0=((make-point) . #0#))"
               "(define-record-type point (make-point . #0=(x . #0#)) point? (x point-x))"
               "(pairs . #0=((a b) . #0#))"
               "(define/kw (f a . #0=(b . #0#)) a)"
               "(call/kw list . #0=(1 . #0#))"))
  (test-equal "cond-expand, import and define-library" #t
              (lit-syntax-errors?
               "(cond-expand . #0=(((library (no such)) 1) . #0#))"
               "(cond-expand (else . #0=(1 . #0#)))"
               "(cond-expand (#0=(and . #0#) 1) (else 2))"
               "(cond-expand (#0=(and #0#) 1) (else 2))"
               "(cond-expand ((library #0=(scheme #0#)) 1) (else 2))"
               "(import . #0=((scheme base) . #0#))"
               "(import #0=(only #0# car))"
               "(import (only (scheme base) . #0=(car . #0#)))"
               "(define-library (lit one) . #0=((export) . #0#))"
               "(define-library (lit two) (import (scheme base)) (begin . #0=((car '(1)) . #0#)))"
               "(define-library (lit three) (export . #0=(a . #0#)))"))
  (test-equal "a list of 32 forms, and of 33, 64 and 65, isn't circular"
              '(32 33 64 65)
              (map (lambda (count)
                     (eval (cons 'begin (append (make-list (- count 1) 0) (list count)))
                           lit-env))
                   '(32 33 64 65)))
  ;; A list is looked for where it started again, and it needn't come back there.
  (test-equal "a circular list after 20 forms, and after 40, 70 and 200"
              (make-list 4 "begin can't be a circular list")
              (map (lambda (count) (lit-compile-form (cons 'begin (lit-lasso count))))
                   '(20 40 70 200)))
  (test-equal "the same in a use of a macro"
              (make-list 4 "a use of many can't be a circular list")
              (map (lambda (count) (lit-compile-form (cons 'many (lit-lasso count))))
                   '(20 40 70 200)))
  (test-equal "a long argument list" 5000
              (eval (cons '+ (make-list 5000 1)) lit-env)))

(test-group "a form that is a part of itself"
  (test-equal "an argument of a call"
              "#0=(list 1 #0#) is a part of itself, and only a literal can be circular"
              (lit-compile "#0=(list 1 #0#)"))
  (test-equal "inside another form"
              "#0=(car #0#) is a part of itself, and only a literal can be circular"
              (lit-compile "(list 1 #0=(car #0#))"))
  (test-equal "a use of a macro"
              "#0=(when #t #0#) is a part of itself, and only a literal can be circular"
              (lit-compile "#0=(when #t #0#)"))
  (test-equal "in a body"
              "#0=(when #t #0#) is a part of itself, and only a literal can be circular"
              (lit-compile "(let () #0=(when #t #0#))"))
  (test-equal "a begin among its own forms"
              "#0=(begin #0#) is a part of itself, and only a literal can be circular"
              (lit-compile "#0=(begin #0#)"))
  (test-equal "a begin in a body"
              "#0=(begin 2 #0#) is a part of itself, and only a literal can be circular"
              (lit-compile "(let () 1 #0=(begin 2 #0#))"))
  (test-equal "the others" #t
              (lit-syntax-errors?
               "(begin 1 #0=(begin 2 #0#))"
               "(let () #0=(begin #0#))"
               "(lambda () #0=(when #t #0#))"
               "(let () (define x #0=(when #t #0#)) x)"
               "#0=(let ((a #0#)) a)"
               "#0=(lambda () #0#)"
               "#0=(define x #0#)"
               "#0=(set! x #0#)"
               "#0=(quasiquote (unquote #0#))"
               "#0=(guard (e (#t 1)) #0#)"
               "#0=(parameterize ((p 1)) #0#)"
               "#0=(case 1 ((1) #0#))"
               "#0=(do ((i 0 (+ i 1))) ((= i 1) #0#))"
               "#0=(let-syntax () #0#)"
               "#0=(delay #0#)"
               "#0=(case-lambda (() #0#))"
               "#0=(#0# 1)"
               "#0=((lambda (a) a) #0#)"
               "(let #0=((a #0#)) a)"
               "(let loop ((i 0)) #0=(if (< i 3) (loop (+ i 1)) #0#))"
               "(define-library (lit four) #0=(begin #0#))"
               "(define-library (lit five) (import (scheme base)) (begin #0=(begin #0#)))"))
  ;; These have a cycle that is in a literal once they're expanded.
  (test-equal "a circular list that a macro quotes" '(a a a)
              (list (car (lit-compile "(quote-rest . #0=(a . #0#))"))
                    (cadr (lit-compile "(quote-rest . #0=(a . #0#))"))
                    (car (lit-compile "(er-rest . #0=(a . #0#))"))))
  (test-equal "a form that a macro's procedure returns inside its expansion" '(1 2 3)
              (lit-compile "(list 1 (inside 1 2) 3)"))
  ;; The procedure is given the form as it was written when a literal in it
  ;; is circular, so what it returns has that very form in it.
  (test-equal "the same of a form with a circular literal in it" '(1 a 3)
              (lit-compile "(list 1 (car (inside 1 '#0=(a . #0#))) 3)"))
  (test-equal "returned twice" '(1 a 3)
              (lit-compile "(list 1 (car (inside 2 '#0=(a . #0#))) 3)"))
  (test-equal "where its begin is spliced into a body" 'a
              (lit-compile "(let () (car (inside 1 '#0=(a . #0#))))"))
  (test-equal "a form of a body that is returned twice" 'a
              (car (lit-compile "(let () (inside 2 '#0=(a . #0#)))")))
  (test-equal "the same of a top-level form" 'a
              (car (lit-compile "(inside 2 '#0=(a . #0#))")))
  (test-equal "a form that is written once and expanded twice" '(3 3)
              (lit-compile "(both (+ 1 2))"))
  (test-equal "a begin that is written once and spliced twice" 4
              (lit-compile "(let () (both-forms (begin (set! x (+ x 2)))) x)")))
