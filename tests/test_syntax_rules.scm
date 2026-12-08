(import (scheme base)
        (scheme cxr)
        (scheme eval)
        (srfi 64)
        (only ocotillo.lang.core er-macro-transformer))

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

(test-equal "a let-syntax body's definitions are its own"
            '(2 1 inner outer)
            (let ()
              (define x 1)
              (define (where) 'outer)
              (list (let-syntax () (define x 2) x)
                    x
                    (letrec-syntax () (define (where) 'inner) (where))
                    (where))))

(test-equal "a let-syntax body's definition named like a form"
            '(((1 2) 3) ((1 2) 3))
            (let ()
              (define (collect call)
                (let-syntax ((same (syntax-rules () ((_ x) x))))
                  (define (let . items) items)
                  (let (call 1 2) (same 3))))
              (list (collect list)
                    (let-syntax ((same (syntax-rules () ((_ x) x))))
                      (define (cond . items) items)
                      (cond (list 1 2) (same 3))))))

(test-equal "a let-syntax body's definition hides the macro of its name"
            '(1 2)
            (let-syntax ((pair (syntax-rules () ((_ a b) 'macro))))
              (define (pair a b) (list a b))
              (pair 1 2)))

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

;; A template's reference to its own macro, and to any macro its module had
;; when it was defined, is to that macro wherever the template is used.
(define-syntax first-true
  (syntax-rules ()
    ((_) #f)
    ((_ only) only)
    ((_ first rest ...) (let ((value first)) (if value value (first-true rest ...))))))
(define-syntax count-items
  (syntax-rules ()
    ((_) 0)
    ((_ first rest ...) (+ 1 (count-items rest ...)))))
(define-syntax first-found-or
  (syntax-rules ()
    ((_ x) (cond (#f 1) (x => (lambda (v) v)) (else 'missing)))))
(define-syntax sized-or
  (syntax-rules () ((_ x) (case x ((1) 10) ((2) 20) (else 30)))))
(test-equal "a macro uses itself" '(3 #f 1)
            (list (first-true #f #f 3) (first-true #f #f) (first-true 1 (car '()))))
(test-equal "a macro uses itself in an argument" 4 (count-items a b c d))
(test-equal "a let variable named like base's syntax doesn't reach a template" '(3 2 20)
            (let ((if list) (let list) (begin list) (cond list))
              (list (first-true #f #f 3) (first-found-or 2) (sized-or 2))))
(test-equal "a parameter named like base's syntax doesn't reach a template" '(3 2 20)
            ((lambda (if let begin cond)
               (list (first-true #f #f 3) (first-found-or 2) (sized-or 2)))
             list list list list))

;; A template can use a macro its module defines later.
(define-syntax even-count?
  (syntax-rules ()
    ((_) #t)
    ((_ first rest ...) (odd-count? rest ...))))
(define-syntax odd-count?
  (syntax-rules ()
    ((_) #f)
    ((_ first rest ...) (even-count? rest ...))))
(define (even-count-in-procedure?) (even-count? a b c d))
(test-equal "macros that use each other" '(#t #f #f #t)
            (list (even-count? a b c d) (odd-count? a b c d) (even-count? a b c)
                  (even-count-in-procedure?)))
(define-syntax with-local-helper
  (syntax-rules ()
    ((_) (list (let ((later-helper (lambda () 'let)) (count 0))
                 (set! count 1)
                 (later-helper))
               (let ((later-helper (lambda () 'plain-let))) (later-helper))
               ((lambda (later-helper) (later-helper)) (lambda () 'parameter))
               (let ()
                 (define (later-helper) 'definition)
                 (later-helper))
               (do ((later-helper (lambda () 'do)) (done #f #t))
                   (done (later-helper)))))))
(define-syntax later-helper (syntax-rules () ((_) 'macro)))
(test-equal "a template's own variable hides a macro its module defines later"
            '(let plain-let parameter definition do)
            (with-local-helper))

;; A literal matches the identifier that means the same binding, whether
;; it's written at the use or in another macro's template.
(define-syntax kind-of
  (syntax-rules (when quote lambda)
    ((_ when) 'when-keyword)
    ((_ (quote datum)) 'quoted)
    ((_ (lambda formals body)) 'procedure)
    ((_ anything) 'other)))
(define-syntax kind-of-when (syntax-rules () ((_) (kind-of when))))
(define-syntax kind-of-quoted (syntax-rules () ((_ datum) (kind-of 'datum))))
(define-syntax kind-of-procedure (syntax-rules () ((_ x) (kind-of (lambda (x) x)))))
(test-equal "a literal written at the use" '(when-keyword quoted procedure other)
            (list (kind-of when) (kind-of 'a) (kind-of (lambda (x) x)) (kind-of unless)))
(test-equal "a literal written in another macro's template"
            '(when-keyword quoted procedure)
            (list (kind-of-when) (kind-of-quoted a) (kind-of-procedure a)))

;; A variable is a binding as well, under the name its module has for it.
(define literal-marker 1)
(define-syntax marked?
  (syntax-rules (literal-marker)
    ((_ literal-marker) 'yes)
    ((_ anything) 'no)))
(define-syntax marked-in-template?
  (syntax-rules () ((_) (marked? literal-marker))))
(define-syntax same-identifier?
  (syntax-rules ()
    ((_ a b)
     (let-syntax ((test (syntax-rules (a)
                          ((_ a) 'same)
                          ((_ anything) 'different))))
       (test b)))))
(define-syntax same-as-marker?
  (syntax-rules () ((_ b) (same-identifier? literal-marker b))))
(test-equal "a literal that names a variable" '(yes no)
            (list (marked? literal-marker) (marked? car)))
(test-equal "a variable literal written in another macro's template" 'yes
            (marked-in-template?))
(test-equal "a variable a template hands on as a literal" '(same different)
            (list (same-as-marker? literal-marker) (same-as-marker? car)))

;; The requirements of a template's cond-expand are the names as written.
(define-syntax when-r7rs
  (syntax-rules ()
    ((_ yes no)
     (cond-expand ((and r7rs (or no-such-feature (not no-such-feature))) yes)
                  (else no)))))
(define-syntax when-base
  (syntax-rules ()
    ((_ yes no) (cond-expand ((library (scheme base)) yes) (else no)))))
(test-equal "cond-expand in a template" '(yes yes)
            (list (when-r7rs 'yes 'no) (when-base 'yes 'no)))

(define-syntax first-found
  (syntax-rules ()
    ((_ x) (cond (x => (lambda (v) (list 'found v))) (else 'missing)))))
(define-syntax sized
  (syntax-rules ()
    ((_ x) (case x
             ((1 2) => (lambda (v) (list 'small v)))
             (else => (lambda (v) (list 'other v)))))))
(test-equal "a template's => belongs to cond" '(found 1) (first-found 1))
(test-equal "a template's else belongs to cond" 'missing (first-found #f))
(test-equal "a template's => belongs to case" '((small 2) (other 9))
            (list (sized 2) (sized 9)))

;; A template's `+` or `vector-ref` is base's wherever the macro is used.
;; These hold whether or not the call compiles to a Python expression.
(define-syntax second-slot (syntax-rules () ((_ v) (vector-ref v 1))))
(define-syntax add-three (syntax-rules () ((_ a b c) (+ a b c))))
(define-syntax negated (syntax-rules () ((_ a) (- a))))
(define-syntax ordered? (syntax-rules () ((_ a b c) (< a b c))))
(define-syntax store-first! (syntax-rules () ((_ v x) (vector-set! v 0 x))))
(define-syntax slots-of (syntax-rules () ((_ vs) (map vector-ref vs '(0 1)))))
(define-syntax short-ref (syntax-rules () ((_ v) (vector-ref v))))
(define-syntax mean-of-slots
  (syntax-rules ()
    ((_ v) (let ((whole v)) (* 1/2 (+ (vector-ref whole 0) (vector-ref whole 1)))))))
(define (second-slot-of v) (second-slot v))
(test-equal "template vector-ref" 2 (second-slot (vector 1 2 3)))
(test-equal "template vector-ref in a procedure" 2 (second-slot-of (vector 1 2 3)))
(test-equal "a caller's vector-ref doesn't capture a template's" 2
            (let ((vector-ref (lambda (v i) 'callers))) (second-slot (vector 1 2 3))))
(test-equal "a caller's + doesn't capture a template's" 9
            (let ((+ *)) (add-three 2 3 4)))
(test-equal "template operands are evaluated once, in order" '(6 (3 2 1))
            (let* ((order '())
                   (note (lambda (n) (set! order (cons n order)) n)))
              (let ((sum (add-three (note 1) (note 2) (note 3))))
                (list sum order))))
(test-equal "a template comparison evaluates every operand" '(#f #t)
            (let* ((seen #f)
                   (result (ordered? 3 2 (begin (set! seen #t) 1))))
              (list result seen)))
(test-equal "template comparison" '(#t #f) (list (ordered? 1 2 3) (ordered? 1 3 2)))
(test-equal "template negation" -3 (negated 3))
(test-equal "template exact arithmetic" 2 (add-three 1/2 1/2 1))
(test-equal "template vector-set!" (vector 7 2)
            (let ((v (vector 1 2))) (store-first! v 7) v))
(test-equal "a template passes vector-ref as a value" '(1 4)
            (slots-of (list (vector 1 2) (vector 3 4))))
(test-equal "a template's vector-ref still checks its argument count" 'rejected
            (guard (e (#t 'rejected)) (short-ref (vector 1))))
(test-equal "template temporaries with vector-ref" 3/2 (mean-of-slots (vector 1 2)))
(test-equal "a local macro's vector-ref" 2
            (let-syntax ((slot (syntax-rules () ((_ v) (vector-ref v 1)))))
              (let ((vector-ref (lambda (v i) 'callers))) (slot (vector 1 2 3)))))

;; A template's case labels and a macro argument used as data are the names
;; as written, whatever they are bound to.
(define-syntax control-kind
  (syntax-rules ()
    ((_ key) (case key ((close frame) 'window) ((car list) 'base) (else 'miss)))))
(define-syntax control-is
  (syntax-rules () ((_ key label) (case key ((label) 'match) (else 'miss)))))
(define-syntax control-kinds
  (syntax-rules ()
    ((_ key (label result) ...) (case key ((label) 'result) ... (else 'miss)))))
(define-syntax close-control? (syntax-rules () ((_ key) (control-is key close))))
(define-syntax name-of (syntax-rules () ((_ x) 'x)))
(define-syntax fresh-name (syntax-rules () ((_) (name-of fresh))))
(define (name-of-parameter close) (name-of close))
(define (name-of-definition)
  (define (close) 'done)
  (name-of close))
(define (name-of-assigned close)
  (set! close 2)
  (name-of close))
(test-equal "a template's case labels" '(window window base base miss)
            (map (lambda (key) (control-kind key)) '(close frame car list other)))
(test-equal "a case label from a macro argument" '(match miss)
            (list (control-is 'close close) (control-is 'open close)))
(test-equal "a case label from a macro argument named like a local" 'match
            (let ((close 1)) (control-is 'close close)))
(test-equal "case labels from repeated macro arguments" '(shut edge miss)
            (let ((close 1))
              (map (lambda (key) (control-kinds key (close shut) (frame edge)))
                   '(close frame other))))
(test-equal "a case label a template passes to another macro" '(match miss)
            (list (close-control? 'close) (close-control? 'open)))
(test-equal "a quoted macro argument" 'close (name-of close))
(test-equal "a quoted macro argument named like a let variable" 'close
            (let ((close 1)) (name-of close)))
(test-equal "a quoted macro argument named like a parameter" 'close
            (name-of-parameter 1))
(test-equal "a quoted macro argument named like an internal definition" 'close
            (name-of-definition))
(test-equal "a quoted macro argument named like an assigned parameter" 'close
            (name-of-assigned 1))
(test-equal "a name a template passes to another macro to quote" 'fresh
            (fresh-name))

(define-syntax define-one (syntax-rules () ((_ name value) (define name value))))
(define-syntax define-pair
  (syntax-rules () ((_ a b) (begin (define a 1) (define b 2)))))
(define-syntax define-through
  (syntax-rules () ((_ name value) (define-one name value))))
(define-syntax define-getter
  (syntax-rules ()
    ((_ name macro value)
     (begin (define (name) value)
            (define-syntax macro (syntax-rules () ((_) (name))))))))
(define-syntax define-when
  (syntax-rules ()
    ((_ name value) (cond-expand (r7rs (define name value)) (else (define name #f))))))
(define-getter get-five five 5)

(test-group "a macro that writes definitions"
  (test-equal "at the top level, a definition and the syntax that uses it" 5 (five))
  (test-equal "a body's definition" 1 (let () (define-one x 1) x))
  (test-equal "several, in a begin" '(1 2) (let () (define-pair p q) (list p q)))
  (test-equal "through another macro" 3 (let () (define-through y 3) y))
  (test-equal "through cond-expand" 4 (let () (define-when z 4) z))
  (test-equal "a definition and the syntax that uses it" 6
              (let () (define-getter get-six six 6) (six)))
  (test-equal "the definitions are the body's" '(inner outer)
              (let ()
                (define-one where 'outer)
                (define (inside) (define-one where 'inner) where)
                (list (inside) where)))
  (test-equal "they can use the body's later definitions" 2
              (let ()
                (define-one first (lambda () (second)))
                (define (second) 2)
                (first)))
  (test-equal "a procedure that assigns one" 8
              (let ()
                (define-one count 7)
                (define (bump!) (set! count (+ count 1)))
                (bump!)
                count))
  (test-equal "a variable of the macro's name is called" '(1 2)
              (let ((define-one list)) (define-one 1 2)))
  (test-equal "a let variable of its name, in a body with definitions" '((1 2) 1)
              (let ()
                (define y 1)
                (list (let ((define-one list)) (define-one y 2)) y)))
  (test-equal "a parameter of its name, in a body with definitions" '((1 2) 1)
              (let ()
                (define y 1)
                (list ((lambda (define-one) (define-one y 2)) list) y)))
  (test-equal "a nested body's own, in a body with definitions" '(2 1)
              (let ()
                (define y 1)
                (list (let () (define-one y 2) y) y)))
  (test-equal "a local macro of the macro's name is used" 'local
              (let ()
                (define-syntax define-one (syntax-rules () ((_ name value) 'local)))
                (define-one x 1))))

;; A template's dotted tail is the rest of the list it writes.
(define-syntax rest-procedure
  (syntax-rules ()
    ((_ (args ... . rest) body) (lambda (args ... . rest) body))))
(define-syntax fixed-rest-procedure
  (syntax-rules ()
    ((_) (lambda (first . others) (list first others)))))
(define-syntax define-rest
  (syntax-rules ()
    ((_ name) (define (name first . others) (list first others)))))
(define-syntax relay-rest
  (syntax-rules ()
    ((_ (name args ... . rest)) (rest-procedure (name args ... . rest) (list name args ... 'rest)))))
(define-syntax apply-tail
  (syntax-rules ()
    ((_ procedure . arguments) (procedure . arguments))))
(define-syntax tails
  (syntax-rules ...* ()
    ((_ (item ...* . tail) ...*) '((item ...* . tail) ...*))))
(define-rest first-and-others)

(test-group "a dotted tail in a template"
  (test-equal "a rest parameter"
    '(1 (2 3))
    ((rest-procedure (a . more) (list a more)) 1 2 3))
  (test-equal "no rest parameter"
    '(1 2)
    ((rest-procedure (a b) (list a b)) 1 2))
  (test-equal "only a rest parameter"
    '(1 2)
    ((rest-procedure more more) 1 2))
  (test-equal "the template's own rest parameter"
    '(1 (2 3))
    ((fixed-rest-procedure) 1 2 3))
  (test-equal "in a definition"
    '(1 (2 3))
    (first-and-others 1 2 3))
  (test-equal "handed to another macro"
    '(1 2 ())
    ((relay-rest (a b)) 1 2))
  (test-equal "handed to another macro with a tail"
    '(1 2 more)
    ((relay-rest (a b . more)) 1 2 3 4))
  (test-equal "a tail of operands" '(1 2) (apply-tail list 1 2))
  (test-equal "no operands" '() (apply-tail list))
  (test-equal "with another ellipsis"
    '((1 2) (3 . 4) () 5)
    (tails (1 2) (3 . 4) () 5)))

;; A body is read as its macro uses expand: what an expansion binds or
;; assigns is found there, not in how the use was written.
(define-syntax increment!
  (syntax-rules ()
    ((_ variable) (set! variable (+ variable 1)))))
(define-syntax in-own-body
  (syntax-rules ()
    ((_ body ...) ((lambda () body ...)))))
(define-syntax with-value
  (syntax-rules ()
    ((_ (name value) body ...) (let ((name value)) body ...))))
(define (hidden-definition)
  (define kept 'outer)
  (list (in-own-body (define kept 'inner) kept) kept))

(test-group "a macro use in a body"
  (test-equal "its definition hides the body's"
    '(inner outer)
    (hidden-definition))
  (test-equal "its binding hides the body's definition"
    '(inner outer)
    (let ()
      (define kept 'outer)
      (list (with-value (kept 'inner) kept) kept)))
  (test-equal "it assigns a parameter" 2 ((lambda (x) (increment! x) x) 1))
  (test-equal "it assigns a let variable" 2 (let ((x 1)) (increment! x) x))
  (test-equal "it assigns a definition"
    2
    (let () (define x 1) (increment! x) x))
  (test-equal "it assigns a loop variable"
    3
    (let loop ((i 0)) (if (< i 3) (begin (increment! i) (loop i)) i)))
  (test-equal "it assigns a do variable"
    3
    (do ((i 0 (+ i 1)) (count 0)) ((= i 3) count) (increment! count)))
  (test-equal "its definition hides an assigned parameter"
    '(2 5)
    ((lambda (x) (set! x 5) (list (in-own-body (define x 2) x) x)) 1))
  (test-equal "it assigns its own definition"
    '(3 1)
    (let ((x 1)) (list (in-own-body (define x 2) (increment! x) x) x)))
  (test-equal "a closure sees the assignment"
    '(2 2)
    ((lambda (x)
       (define (read) x)
       (increment! x)
       (list x (read)))
     1)))

;; A literal matches the identifier with the same binding. A local variable
;; is another binding than a module's variable of its name, or than none.
(define-syntax keyword-in?
  (syntax-rules (in)
    ((_ in) 'yes)
    ((_ anything) 'no)))
(define-syntax names-itself?
  (syntax-rules (literal-procedure)
    ((_ literal-procedure) 'yes)
    ((_ anything) 'no)))
(define (literal-procedure) (names-itself? literal-procedure))

(define-syntax keyword-in-through?
  (syntax-rules () ((_ form) (keyword-in? form))))
(define-syntax bind-then
  (syntax-rules () ((_ name form) (let ((name 1)) form))))

(test-group "a literal and a local variable of its name"
  (test-equal "a parameter" 'no
              ((lambda (literal-marker) (marked? literal-marker)) 2))
  (test-equal "a parameter, for a literal nothing binds" 'no
              ((lambda (in) (keyword-in? in)) 2))
  (test-equal "a parameter of a procedure with definitions" 'no
              ((lambda (literal-marker)
                 (define other 1)
                 (marked? literal-marker))
               2))
  (test-equal "a let variable" 'no
              (let ((literal-marker 2)) (marked? literal-marker)))
  (test-equal "a body's definition" 'no
              (let () (define literal-marker 2) (marked? literal-marker)))
  (test-equal "a loop variable" 'no
              (let loop ((literal-marker 0)) (marked? literal-marker)))
  (test-equal "a do variable" 'no
              (do ((literal-marker 0 1)) (#t (marked? literal-marker))))
  (test-equal "a let-values variable" 'no
              (let-values (((literal-marker) (values 1))) (marked? literal-marker)))
  (test-equal "a guard's variable" 'no
              (guard (literal-marker (#t (marked? literal-marker))) (raise 1)))
  (test-equal "outside the variable's scope" '(2 yes)
              (list ((lambda (literal-marker) literal-marker) 2)
                    (marked? literal-marker)))
  (test-equal "a procedure's own name in its body" 'yes (literal-procedure))
  (test-equal "nothing binds either" 'yes (keyword-in? in))
  (test-equal "a local macro's literal is the parameter around it" 'yes
              ((lambda (in)
                 (let-syntax ((k (syntax-rules (in) ((_ in) 'yes) ((_ x) 'no))))
                   (k in)))
               1))
  (test-equal "a local macro's literal is the let variable around it" 'yes
              (let ((in 1))
                (let-syntax ((k (syntax-rules (in) ((_ in) 'yes) ((_ x) 'no))))
                  (k in))))
  (test-equal "a local macro's literal is the assigned variable around it" 'yes
              (let ((in 1))
                (set! in 2)
                (let-syntax ((k (syntax-rules (in) ((_ in) 'yes) ((_ x) 'no))))
                  (k in))))
  (test-equal "a local macro's literal is its body's definition" 'yes
              (let ()
                (define in 1)
                (define-syntax k (syntax-rules (in) ((_ in) 'yes) ((_ x) 'no)))
                (k in)))
  (test-equal "a variable bound between a local macro and its use" 'no
              (let-syntax ((k (syntax-rules (in) ((_ in) 'yes) ((_ x) 'no))))
                ((lambda (in) (k in)) 1)))
  (test-equal "a variable of the literal's name bound again before the use" 'no
              ((lambda (in)
                 (let-syntax ((k (syntax-rules (in) ((_ in) 'yes) ((_ x) 'no))))
                   ((lambda (in) (k in)) 2)))
               1))
  (test-equal "a definition in the body a local macro is bound around" 'no
              (let-syntax ((k (syntax-rules (in) ((_ in) 'yes) ((_ x) 'no))))
                (define in 1)
                (k in)))
  (test-equal "a let variable's own init is outside its scope" 'yes
              (let ((in (keyword-in? in))) in))
  (test-equal "an assigned let variable's init is outside its scope" 'yes
              (let ((in (keyword-in? in))) (set! in in) in))
  (test-equal "a let* init is in the scope of the variables before it" '(yes no)
              (let* ((in (keyword-in? in)) (after (keyword-in? in))) (list in after)))
  (test-equal "a do variable's init is outside its scope" 'yes
              (do ((in (keyword-in? in) in)) (#t in)))
  (test-equal "through another macro" '(no yes)
              (list (let ((in 1)) (keyword-in-through? in))
                    (keyword-in-through? in)))
  (test-equal "a variable another macro binds" 'no
              (bind-then in (keyword-in? in))))

;; A top-level use that writes no definition at all.
(define-syntax define-each
  (syntax-rules () ((_ name ...) (begin (define name 'defined) ...))))
(define-each)
(define-each each-one each-two)
(test-equal "a top-level macro use that writes an empty begin" '(defined defined)
            (list each-one each-two))
(test-error "an empty begin a macro writes where an expression goes" #t
            (eval '(let ()
                     (define-syntax nothing (syntax-rules () ((_) (begin))))
                     (list (nothing)))
                  (environment '(scheme base))))

;; A use of a transformer that's a procedure is read as it expands too.
(define (assign-transformer form rename compare)
  (let ((variable (cadr form)))
    (list (rename 'set!) variable (list (rename '+) variable 1))))
(define-syntax assign-procedurally! (er-macro-transformer assign-transformer))
(define (define-transformer form rename compare)
  (list (rename 'define) (cadr form) (caddr form)))
(define-syntax define-procedurally (er-macro-transformer define-transformer))

(test-group "a procedural transformer's use in a body"
  (test-equal "it assigns a parameter" 2
              ((lambda (x) (assign-procedurally! x) x) 1))
  (test-equal "it assigns a let variable" 2
              (let ((x 1)) (assign-procedurally! x) x))
  (test-equal "a closure sees the assignment" '(2 2)
              ((lambda (x)
                 (define (read) x)
                 (assign-procedurally! x)
                 (list x (read)))
               1))
  (test-equal "the definitions it writes are the body's" '(inner outer)
              (let ()
                (define-procedurally where 'outer)
                (define (inside) (define-procedurally where 'inner) where)
                (list (inside) where))))

(test-end "syntax-rules")
