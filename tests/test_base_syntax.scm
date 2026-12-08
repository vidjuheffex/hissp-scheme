(import (scheme base)
        (scheme case-lambda)
        (scheme write)
        (srfi 64))

(define-record-type <point>
  (make-point x y)
  point?
  (x point-x set-point-x!)
  (y point-y))

(define-record-type <partial>
  (make-partial b)
  partial?
  (a partial-a set-partial-a!)
  (b partial-b))

(define-record-type <all-fields> make-all-fields all-fields?
  (first all-fields-first)
  (second all-fields-second))

(define-record-type <no-constructor> #f no-constructor?
  (value no-constructor-value))

(test-begin "define-record-type")
(define p (make-point 1 2))
(test-assert "predicate" (point? p))
(test-equal "predicate other" #f (point? 5))
(test-equal "predicate other record" #f (point? (make-partial 1)))
(test-equal "accessor x" 1 (point-x p))
(test-equal "accessor y" 2 (point-y p))
(set-point-x! p 10)
(test-equal "modifier" 10 (point-x p))
(test-error "accessor type check" TypeError (point-x (make-partial 1)))
(test-error "modifier type check" TypeError (set-point-x! 'nope 1))
(test-error "constructor arity" TypeError (make-point 1))
(test-equal "constructor subset" 7 (partial-b (make-partial 7)))
(define partial (make-partial 7))
(set-partial-a! partial 'set-later)
(test-equal "field outside constructor" 'set-later (partial-a partial))
(test-equal "bare constructor name takes all fields"
            '(1 2)
            (let ((r (make-all-fields 1 2)))
              (list (all-fields-first r) (all-fields-second r))))
(test-equal "no constructor" #f (no-constructor? 1))
(test-assert "type is bound" (procedure? make-point))
(test-equal "write" "#<point x: 10 y: 2>"
            (let ((port (open-output-string)))
              (write p port)
              (get-output-string port)))
(test-equal "records are not vectors" #f (vector? p))
(test-equal "equal? is identity" #f (equal? (make-point 1 2) (make-point 1 2)))
(test-assert "eqv? same record" (eqv? p p))

(define (local-record)
  (define-record-type node (make-node value next) node?
    (value node-value)
    (next node-next))
  (node-value (node-next (make-node 1 (make-node 2 '())))))
(test-equal "internal define-record-type" 2 (local-record))
(test-end "define-record-type")

(define-values (dv-a dv-b) (values 1 2))
(define-values (dv-head . dv-tail) (values 1 2 3))
(define-values dv-all (values 4 5))
(define-values () (values))

(test-begin "define-values")
(test-equal "fixed" '(1 2) (list dv-a dv-b))
(test-equal "rest" '(1 (2 3)) (list dv-head dv-tail))
(test-equal "all" '(4 5) dv-all)
(test-equal "single value" 9 (let () (define-values (x) 9) x))
(define (internal)
  (define-values (q r) (floor/ 17 5))
  (define sum (+ q r))
  (list q r sum))
(test-equal "internal" '(3 2 5) (internal))
(test-error "too few values" TypeError
            (let () (define-values (x y) (values 1)) x))
(test-error "too many values" TypeError
            (let () (define-values (x) (values 1 2)) x))
(test-end "define-values")

(test-begin "let-values")
(test-equal "basic" '(1 2 3)
            (let-values (((a b) (values 1 2)) ((c) (values 3)))
              (list a b c)))
(test-equal "rest and identifier formals" '(1 (2 3) (4 5))
            (let-values (((a . rest) (values 1 2 3)) (all (values 4 5)))
              (list a rest all)))
(test-equal "no bindings" 'body (let-values () 'body))
(test-equal "single value producer" 5 (let-values (((x) 5)) x))
(define x 'outer)
(test-equal "inits see outer scope" '(inner outer)
            (let-values (((x) (values 'inner)) ((y) (values x)))
              (list x y)))
(test-equal "R7RS example" '(x y a b)
            (let ((a 'a) (b 'b) (x 'x) (y 'y))
              (let-values (((a b) (values x y))
                           ((x y) (values a b)))
                (list a b x y))))
(test-equal "body definitions" 3
            (let-values (((a) (values 1)))
              (define b 2)
              (+ a b)))
(define (loop n)
  (let-values (((m) (values (- n 1))))
    (if (= m 0) 'done (loop m))))
(test-equal "tail call in body" 'done (loop 100000))
(test-end "let-values")

(test-group "let*-values"
  (define x 'outer)
  (test-equal "sequential" '(inner inner)
              (let*-values (((x) (values 'inner)) ((y) (values x)))
                (list x y)))
  (test-equal "R7RS example" '(x y x y)
              (let ((a 'a) (b 'b) (x 'x) (y 'y))
                (let*-values (((a b) (values x y))
                              ((x y) (values a b)))
                  (list a b x y))))
  (test-equal "no bindings" 'body (let*-values () 'body)))

(cond-expand
  ((and r7rs (not no-such-feature)) (define cond-expand-result 'matched))
  (else (define cond-expand-result 'else)))

(cond-expand
  (no-such-feature (define cond-expand-fallback 'wrong))
  (else (define cond-expand-fallback 'else)))

(test-group "cond-expand and features"
  (test-equal "and/not requirement" 'matched cond-expand-result)
  (test-equal "else" 'else cond-expand-fallback)
  (test-equal "or requirement" 'yes
              (cond-expand ((or no-such-feature r7rs) 'yes) (else 'no)))
  (test-equal "library available" 'yes
              (cond-expand ((library (srfi 1)) 'yes) (else 'no)))
  (test-equal "library missing" 'no
              (cond-expand ((library (srfi 99999)) 'yes) (else 'no)))
  (test-equal "srfi feature" 'yes
              (cond-expand (srfi-132 'yes) (else 'no)))
  (test-equal "internal definitions" 2
              (let ()
                (cond-expand (r7rs (define picked 2)) (else (define picked 3)))
                picked))
  (test-assert "features is a list of symbols"
               (and (list? (features)) (symbol? (car (features)))))
  (test-assert "features has r7rs" (memq 'r7rs (features))))

(include-ci "include_ci_value.scm")

(test-begin "include and include-ci")
(test-equal "include-ci folds identifiers" "hi!" (include-ci-shout "hi"))
(test-equal "include-ci folds quoted symbols" 'hello include-ci-symbol)
(test-equal "include-ci keeps strings" "Keep Case" include-ci-string)
(define (with-include)
  (include "include_body_value.scm")
  (+ include-body-value 1))
(test-equal "include in a body defines locals" 42 (with-include))
(test-end "include and include-ci")

(define-library (scheme test-cond-expand-library)
  (export picked-branch)
  (import (scheme base))
  (cond-expand
    (no-such-feature (begin (define picked-branch 'wrong)))
    ((library (scheme base)) (begin (define picked-branch 'right))))
  (include-library-declarations "include_declarations.scm"))

(test-group "define-library declarations"
  (test-equal "cond-expand" 'right picked-branch)
  (test-equal "include-library-declarations" 'declared declared-value))

(define-syntax checked-pair
  (syntax-rules ()
    ((_ (a . b)) 'ok)
    ((_ other) (syntax-error "checked-pair: expected a pair" other))))

(define-syntax quoted-template
  (syntax-rules ()
    ((_ x) '(tag x))))

(test-group "syntax-error and quoted templates"
  (test-equal "syntax-error not reached" 'ok (checked-pair (1 . 2)))
  (test-equal "quoted template symbols are not renamed" '(tag 5) (quoted-template 5)))

(test-group "rationalize"
  (test-equal "exact" 1/3 (rationalize 1/3 1/100))
  (test-equal "R7RS example exact" 1/3 (rationalize (exact .3) 1/10))
  (test-equal "R7RS example inexact" (/ 1. 3) (rationalize .3 1/10))
  (test-equal "integer in range" 1 (rationalize 3/4 1/4))
  (test-equal "zero in range" 0 (rationalize 1/10 1/5))
  (test-equal "negative" -1/3 (rationalize -1/3 1/100))
  (test-assert "inexact result" (inexact? (rationalize .3 1/10))))

;; A quoted symbol in a procedure is the same symbol on every call.
(define (quoted-kind peak?) (if peak? 'mountain 'lowland))
(define (make-tagger) (lambda (x) (list 'tag x)))
(define (kind-of-length v)
  (case (vector-length v) ((5) 'mountain) ((7) 'lowland) (else 'volcanic)))
(define (label-of x)
  (case x
    ((a b) 'letter)
    ((1 2) 'exact)
    ((1.5) 'inexact)
    ((#t) 'true)
    ((#f) 'false)
    ((#\a) 'char)
    ((()) 'empty)
    ((1000000000000000000000000000000) 'big)
    (else 'other)))
(define (count-to-kind n)
  (let loop ((i 0))
    (case i
      ((3) (if (= n 3) 'three 'not-three))
      (else (loop (+ i 1))))))

(test-group "quoted symbols and case in procedures"
  (test-assert "a quoted symbol is one symbol across calls"
               (eq? (quoted-kind #t) (quoted-kind #t)))
  (test-assert "a quoted symbol is the symbol string->symbol makes"
               (eq? (quoted-kind #f) (string->symbol "lowland")))
  (test-equal "quoted symbol in a closure" '((tag 1) (tag 2))
              (list ((make-tagger) 1) ((make-tagger) 2)))
  (test-equal "case on an exact integer" '(mountain lowland volcanic)
              (map kind-of-length (list (make-vector 5 0) (make-vector 7 0) (make-vector 8 0))))
  (test-equal "case labels compare with eqv?"
              '(letter letter exact exact inexact true false char empty big)
              (map label-of (list 'a 'b 1 2 1.5 #t #f #\a '() (expt 10 30))))
  (test-equal "case tells exact from inexact and booleans from numbers"
              '(other other other other other other)
              (map label-of (list 1.0 2.0 3/2 'c #\b "other text")))
  (test-equal "case in a loop's tail position" '(three not-three)
              (list (count-to-kind 3) (count-to-kind 4)))
  (test-equal "case with no matching clause and no else" #f
              (eq? 'x (case 5 ((1) 'x))))
  (test-equal "top-level case" 'letter (case 'b ((a b) 'letter) (else 'other))))

;; A case label is a datum, whatever its name is bound to around the case.
(define (label-by-definition key)
  (define (close) 'done)
  (case key ((close) (close)) (else 'miss)))
(define (label-by-parameter key close)
  (case key ((close) (close)) (else 'miss)))
(define (label-by-assigned-parameter key close)
  (set! close (lambda () 'done))
  (case key ((close) (close)) (else 'miss)))
(define (label-by-let key)
  (let ((close (lambda () 'done))) (case key ((close) (close)) (else 'miss))))
(define (label-by-assigned-let key)
  (let ((close #f))
    (set! close (lambda () 'done))
    (case key ((close) (close)) (else 'miss))))
(define (label-by-let* key)
  (let* ((close (lambda () 'done))) (case key ((close) (close)) (else 'miss))))
(define (label-by-letrec key)
  (letrec ((close (lambda () 'done))) (case key ((close) (close)) (else 'miss))))
(define (label-by-named-let key)
  (let close ((n 0))
    (case key ((close) (if (< n 1) (close (+ n 1)) 'done)) (else 'miss))))
(define (label-by-do key)
  (do ((close 0 (+ close 1)))
      ((= close 1) (case key ((close) 'done) (else 'miss)))))
(define (label-by-local-syntax key)
  (let-syntax ((close (syntax-rules () ((_) 'done))))
    (case key ((close) (close)) (else 'miss))))
(define (label-by-internal-syntax key)
  (define-syntax close (syntax-rules () ((_) 'done)))
  (case key ((close) (close)) (else 'miss)))
(define (labels-by-two-definitions key)
  (define (close) 'closed)
  (define (frame) 'framed)
  (case key
    ((close frame) => (lambda (found)
                        (case found ((close) (close)) ((frame) (frame)) (else 'miss))))
    (else 'miss)))
(define (label-in-a-value key)
  (define (close) 'done)
  (list (case key ((close) (close)) (else 'miss)) 'after))
(define (case-global-control) 'global)
(define (label-by-global key)
  (case key ((case-global-control) (case-global-control)) (else 'miss)))

(test-group "case labels are data"
  (test-equal "label named like an internal definition" '(done miss)
              (list (label-by-definition 'close) (label-by-definition 'open)))
  (test-equal "label named like a parameter" 'done
              (label-by-parameter 'close (lambda () 'done)))
  (test-equal "label named like an assigned parameter" 'done
              (label-by-assigned-parameter 'close #f))
  (test-equal "label named like a let variable" 'done (label-by-let 'close))
  (test-equal "label named like an assigned let variable" 'done
              (label-by-assigned-let 'close))
  (test-equal "label named like a let* variable" 'done (label-by-let* 'close))
  (test-equal "label named like a letrec variable" 'done (label-by-letrec 'close))
  (test-equal "label named like a named let's tag" 'done (label-by-named-let 'close))
  (test-equal "label named like a do variable" 'done (label-by-do 'close))
  (test-equal "label named like a local macro" 'done (label-by-local-syntax 'close))
  (test-equal "label named like an internal macro" 'done
              (label-by-internal-syntax 'close))
  (test-equal "labels named like two internal definitions, through =>"
              '(closed framed miss)
              (map labels-by-two-definitions '(close frame other)))
  (test-equal "label named like an internal definition, outside tail position"
              '(done after) (label-in-a-value 'close))
  (test-equal "label named like a top-level procedure" 'global
              (label-by-global 'case-global-control))
  (test-equal "a local value is not a label" 'miss
              (let ((close 'open)) (case 'open ((close) 'matched) (else 'miss))))
  (test-equal "a parameter named case is called" '(mine 1 (2))
              ((lambda (case) (case 1 (list 2))) (lambda (a b) (list 'mine a b))))
  (test-equal "an internal procedure named case is called" '(mine 1 (2))
              (let ()
                (define (case a b) (list 'mine a b))
                (case 1 (list 2))))
  (test-equal "a let variable named case is called" '(mine 1 (2))
              (let ((case (lambda (a b) (list 'mine a b)))) (case 1 (list 2))))
  (test-equal "an argument of a procedure named case can assign a local" '(mine 5 5)
              (let ((case (lambda (a b) (list 'mine a b))) (n 0))
                (case (begin (set! n 5) n) n))))

;; A variable can have the name of `else`, `=>` or `_`. In its scope the name
;; is the variable, so `cond` and `case` evaluate it like any other.
(define (keyword-parameter else)
  (cond (else 'true) (#t 'false)))
(define (keyword-rest-parameter . =>)
  (cond (#t => 'body)))
(define (keyword-assigned-parameter else)
  (set! else (not else))
  (cond (else 'true) (#t 'false)))

(test-group "a variable named like a keyword"
  (test-equal "a parameter named =>" 'body
              ((lambda (=>) (cond (#t => 'body))) #f))
  (test-equal "a parameter named else" '(true false)
              (list ((lambda (else) (cond (else 'true) (#t 'false))) #t)
                    ((lambda (else) (cond (else 'true) (#t 'false))) #f)))
  (test-equal "a parameter of a definition named else" '(true false)
              (list (keyword-parameter #t) (keyword-parameter #f)))
  (test-equal "a rest parameter named =>" 'body (keyword-rest-parameter 1 2))
  (test-equal "an assigned parameter named else" '(false true)
              (list (keyword-assigned-parameter #t) (keyword-assigned-parameter #f)))
  (test-equal "a parameter named else in case" 'no-clause
              ((lambda (else) (case 5 ((1) 'one) ((else) 'label)) 'no-clause) 'else))
  (test-equal "a parameter named _" '(7 (1 1))
              (list ((lambda (_) _) 7) (map (lambda (_) 1) '(a b))))
  (test-equal "a let variable named else" '(false 1)
              (list (let ((else #f)) (cond (else 'true) (#t 'false)))
                    (let ((else #f) (count 0))
                      (set! count 1)
                      (cond (else 'true) (#t count)))))
  (test-equal "a let* and a letrec variable named =>" '(body body)
              (list (let* ((=> #f)) (cond (#t => 'body)))
                    (letrec ((=> #f)) (cond (#t => 'body)))))
  (test-equal "a named let's variable named else" 'false
              (let loop ((else #f) (count 0))
                (if (< count 2)
                    (loop else (+ count 1))
                    (cond (else 'true) (#t 'false)))))
  (test-equal "a named let's variable named else, outside a loop" '(false false)
              (let loop ((else #f) (count 0))
                (if (< count 1)
                    (list (loop else (+ count 1)) (cond (else 'true) (#t 'false)))
                    (cond (else 'true) (#t 'false)))))
  (test-equal "a do variable named =>" 'body
              (do ((=> 0 (+ => 1))) ((= => 3) (cond (#t => 'body)))))
  (test-equal "an internal definition named else" 'false
              (let ()
                (define else #f)
                (cond (else 'true) (#t 'false))))
  (test-equal "a guard variable named =>" 'body
              (guard (=> (#t => 'body)) (raise 'boom)))
  (test-equal "a let-values variable named else" 'false
              (let-values (((else other) (values #f 1))) (cond (else 'true) (#t 'false))))
  (test-equal "the keyword outside the variable's scope" '(body keyword)
              (list ((lambda (else) (cond (#t 'body))) 1) (cond (else 'keyword)))))

(test-group "a variable named like a form"
  (test-equal "a parameter named define, begin or let" '((1 2) (1 2) (1 2))
              (list ((lambda (define) (define 1 2)) list)
                    ((lambda (begin) (begin 1 2)) list)
                    ((lambda (let) (let 1 2)) list)))
  (test-equal "a parameter named define-values, define-syntax or define-record-type"
              '((1 2) (1 2) (1 2))
              (list ((lambda (define-values) (define-values 1 2)) list)
                    ((lambda (define-syntax) (define-syntax 1 2)) list)
                    ((lambda (define-record-type) (define-record-type 1 2)) list)))
  (test-equal "a rest parameter named like a form" '(1 4)
              (list ((lambda (first . let) (first let)) car 1 2)
                    ((lambda begin (car begin)) 4)))
  (test-equal "a defined procedure's parameter, after a documentation string" '(1 2)
              (let ()
                (define (call let) "Call let." (let 1 2))
                (call list)))
  (test-equal "a parameter that is assigned" '((1) #(2))
              ((lambda (when)
                 (define first (when 1))
                 (set! when vector)
                 (list first (when 2)))
               list))
  (test-equal "a let, let* and letrec variable" '((1 2) (1 2) (1 2) (1 2))
              (list (let ((define list)) (define 1 2))
                    (let* ((begin list) (both (begin 1 2))) both)
                    (letrec ((define list)) (define 1 2))
                    (letrec* ((when list) (both (when 1 2))) both)))
  (test-equal "a named let's and a do loop's variable" '((1) (1))
              (list (let loop ((begin list) (i 0))
                      (if (= i 1) (begin i) (loop begin (+ i 1))))
                    (do ((let list) (i 0 (+ i 1))) ((= i 1) (let i)))))
  (test-equal "a let-values and a guard variable" '((1) #(2) (boom))
              (append (let-values (((define set!) (values list vector)))
                        (list (define 1) (set! 2)))
                      (list (guard (when (#t (list when))) (raise 'boom)))))
  (test-equal "an internal definition" '((1 2) (1 2) ((5) 5) (1 1))
              (let ()
                (define (call-begin) (define (begin . items) items) (begin 1 2))
                (define (call-define) (define (define . items) items) (define 1 2))
                (define (call-let) (define (let . items) items) (define y 5) (let (list y) y))
                (define (call-lambda) (define (lambda . items) items) (define x 1) (lambda x x))
                (list (call-begin) (call-define) (call-let) (call-lambda))))
  (test-equal "an internal definition used with a parameter named like a form" '((1 2) 3)
              (let ()
                (define (collect cond)
                  (define (let . items) items)
                  (let (cond 1 2) (begin 3)))
                (collect list)))
  (test-equal "an internal definition hides a let variable of its name" 2
              (let ((if 1)) (define if 2) if))
  (test-equal "internal define-values and define-record-type" '((1) #(2) #t 3)
              (let ()
                (define-values (when unless) (values list vector))
                (define-record-type box (cond value) do (value begin))
                (list (when 1) (unless 2) (do (cond 3)) (begin (cond 3)))))
  (test-equal "an internal definition that calls itself" 'done
              (let ()
                (define (when n) (if (= n 0) 'done (when (- n 1))))
                (when 3)))
  (test-equal "an internal definition a local macro uses" 4
              (let ()
                (define (do x) x)
                (define-syntax twice (syntax-rules () ((_ x) (do (do x)))))
                (twice 4)))
  (test-equal "an internal definition in a quasiquote" '((1) ((2) 3))
              ((lambda (let)
                 (define (if . items) items)
                 (if (let 1) `(,(let 2) ,@(if 3))))
               list))
  (test-equal "the form outside the variable's scope" '((1 2) 2)
              (list ((lambda (begin) (begin 1 2)) list) (begin 1 2))))

(test-group "a binding form hides a variable of its body's scope"
  (test-equal "let-values and a definition" '(5 1)
              (let ()
                (define x 1)
                (list (let-values (((x y) (values 5 6))) x) x)))
  (test-equal "let-values with a rest and a definition" '((6) 1)
              (let ()
                (define x 1)
                (list (let-values (((y . x) (values 5 6))) x) x)))
  (test-equal "let*-values and a definition" '(11 1)
              (let ()
                (define x 1)
                (list (let*-values (((x y) (values 5 6)) ((x) (+ x y))) x) x)))
  (test-equal "guard and a definition" '((5) 1)
              (let ()
                (define condition 1)
                (list (guard (condition (#t (list condition))) (raise 5))
                      condition)))
  (test-equal "case-lambda and a definition" '(5 6 1)
              (let ()
                (define x 1)
                (define pick (case-lambda ((x) x) ((x y) y)))
                (list (pick 5) (pick 5 6) x)))
  (test-equal "let-values and an assigned parameter" '(5 2)
              ((lambda (x)
                 (set! x 2)
                 (list (let-values (((x y) (values 5 6))) x) x))
               1))
  (test-equal "guard and an assigned parameter" '((5) 2)
              ((lambda (condition)
                 (set! condition 2)
                 (list (guard (condition (#t (list condition))) (raise 5))
                       condition))
               1))
  (test-equal "case-lambda and an assigned parameter" '(5 2)
              ((lambda (x)
                 (set! x 2)
                 (list ((case-lambda ((x) x) ((x y) y)) 5) x))
               1))
  (test-equal "the variable is the body's in the form's other parts" '(1 5)
              (let ()
                (define x 1)
                (let-values (((y z) (values x 5))) (list y z))))
  (test-equal "a guard's body assigns the variable" 3
              (let ()
                (define count 1)
                (guard (condition (#t (set! count (+ count condition))))
                  (raise 2))
                count)))


(test-group "a definition hides a variable of the body around its own"
  (test-equal "in a procedure defined in a nested body" '(2 1)
              (let ()
                (define y 1)
                (let ()
                  (define (inner) (define y 2) y)
                  (list (inner) y)))))


;; Variables of the program that have procedures of `(scheme base)`, each
;; assigned after a procedure that calls it was compiled. One is assigned
;; by a macro's template.
(define assigned-plus +)
(define assigned-less <)
(define assigned-ref vector-ref)
(define-syntax assigned-replace!
  (syntax-rules () ((_ variable value) (set! variable value))))
(define (assigned-results)
  (list (assigned-plus 1 2) (assigned-less 1 2) (assigned-ref (vector 'a 'b) 1)))
(define assigned-before (assigned-results))
(set! assigned-plus -)
(assigned-replace! assigned-less >)
(set! assigned-ref (lambda (v i) (vector-ref v (- i 1))))

(test-group "a call follows an assignment of its variable"
  (test-equal "before the assignments" '(3 #t b) assigned-before)
  (test-equal "after them" '(-1 #f a) (assigned-results)))
