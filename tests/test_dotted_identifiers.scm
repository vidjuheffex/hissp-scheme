(import (scheme base)
        (scheme eval)
        (scheme write)
        (srfi 64))

;; This program doesn't import `dot-syntax` from `(scheme python)`, so an
;; identifier with a dot in it is an identifier like any other, as in R7RS.

(import (prefix (only (scheme base) car cdr) b.)
        (rename (only (scheme base) list) (list make.list)))

(test-begin "dotted identifiers")

(define a.b 1)
(define a... 7)
(define .leading 2)
(define sys..argv 3)
(define trailing. 4)
(define .. 5)
(define (.method object) (list 'called object))

(test-equal "a variable with a dot" 1 a.b)
(test-equal "a variable that ends in dots" 7 a...)
(test-equal "a variable that starts with a dot" 2 .leading)
(test-equal "a variable with two dots" 3 sys..argv)
(test-equal "a variable that ends in a dot" 4 trailing.)
(test-equal "a variable of two dots" 5 ..)
(test-equal "a procedure that starts with a dot" '(called 1) (.method 1))
;; A variable's dot is `_Zdot_` in Python, and a name written that way is its own.
(test-equal "a name spelled like a dot" '(1 2)
            (let ((x.y 1) (x_Zdot_y 2)) (list x.y x_Zdot_y)))

(set! a.b 10)
(test-equal "assigned" 10 a.b)

(test-equal "a parameter" 3 ((lambda (x.y) (+ x.y 1)) 2))
(test-equal "a rest parameter" '(1 2) ((lambda rest.args rest.args) 1 2))
(test-equal "a let variable" 5 (let ((x.y 2) (x.z 3)) (+ x.y x.z)))
(test-equal "an assigned let variable" 3 (let ((x.y 2)) (set! x.y 3) x.y))
(test-equal "a loop variable" 3 (let loop.again ((i.n 0)) (if (< i.n 3) (loop.again (+ i.n 1)) i.n)))
(test-equal "a do variable" 3 (do ((i.n 0 (+ i.n 1))) ((= i.n 3) i.n)))
(test-equal "a body's definition" '(2 3)
            (let ()
              (define inner.value 2)
              (define (inner.next) (+ inner.value 1))
              (list inner.value (inner.next))))
(test-equal "a variable isn't an attribute of another" '(1 2)
            (let ((port 1) (port.name 2)) (list port port.name)))

(test-equal "a symbol" "a.b" (symbol->string 'a.b))
(test-assert "a symbol is the one its string names" (eq? 'a.b (string->symbol "a.b")))
(test-assert "a symbol written with bars" (eq? 'a.b '|a.b|))
(test-equal "a variable written with bars" 10 |a.b|)
(test-equal "symbols in a list" '("x.y" ".z" "w..v" "u...")
            (map symbol->string '(x.y .z w..v u...)))
(test-equal "a dotted pair is still a pair" '(1 . 2) (cons 1 2))
(test-equal "a case label" 'found (case 'a.b ((a.b) 'found) (else 'missed)))

(define-syntax define.pair
  (syntax-rules ()
    ((_ first.name second.name value)
     (begin (define first.name value) (define second.name value)))))
(define.pair left.side right.side 6)
(test-equal "a macro and its pattern variables" '(6 6) (list left.side right.side))

(define-syntax swap.values
  (syntax-rules ()
    ((_ a b) (let ((held.value a)) (set! a b) (set! b held.value)))))
(test-equal "a variable a template binds" '(2 1)
            (let ((held.value 1) (other.value 2))
              (swap.values held.value other.value)
              (list held.value other.value)))
(define template.value 9)
(define-syntax read.template (syntax-rules () ((_) template.value)))
(test-equal "a template's free variable" 9 (let ((template.value 0)) (read.template)))

(define-record-type point.type
  (make.point x.value y.value)
  point.type?
  (x.value point.x set-point.x!)
  (y.value point.y))
(define a.point (make.point 3 4))
(test-assert "a record type's predicate" (point.type? a.point))
(test-equal "a record's fields" '(3 4) (list (point.x a.point) (point.y a.point)))
(set-point.x! a.point 5)
(test-equal "a record's modifier" 5 (point.x a.point))
(test-equal "a record written" "#<point.type x.value: 5 y.value: 4>"
            (let ((port (open-output-string)))
              (write a.point port)
              (get-output-string port)))

(test-equal "a guard's variable" 'raised (guard (condition.object (#t condition.object)) (raise 'raised)))
(define level.parameter (make-parameter 1))
(test-equal "a parameter object" 2 (parameterize ((level.parameter 2)) (level.parameter)))
(test-equal "let-values variables" '(1 2)
            (let-values (((first.value second.value) (values 1 2)))
              (list first.value second.value)))
(define-values (one.value . rest.values) (values 1 2 3))
(test-equal "define-values variables" '(1 (2 3)) (list one.value rest.values))
(test-equal "a letrec variable" 120
            (letrec ((fact.of (lambda (n.value) (if (= n.value 0) 1 (* n.value (fact.of (- n.value 1)))))))
              (fact.of 5)))
(test-equal "quasiquoted" '(a.b 10) `(a.b ,a.b))

(include-ci "include_ci_dotted.scm")
(test-equal "include-ci folds dotted identifiers" '(4 5 6)
            (list folded.name folded..name .folded))

(test-equal "a prefix that ends in a dot" '(1 (2)) (list (b.car '(1 2)) (b.cdr '(1 2))))
(test-equal "an import renamed" '(1 2) (make.list 1 2))

(test-error "the dot syntax isn't here" #t (eval '(.upper "ab") (environment '(scheme base))))

(define plain (environment '(scheme base)))
(test-equal "evaluated" 3 (eval '(begin (define p.q 3) p.q) plain))
(test-equal "evaluated, of a symbol made from a string" 3
            (eval (string->symbol "p.q") plain))
(test-equal "evaluated with the dot syntax" "AB"
            (eval '(.upper "ab")
                  (environment '(scheme base) '(only (scheme python) dot-syntax))))
(test-equal "evaluated with all of (scheme python)" "AB"
            (eval '(.upper "ab") (environment '(scheme base) '(scheme python))))
(test-error "evaluated with (scheme python) less the dot syntax" #t
            (eval '(.upper "ab")
                  (environment '(scheme base) '(except (scheme python) dot-syntax))))
(test-equal "the dot syntax under another name" "AB"
            (eval '(.upper "ab")
                  (environment '(scheme base)
                               '(rename (only (scheme python) dot-syntax)
                                        (dot-syntax python-dots)))))

(test-end "dotted identifiers")
