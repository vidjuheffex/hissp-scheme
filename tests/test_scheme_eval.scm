(import (scheme base) (scheme eval) (scheme repl) (srfi 64))

(define eval-base (environment '(scheme base)))
(define eval-seen-from-here 10)

;; Whether evaluating `expression` in `env` signals an error.
(define (eval-fails? expression env)
  (guard (e (#t #t)) (eval expression env) #f))

;; Whether the import sets can't be imported.
(define (import-fails? . import-sets)
  (guard (e (#t #t)) (apply environment import-sets) #f))

(test-group "scheme eval"
  (test-equal "an expression" 7 (eval '(+ 3 4) eval-base))
  (test-equal "a string is itself" "text" (eval "text" eval-base))
  (test-equal "quoted data keep their types"
              '(a "b" #\c 1.5 1/2 #(1 x "y") #u8(1 2) (d . e) ())
              (eval ''(a "b" #\c 1.5 1/2 #(1 x "y") #u8(1 2) (d . e) ()) eval-base))
  (test-equal "a vector is itself" #(1 two) (eval #(1 two) eval-base))
  (test-equal "a named let loops" 55
              (eval '(let loop ((i 0) (sum 0))
                       (if (> i 10) sum (loop (+ i 1) (+ sum i))))
                    eval-base))
  (test-equal "a procedure with a rest argument" '(1 (2 3))
              (eval '((lambda (first . rest) (list first rest)) 1 2 3) eval-base))
  (test-equal "quasiquote" '(1 2 3 4) (eval '`(1 ,(+ 1 1) ,@(list 3 4)) eval-base))
  (test-equal "cond with else and =>" '(two none)
              (eval '(map (lambda (key)
                            (cond ((assv key '((1 . one) (2 . two))) => cdr)
                                  (else 'none)))
                          '(2 3))
                    eval-base))

  (test-equal "the interaction environment sees the program's definitions" 10
              (eval 'eval-seen-from-here (interaction-environment)))
  (eval '(define eval-defined-here 5) (interaction-environment))
  (test-equal "a definition in the interaction environment is the program's" 5
              eval-defined-here)
  (eval '(define-syntax eval-swap (syntax-rules () ((_ a b) (list b a))))
        (interaction-environment))
  (test-equal "a macro defined by eval is used by a later eval" '(2 1)
              (eval '(eval-swap 1 2) (interaction-environment)))

  (test-equal "environment takes several import sets" 3
              (eval '(pair-sqrt (cons 9 4))
                    (let ((env (environment '(only (scheme base) define car cons)
                                            '(prefix (scheme inexact) math:))))
                      (eval '(define (pair-sqrt pair) (math:sqrt (car pair))) env)
                      env)))
  (test-assert "an environment has only what it imports"
               (eval-fails? '(car (list 1)) (environment '(only (scheme base) list))))
  (test-assert "each environment is separate"
               (begin
                 (eval '(define eval-private 1) eval-base)
                 (eval-fails? 'eval-private (environment '(scheme base)))))
  (test-assert "an import set that names a missing binding"
               (import-fails? '(only (scheme base) no-such-name)))
  (test-error "eval takes an environment" TypeError (eval 1 #f)))

(test-group "auxiliary syntax is bound by import"
  (test-equal "else, imported" 'yes
              (eval '(cond (else 'yes)) (environment '(only (scheme base) cond else quote))))
  (test-assert "else, not imported, is an unbound variable"
               (eval-fails? '(cond (else 'yes))
                            (environment '(only (scheme base) cond quote))))
  (test-equal "an excluded else is free to be a variable" 'not-else
              (let ((env (environment '(except (scheme base) else))))
                (eval '(define else #f) env)
                (eval '(cond (else 'else) (#t 'not-else)) env)))
  (test-assert "=>, not imported, is an unbound variable"
               (eval-fails? '(cond ((car (list 1)) => list) (else 0))
                            (environment '(except (scheme base) =>))))

  (test-equal "a prefixed library is used through its prefixed keywords" '(2 20 (2 3 1))
              (let ((env (environment '(prefix (scheme base) b:))))
                (eval '(b:define-syntax rotate
                         (b:syntax-rules ()
                           ((b:_ first rest b:...) (b:list rest b:... first))))
                      env)
                (eval '(b:list (b:cond (b:else 2))
                               (b:case 5 ((1) 10) (b:else 20))
                               (rotate 1 2 3))
                      env)))
  (test-assert "a prefixed library has no plain else"
               (eval-fails? '(b:cond (else 2)) (environment '(prefix (scheme base) b:))))

  (test-equal "..., not imported, is a pattern variable" '((1 2) #t)
              (let ((env (environment
                          '(only (scheme base) define-syntax syntax-rules _ list))))
                (eval '(define-syntax collect
                         (syntax-rules () ((_ item ...) (list item ...))))
                      env)
                (list (eval '(collect 1 2) env) (eval-fails? '(collect 1 2 3) env))))
  (test-equal "_, not imported, is a pattern variable" 1
              (let ((env (environment '(only (scheme base) define-syntax syntax-rules))))
                (eval '(define-syntax first-of (syntax-rules () ((first-of _ other) _)))
                      env)
                (eval '(first-of 1 2) env)))
  (test-assert "syntax-rules, not imported, makes no transformer"
               (eval-fails? '(define-syntax same (syntax-rules () ((_ x) x)))
                            (environment '(only (scheme base) define-syntax _))))
  (test-assert "quasiquote, not imported, builds nothing"
               (eval-fails? '`(1 2) (environment '(only (scheme base) quote))))
  (test-equal "a template's unquote needs no import of its own" '(1 2 3)
              (eval '`(1 ,(car (list 2)) ,@(list 3))
                    (environment '(only (scheme base) quasiquote car list))))

  (test-assert "else outside a clause is a syntax error" (eval-fails? '(else 1) eval-base))
  (test-assert "_ outside a pattern is a syntax error" (eval-fails? '(_ 1) eval-base))
  (test-assert "syntax-rules outside define-syntax is a syntax error"
               (eval-fails? '(syntax-rules () ((_ x) x)) eval-base))
  (test-assert "unquote outside a template is a syntax error"
               (eval-fails? '(unquote 1) eval-base)))

;; What a form of `(scheme base)` expands to doesn't depend on the names the
;; importing module has for the rest of base.
(test-group "base's syntax under a prefix"
  (define prefixed (environment '(prefix (scheme base) b:)))
  (define (in-prefixed expression) (eval expression prefixed))

  (test-equal "cond with several clauses" 2 (in-prefixed '(b:cond (#f 1) (#t 2))))
  (test-equal "cond with => and else" '(two none)
              (in-prefixed
               '(b:map (b:lambda (key)
                         (b:cond ((b:assv key (b:quote ((1 . one) (2 . two)))) b:=> b:cdr)
                                 (b:else (b:quote none))))
                       (b:list 2 3))))
  (test-equal "and, or, when and unless" '(3 3 2 2)
              (in-prefixed '(b:list (b:and 1 2 3) (b:or #f #f 3) (b:when #t 1 2)
                                    (b:unless #f 1 2))))
  (test-equal "case with several clauses and =>" '(20 30 (4))
              (in-prefixed
               '(b:map (b:lambda (key)
                         (b:case key ((1) 10) ((2 3) 20) ((4) b:=> b:list) (b:else 30)))
                       (b:list 2 5 4))))
  (test-equal "let*, letrec and letrec*" '((1 2) #t 3)
              (in-prefixed
               '(b:list
                 (b:let* ((x 1) (y (b:+ x 1))) (b:list x y))
                 (b:letrec ((even? (b:lambda (n) (b:if (b:= n 0) #t (odd? (b:- n 1)))))
                            (odd? (b:lambda (n) (b:if (b:= n 0) #f (even? (b:- n 1))))))
                   (even? 10))
                 (b:letrec* ((one 1) (three (b:+ one 2))) three))))
  (test-equal "a named let and do" '(6 6)
              (in-prefixed
               '(b:list
                 (b:let loop ((i 0) (sum 0))
                   (b:if (b:= i 4) sum (loop (b:+ i 1) (b:+ sum i))))
                 (b:do ((i 0 (b:+ i 1)) (sum 0 (b:+ sum i))) ((b:= i 4) sum)))))
  (test-equal "guard" 'boom
              (in-prefixed '(b:guard (e ((b:string? e) 1) ((b:symbol? e) e))
                              (b:raise (b:quote boom)))))
  (test-equal "parameterize" '(2 1)
              (in-prefixed '(b:let ((depth (b:make-parameter 1)))
                              (b:list (b:parameterize ((depth 2)) (depth)) (depth)))))
  (test-equal "let-values and let*-values" '((1 2) (1 2))
              (in-prefixed
               '(b:list (b:let-values (((a b) (b:values 1 2))) (b:list a b))
                        (b:let*-values (((a) (b:values 1)) ((b) (b:values (b:+ a 1))))
                          (b:list a b)))))
  (test-equal "quasiquote" '(1 2 3 4)
              (in-prefixed '(b:quasiquote (1 (b:unquote (b:+ 1 1))
                                             (b:unquote-splicing (b:list 3 4))))))

  (test-equal "set! of a parameter" 5 (in-prefixed '((b:lambda (x) (b:set! x 5) x) 1)))
  (test-equal "a let variable shadows an assigned parameter" '(2 5)
              (in-prefixed '((b:lambda (x)
                               (b:set! x 5)
                               (b:list (b:let ((x 2)) x) x))
                             1)))
  (test-equal "internal definitions" 3
              (in-prefixed '((b:lambda ()
                               (b:define y 2)
                               (b:define (z) (b:+ y 1))
                               (z)))))
  (test-assert "an internal definition isn't a global one"
               (eval-fails? 'y prefixed))
  (test-equal "definitions in a body's begin" 3
              (in-prefixed '((b:lambda ()
                               (b:begin (b:define first 1) (b:define second 2))
                               (b:+ first second)))))
  (test-equal "define-values in a body" '(1 2)
              (in-prefixed '((b:lambda ()
                               (b:define-values (first second) (b:values 1 2))
                               (b:list first second)))))
  (test-equal "define-record-type in a body" 7
              (in-prefixed '((b:lambda ()
                               (b:define-record-type box (make-box value) box?
                                 (value box-value))
                               (box-value (make-box 7))))))
  (test-equal "an internal define-syntax" 2
              (in-prefixed '((b:lambda ()
                               (b:define-syntax two (b:syntax-rules () ((b:_) 2)))
                               (two)))))
  (test-equal "let-syntax and letrec-syntax" '(2 4)
              (in-prefixed
               '(b:list
                 (b:let-syntax ((two (b:syntax-rules () ((b:_) 2)))) (two))
                 (b:letrec-syntax
                     ((count (b:syntax-rules ()
                               ((b:_) 0)
                               ((b:_ first rest b:...) (b:+ 1 (count rest b:...))))))
                   (count a b c d)))))
  (test-equal "top-level definitions" '(3 (1 2) 7)
              (begin
                (in-prefixed '(b:define (add-one n) (b:+ n 1)))
                (in-prefixed '(b:define-values (first second) (b:values 1 2)))
                (in-prefixed '(b:define-record-type box (make-box value) box?
                                (value box-value)))
                (in-prefixed '(b:list (add-one 2) (b:list first second)
                                      (box-value (make-box 7))))))
  (test-equal "a macro that uses itself and base's forms" '(3 #f (c b a))
              (begin
                (in-prefixed
                 '(b:define-syntax first-true
                    (b:syntax-rules ()
                      ((b:_) #f)
                      ((b:_ only) only)
                      ((b:_ first rest b:...)
                       (b:let ((value first))
                         (b:if value value (first-true rest b:...)))))))
                (in-prefixed
                 '(b:define-syntax reversed
                    (b:syntax-rules ()
                      ((b:_ item b:...)
                       (b:let loop ((items (b:quote (item b:...))) (result (b:quote ())))
                         (b:cond ((b:null? items) result)
                                 (b:else (loop (b:cdr items)
                                               (b:cons (b:car items) result)))))))))
                (in-prefixed '(b:list (first-true #f #f 3) (first-true #f #f)
                                      (reversed a b c))))))

(test-group "base's syntax imported a form at a time"
  (define (only-with names expression)
    (eval expression (environment (cons 'only (cons '(scheme base) names)))))

  (test-equal "cond" '(2 (1))
              (only-with '(cond else => list)
                         '(list (cond (#f 1) (else 2)) (cond (1 => list) (else 2)))))
  (test-equal "and, or, when and unless" '(3 3 2 2)
              (only-with '(and or when unless list)
                         '(list (and 1 2 3) (or #f #f 3) (when #t 1 2) (unless #f 1 2))))
  (test-equal "case" '(20 30)
              (only-with '(case else list)
                         '(list (case 2 ((1) 10) ((2 3) 20) (else 30))
                                (case 5 ((1) 10) ((2 3) 20) (else 30)))))
  (test-equal "guard" 'caught
              (only-with '(guard raise quote) '(guard (e (#t 'caught)) (raise 'boom))))
  (test-equal "let* and do" '((1 2) 6)
              (only-with '(let* do list + =)
                         '(list (let* ((x 1) (y (+ x 1))) (list x y))
                                (do ((i 0 (+ i 1)) (sum 0 (+ sum i))) ((= i 4) sum)))))
  (test-equal "letrec makes no global definitions" '(1 #t)
              (let ((env (environment '(only (scheme base) letrec lambda))))
                (list (eval '(letrec ((one (lambda () 1))) (one)) env)
                      (eval-fails? 'one env))))
  (test-equal "let-values and let*-values" '((1 2) (1 2))
              (only-with '(let-values let*-values values list +)
                         '(list (let-values (((a b) (values 1 2))) (list a b))
                                (let*-values (((a) (values 1)) ((b) (values (+ a 1))))
                                  (list a b)))))
  (test-equal "define-record-type and define-values" '(7 (1 2))
              (let ((env (environment
                          '(only (scheme base) define-record-type define-values values list))))
                (eval '(define-record-type box (make-box value) box? (value box-value)) env)
                (eval '(define-values (first second) (values 1 2)) env)
                (eval '(list (box-value (make-box 7)) (list first second)) env))))

;; A module can define its own `let` or `cond`. Base's forms still expand to base's.
(test-group "base's syntax where the importer redefines its names"
  (define (redefining names expression)
    (let ((env (environment (cons 'except (cons '(scheme base) names)))))
      (for-each (lambda (name) (eval `(define (,name . operands) 'redefined) env)) names)
      (eval expression env)))

  (test-equal "the importer's own let" '(redefined 3 20 (1 2) 6)
              (redefining '(let)
                          '(list (let 1 2) (or #f 3) (case 2 ((1) 10) ((2) 20))
                                 (let* ((x 1) (y (+ x 1))) (list x y))
                                 (letrec ((six (lambda () 6))) (six)))))
  (test-equal "the importer's own begin" '(redefined 3 20 (1 2))
              (redefining '(begin)
                          '(list (begin 1 2) (when #t 3) (case 2 ((1) 10) ((2) 20))
                                 ((lambda () (define-values (a b) (values 1 2)) (list a b))))))
  (test-equal "the importer's own cond" '(redefined caught)
              (redefining '(cond)
                          '(list (cond 1 2) (guard (e (#t 'caught)) (raise 'boom))))))

(test-group "definitions in a let-syntax body"
  (define env (environment '(scheme base)))
  (test-equal "the body sees them" '(1 2)
              (eval '(list (let-syntax () (define in-let-syntax 1) in-let-syntax)
                           (letrec-syntax () (define in-letrec-syntax 2) in-letrec-syntax))
                    env))
  (test-assert "the environment doesn't get them"
               (and (eval-fails? 'in-let-syntax env) (eval-fails? 'in-letrec-syntax env)))
  (test-assert "a procedure's let-syntax doesn't define a global"
               (begin
                 (eval '(define (run) (let-syntax () (define in-procedure 1) in-procedure)) env)
                 (and (= (eval '(run) env) 1) (eval-fails? 'in-procedure env)))))

;; R7RS has a body's definitions before its expressions, and at least one
;; expression.
(test-group "a body is its definitions, then its expressions"
  (define env (environment '(scheme base)))
  (test-error "a procedure with only a definition" #t
    (eval '(lambda () (define x 1)) env))
  (test-error "a defined procedure with only a definition" #t
    (eval '(define (only-defines) (define x 1)) env))
  (test-error "a let with only a definition" #t
    (eval '(let () (define x 1)) env))
  (test-error "a let with only definitions in a begin" #t
    (eval '(let ((y 2)) (begin (define x 1) (define z y))) env))
  (test-error "a body with only a syntax definition" #t
    (eval '(let ()
             (define-syntax one (syntax-rules () ((_) 1))))
          env))
  (test-error "a procedure with no body" #t (eval '(lambda ()) env))
  (test-error "a body of an empty begin" #t (eval '(let () (begin)) env))
  (test-error "an empty begin after a body's expression" #t
    (eval '(let () 1 (begin)) env))
  (test-equal "an empty begin among a body's definitions" 3
    (eval '(let () (begin) (define a 1) (begin (begin)) (define b 2) (+ a b)) env))
  (test-error "an empty begin as an operand" #t (eval '(list (begin)) env))
  (test-error "an empty begin as a branch" #t (eval '(if #t (begin) 1) env))
  (test-error "an empty begin as a definition's value" #t
    (eval '(define empty (begin)) env))
  (test-error "an empty begin in a begin that's an expression" #t
    (eval '(list (begin 1 (begin))) env))
  (test-error "when with no expression" #t (eval '(when #t) env))
  (test-error "a case clause with no expression" #t (eval '(case 1 ((1))) env))
  (test-error "a case clause headed by a variable named else" #t
    (eval '(let ((else 1)) (case 1 ((2) 'two) (else 'other))) env))
  (test-equal "a cond clause headed by a variable named else" 'second
    (eval '(let ((else #f)) (cond (else 'first) (#t 'second))) env))
  (test-equal "an empty begin at the top level" 'after
    (begin (eval '(begin) env) 'after))
  (test-equal "empty begins in a begin at the top level" 2
    (begin
      (eval '(begin (begin) (define top-after-empty 2) (begin (begin))) env)
      (eval 'top-after-empty env)))
  (test-error "a let with no body" #t (eval '(let ((x 1))) env))
  (test-error "a definition" #t
    (eval '(let () (define a 1) (set! a 2) (define b 3) b) env))
  (test-error "in a procedure" #t
    (eval '(lambda (x) (set! x 2) (define y 3) y) env))
  (test-error "in a begin" #t
    (eval '(let () (define a 1) (begin (set! a 2) (define b 3)) b) env))
  (test-error "a syntax definition" #t
    (eval '(let ()
             (define a 1)
             (set! a 2)
             (define-syntax double (syntax-rules () ((_ value) (* 2 value))))
             (double a))
          env))
  (test-equal "syntax among the definitions"
    4
    (eval '(let ()
             (define a 1)
             (define-syntax double (syntax-rules () ((_ value) (* 2 value))))
             (define b (double 2))
             b)
          env)))

(test-group "a macro that writes a body's definitions"
  (define env (environment '(scheme base)))
  (eval '(define-syntax define-one (syntax-rules () ((_ name value) (define name value))))
        env)
  (eval '(define-syntax define-pair
           (syntax-rules () ((_ a b) (begin (define a 1) (define b 2)))))
        env)
  (eval '(define (run) (define-one in-body 1) (define-pair left right) (list in-body left right))
        env)
  (test-equal "the body sees them" '(1 1 2) (eval '(run) env))
  (test-assert "the environment doesn't get them"
               (and (eval-fails? 'in-body env) (eval-fails? 'left env) (eval-fails? 'right env)))
  (test-equal "at the top level they are the environment's" '(1 2)
              (begin (eval '(define-pair top-left top-right) env)
                     (eval '(list top-left top-right) env))))

(test-group "an environment has only what it imports"
  (define only-car (environment '(only (scheme base) car)))
  ;; The expressions that evaluate, of those given.
  (define (evaluating expressions)
    (let loop ((rest expressions) (found '()))
      (cond ((null? rest) (reverse found))
            ((eval-fails? (car rest) only-car) (loop (cdr rest) found))
            (else (loop (cdr rest) (cons (car rest) found))))))

  (test-equal "the imported name" 1 ((eval 'car only-car) '(1 2)))
  (test-equal "booleans are data" '(#t #f) (list (eval #t only-car) (eval #f only-car)))
  (test-equal "the core forms are unbound" '()
              (evaluating '((if #t 1 2) (define x 1) (begin 1) (let () 1) (let ((x 1)) x)
                            (set! car 1) (lambda () 1))))
  (test-equal "the arithmetic procedures and not are unbound" '()
              (evaluating '((+ 1 2) (- 2 1) (* 1 2) (/ 4 2) (= 1 1) (< 1 2) (> 2 1)
                            (<= 1 2) (>= 2 1) (not #f) + - * / = < > <= >= not)))
  (test-equal "a name that isn't imported can be defined" '(1 2 3 4 5)
              (let ((env (environment '(only (scheme base) define list))))
                (eval '(define (let) 1) env)
                (eval '(define (begin) 2) env)
                (eval '(define (include) 3) env)
                (eval '(define (set! x) x) env)
                (eval '(define + 5) env)
                (eval '(list (let) (begin) (include) (set! 4) +) env)))
  (test-equal "an environment with no imports can import" 3
              (let ((env (environment)))
                (eval '(import (only (scheme base) +)) env)
                (eval '(+ 1 2) env))))

(test-group "variables named like syntax and like Python's words"
  (define (in-base . expressions)
    (let ((env (environment '(scheme base))))
      (let loop ((rest expressions))
        (if (null? (cdr rest))
            (eval (car rest) env)
            (begin (eval (car rest) env) (loop (cdr rest)))))))

  (test-equal "a procedure named if where if isn't imported" 3
              (let ((env (environment '(except (scheme base) if))))
                (eval '(define (if a b) (+ a b)) env)
                (eval '(if 1 2) env)))
  (test-equal "a definition takes the name from the syntax" '(3 (1 2) 5 6)
              (in-base '(define (if a b) (+ a b))
                       '(define and list)
                       '(define or 5)
                       '(define else 6)
                       '(list (if 1 2) (and 1 2) or else)))
  (test-equal "a procedure named if that calls itself" 6
              (in-base '(define (if n sum)
                          (cond ((= n 0) sum) (else (if (- n 1) (+ sum n)))))
                       '(if 3 0)))
  (test-equal "a procedure named when that calls itself" 6
              (in-base '(define (when n sum)
                          (cond ((= n 0) sum) (else (when (- n 1) (+ sum n)))))
                       '(when 3 0)))
  (test-equal "the syntax still works for the forms built on it" '(yes 2 (1 2))
              (in-base '(define (if a b) (+ a b))
                       '(define (and . rest) rest)
                       '(list (cond (#f 'no) (else 'yes)) (when #t 1 2)
                              (let loop ((i 0) (found '()))
                                (cond ((= i 2) (reverse found))
                                      (else (loop (+ i 1) (cons (+ i 1) found))))))))
  (test-equal "raise and import as variables" '(1 2)
              (in-base '(define raise 1) '(define import 2) '(list raise import)))
  (test-equal "None, True and False as variables" '(1 2 3)
              (in-base '(define None 1) '(define True 2) '(define (False) 3)
                       '(list None True (False))))
  (test-assert "None, True and False are unbound until they're defined"
               (and (eval-fails? 'None eval-base) (eval-fails? 'True eval-base)
                    (eval-fails? 'False eval-base)))
  (test-equal "None, True and False as parameters and let variables" '(1 2 3)
              (in-base '((lambda (None) (let ((True 2) (False 3)) (list None True False))) 1)))
  (test-equal "assignment" '(7 8 9)
              (in-base '(define if 1) '(define raise 2) '(define None 3)
                       '(set! if 7) '(set! raise 8) '(set! None 9)
                       '(list if raise None)))
  (test-equal "define-values and a record's procedures" '(1 2 (5) #t 5)
              (in-base '(define-values (if or) (values 1 2))
                       '(define-record-type box (and value) else (value import))
                       '(list if or (list (import (and 5))) (else (and 5)) (import (and 5)))))
  (test-equal "a macro's template means its module's variable" '(3 3)
              (in-base '(define (if a b) (+ a b))
                       '(define-syntax add (syntax-rules () ((_ a b) (if a b))))
                       '(list (add 1 2) (let ((if list)) (add 1 2)))))
  (test-equal "raise is a procedure" '(#t boom boom thrown)
              (in-base '(list (procedure? raise)
                              (guard (e (#t e)) (for-each raise '(boom)))
                              (guard (e (#t e)) (apply raise '(boom)))
                              (guard (e (#t e)) ((car (list raise)) 'thrown)))))
  (test-equal "raise under another name is a procedure" '(#t boom)
              (eval '(b:list (b:procedure? b:raise)
                             (b:guard (e (#t e)) (b:for-each b:raise (b:quote (boom)))))
                    (environment '(prefix (scheme base) b:)))))

(test-group "names that syntax was imported under, as data"
  (define prefixed (environment '(prefix (scheme base) b:)))
  (eval '(b:define-syntax name-of (b:syntax-rules () ((_ x) (b:quote x)))) prefixed)
  (eval '(b:define-syntax names-of (b:syntax-rules () ((_ x b:...) (b:quote (x b:...)))))
        prefixed)
  (eval '(b:define-syntax quoted-twice (b:syntax-rules () ((_ x) (name-of x)))) prefixed)

  (test-equal "a macro quotes a form's name" 'b:let (eval '(name-of b:let) prefixed))
  (test-equal "a macro quotes a keyword's name" 'b:else (eval '(name-of b:else) prefixed))
  (test-equal "a macro quotes lambda's and quote's names" '(b:lambda b:quote)
              (eval '(names-of b:lambda b:quote) prefixed))
  (test-equal "a macro quotes several names" '(b:if b:cond b:=> b:_ b:define b:car)
              (eval '(names-of b:if b:cond b:=> b:_ b:define b:car) prefixed))
  (test-equal "a macro quotes a form that uses them" '(b:let ((x 1)) (b:cond (b:else x)))
              (eval '(name-of (b:let ((x 1)) (b:cond (b:else x)))) prefixed))
  (test-equal "through another macro" 'b:let (eval '(quoted-twice b:let) prefixed))
  (test-equal "the ellipsis's name" 'b:... (eval '(name-of b:...) prefixed))
  (test-equal "a renamed keyword" '(otherwise then)
              (let ((env (environment '(rename (scheme base) (else otherwise) (=> then)))))
                (eval '(define-syntax names-of (syntax-rules () ((_ x ...) '(x ...)))) env)
                (eval '(names-of otherwise then) env)))
  (test-equal "a case label" 'found
              (eval '(b:let-syntax ((find (b:syntax-rules ()
                                            ((_ key label) (b:case key ((label) (b:quote found))
                                                             (b:else (b:quote missing)))))))
                       (find (b:quote b:let) b:let))
                    prefixed))
  (test-equal "the names still mean the syntax" '(1 2)
              (eval '(b:let-syntax ((run (b:syntax-rules () ((_ form) form))))
                       (b:list (run (b:let ((x 1)) x)) (run (b:cond (#f 1) (b:else 2)))))
                    prefixed)))

(test-group "definitions of names that syntax was imported under"
  (define (in-prefixed . expressions)
    (let ((env (environment '(prefix (scheme base) b:))))
      (let loop ((rest expressions))
        (if (null? (cdr rest))
            (eval (car rest) env)
            (begin (eval (car rest) env) (loop (cdr rest)))))))

  (test-equal "a procedure and a variable" '((1 2) (3 4))
              (in-prefixed '(b:define (b:begin . items) items)
                           '(b:define b:when b:list)
                           '(b:list (b:begin 1 2) (b:when 3 4))))
  (test-equal "syntax" '(mine 1)
              (in-prefixed '(b:define-syntax b:unless
                              (b:syntax-rules () ((_ x) (b:quote (mine x)))))
                           '(b:unless 1)))
  (test-equal "define-values and a record's procedures" '((1) #(2) #t 3)
              (in-prefixed '(b:define-values (b:let b:do) (b:values b:list b:vector))
                           '(b:define-record-type box (b:case v) b:letrec (v b:let*))
                           '(b:list (b:let 1) (b:do 2) (b:letrec (b:case 3)) (b:let* (b:case 3)))))
  (test-equal "in a top-level begin" '(1 (2))
              (in-prefixed '(b:begin (b:define b:and 1) (b:define (b:or . items) items))
                           '(b:list b:and (b:or 2))))
  (test-equal "an internal definition" '((2 1) (1 2))
              (in-prefixed '(b:define (inside)
                              (b:define-values (b:and b:or) (b:values 1 2))
                              (b:list b:and b:or))
                           '(b:list (b:let* ((x 1)) (b:define (b:if a) (b:list a x)) (b:if 2))
                                    (inside))))
  (test-equal "a parameter, a let variable and a loop variable" '((1 2) (1 2) (1) (1) (1))
              (in-prefixed '(b:define (call b:cond) (b:cond 1 2))
                           '(b:list (call b:list)
                                    ((b:lambda (b:define) (b:define 1 2)) b:list)
                                    (b:let ((b:begin b:list)) (b:begin 1))
                                    (b:let loop ((b:begin b:list) (i 0))
                                      (b:if (b:= i 1) (b:begin i) (loop b:begin (b:+ i 1))))
                                    (b:do ((b:let b:list) (i 0 (b:+ i 1))) ((b:= i 1) (b:let i))))))
  (test-equal "an internal definition used with a parameter" '((1 2) 3)
              (in-prefixed '(b:define (collect b:cond)
                              (b:define (b:let . items) items)
                              (b:let (b:cond 1 2) (b:begin 3)))
                           '(collect b:list)))
  (test-equal "a keyword's name" '(2 matched matched)
              (in-prefixed '(b:define b:else #f)
                           '(b:define b:_ 3)
                           '(b:define-syntax any
                              (b:syntax-rules () ((_ b:_) (b:quote matched))))
                           '(b:list (b:cond (b:else 1) (#t 2)) (any 3) (any 4))))
  (test-equal "the names still mean the syntax where they aren't defined" '(1 3)
              (in-prefixed '(b:define (shadow b:if) b:if)
                           '(b:list (b:if #t 1 2) (shadow 3)))))

(test-group "names a macro's module binds, as data"
  (define (in-base . expressions)
    (let ((env (environment '(scheme base))))
      (let loop ((rest expressions))
        (if (null? (cdr rest))
            (eval (car rest) env)
            (begin (eval (car rest) env) (loop (cdr rest)))))))

  (test-equal "a template hands another macro its module's names"
              '(letrec car + else name-of free-name vector-ref if)
              (in-base '(define-syntax name-of (syntax-rules () ((_ x) 'x)))
                       '(define-syntax in-template
                          (syntax-rules ()
                            ((_) (list (name-of letrec) (name-of car) (name-of +)
                                       (name-of else) (name-of name-of) (name-of free-name)
                                       (name-of vector-ref) (name-of if)))))
                       '(in-template)))
  (test-equal "under a prefix" '(b:letrec b:car b:+ b:else name-of free-name)
              (let ((env (environment '(prefix (scheme base) b:))))
                (eval '(b:define-syntax name-of (b:syntax-rules () ((_ x) (b:quote x)))) env)
                (eval '(b:define-syntax in-template
                         (b:syntax-rules ()
                           ((_) (b:list (name-of b:letrec) (name-of b:car) (name-of b:+)
                                        (name-of b:else) (name-of name-of)
                                        (name-of free-name)))))
                      env)
                (eval '(in-template) env)))
  (test-equal "a template that quotes the names" '(b:let b:else b:car)
              (let ((env (environment '(prefix (scheme base) b:))))
                (eval '(b:define-syntax holds
                         (b:syntax-rules () ((_) (b:quote (b:let b:else b:car)))))
                      env)
                (eval '(holds) env)))
  (test-equal "the names still mean the bindings" '(1 (2 3))
              (in-base '(define-syntax run (syntax-rules () ((_ form) form)))
                       '(define-syntax in-template
                          (syntax-rules () ((_) (list (run (car '(1 2))) (run (list 2 3))))))
                       '(let ((car cdr) (list vector)) (in-template)))))

(test-group "lambda is bound by import"
  (test-equal "lambda needs only its own import" 42
              (eval '((lambda (x) x) 42) (environment '(only (scheme base) lambda))))
  (test-assert "lambda, not imported, is an unbound variable"
               (eval-fails? '((lambda (x) x) 42) (environment '(only (scheme base) car))))
  (test-equal "a definition's internal procedures need no lambda" 3
              (let ((env (environment '(only (scheme base) define +))))
                (eval '(define (add-two x) (define (add-one y) (+ y 1)) (add-one (add-one x)))
                      env)
                (eval '(add-two 1) env)))
  (test-equal "a library macro's lambda needs no import where the macro is used" 44
              (eval '(force (delay 44)) (environment '(only (scheme lazy) delay force))))
  (test-equal "a parameter or let variable named lambda is a variable" '(10 (1 2))
              (eval '(list ((lambda (lambda) (lambda 5)) (lambda (n) (* n 2)))
                           (let ((lambda list)) (lambda 1 2)))
                    eval-base))
  (test-assert "the reader has no name of its own for lambda"
               (and (import-fails? '(only (scheme base) scheme-lambda))
                    (eval-fails? '((scheme-lambda (x) x) 42) eval-base)))
  (test-equal "a quoted lambda expression keeps its symbol" "lambda"
              (eval '(symbol->string (car '(lambda (x) x))) eval-base)))

(test-group "the names (scheme base) exports"
  (test-assert "every R7RS name can be imported"
    (environment
     '(only (scheme base)
        * + - ... / < <= = => > >= _ abs and append apply assoc assq assv begin
        binary-port? boolean=? boolean? bytevector bytevector-append bytevector-copy
        bytevector-copy! bytevector-length bytevector-u8-ref bytevector-u8-set! bytevector?
        caar cadr call-with-current-continuation call-with-port call-with-values call/cc
        car case cdar cddr cdr ceiling char->integer char-ready? char<=? char<? char=?
        char>=? char>? char? close-input-port close-output-port close-port complex? cond
        cond-expand cons current-error-port current-input-port current-output-port define
        define-record-type define-syntax define-values denominator do dynamic-wind else
        eof-object eof-object? eq? equal? eqv? error error-object-irritants
        error-object-message error-object? even? exact exact-integer-sqrt exact-integer?
        exact? expt features file-error? floor floor-quotient floor-remainder floor/
        flush-output-port for-each gcd get-output-bytevector get-output-string guard if
        include include-ci inexact inexact? input-port-open? input-port? integer->char
        integer? lambda lcm length let let* let*-values let-syntax let-values letrec
        letrec* letrec-syntax list list->string list->vector list-copy list-ref list-set!
        list-tail list? make-bytevector make-list make-parameter make-string make-vector
        map max member memq memv min modulo negative? newline not null? number->string
        number? numerator odd? open-input-bytevector open-input-string
        open-output-bytevector open-output-string or output-port-open? output-port? pair?
        parameterize peek-char peek-u8 port? positive? procedure? quasiquote quote quotient
        raise raise-continuable rational? rationalize read-bytevector read-bytevector!
        read-char read-error? read-line read-string read-u8 real? remainder reverse round
        set! set-car! set-cdr! square string string->list string->number string->symbol
        string->utf8 string->vector string-append string-copy string-copy! string-fill!
        string-for-each string-length string-map string-ref string-set! string<=? string<?
        string=? string>=? string>? string? substring symbol->string symbol=? symbol?
        syntax-error syntax-rules textual-port? truncate truncate-quotient
        truncate-remainder truncate/ u8-ready? unless unquote unquote-splicing utf8->string
        values vector vector->list vector->string vector-append vector-copy vector-copy!
        vector-fill! vector-for-each vector-length vector-map vector-ref vector-set!
        vector? when with-exception-handler write-bytevector write-char write-string
        write-u8 zero?)))
  (test-assert "the R5RS names for exact and inexact belong to (scheme r5rs)"
               (and (import-fails? '(only (scheme base) exact->inexact))
                    (import-fails? '(only (scheme base) inexact->exact))))
  (test-assert "car+cdr belongs to (srfi 1)"
               (and (import-fails? '(only (scheme base) car+cdr))
                    (procedure? (eval 'car+cdr (environment '(only (srfi 1) car+cdr)))))))
