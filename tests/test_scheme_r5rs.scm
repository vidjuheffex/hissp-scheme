(import (scheme base) (scheme eval) (srfi 64)
        (only (scheme r5rs) null-environment scheme-report-environment))

(define r5rs (environment '(scheme r5rs)))

(define (r5rs-fails? thunk)
  (guard (e (#t #t)) (thunk) #f))

(test-group "scheme r5rs"
  (test-assert "every R5RS name can be imported"
    (environment
     '(only (scheme r5rs)
        * + - ... / < <= = => > >= _ abs acos and angle append apply asin assoc assq assv
        atan begin boolean? caaaar caaadr caaar caadar caaddr caadr caar cadaar cadadr
        cadar caddar cadddr caddr cadr call-with-current-continuation call-with-input-file
        call-with-output-file call-with-values car case cdaaar cdaadr cdaar cdadar cdaddr
        cdadr cdar cddaar cddadr cddar cdddar cddddr cdddr cddr cdr ceiling char->integer
        char-alphabetic? char-ci<=? char-ci<? char-ci=? char-ci>=? char-ci>? char-downcase
        char-lower-case? char-numeric? char-ready? char-upcase char-upper-case?
        char-whitespace? char<=? char<? char=? char>=? char>? char? close-input-port
        close-output-port complex? cond cons cos current-input-port current-output-port
        define define-syntax delay denominator display do dynamic-wind else eof-object? eq?
        equal? eqv? eval even? exact->inexact exact? exp expt floor for-each force gcd if
        imag-part inexact->exact inexact? input-port? integer->char integer?
        interaction-environment lambda lcm length let let* let-syntax letrec letrec-syntax
        list list->string list->vector list-ref list-tail list? load log magnitude
        make-polar make-rectangular make-string make-vector map max member memq memv min
        modulo negative? newline not null-environment null? number->string number?
        numerator odd? open-input-file open-output-file or output-port? pair? peek-char
        positive? procedure? quasiquote quote quotient rational? rationalize read read-char
        real-part real? remainder reverse round scheme-report-environment set! set-car!
        set-cdr! sin sqrt string string->list string->number string->symbol string-append
        string-ci<=? string-ci<? string-ci=? string-ci>=? string-ci>? string-copy
        string-fill! string-length string-ref string-set! string<=? string<? string=?
        string>=? string>? string? substring symbol->string symbol? syntax-rules tan
        truncate values vector vector->list vector-fill! vector-length vector-ref
        vector-set! vector? with-input-from-file with-output-to-file write write-char
        zero?)))
  (test-assert "names R7RS added are not R5RS names"
               (and (r5rs-fails? (lambda () (environment '(only (scheme r5rs) when))))
                    (r5rs-fails? (lambda () (environment '(only (scheme r5rs) exact))))
                    (r5rs-fails? (lambda () (environment '(only (scheme r5rs) bytevector))))))

  (test-equal "exact->inexact" 0.5 (eval '(exact->inexact 1/2) r5rs))
  (test-equal "inexact->exact" 5/2 (eval '(inexact->exact 2.5) r5rs))
  (test-equal "an R5RS program's syntax and procedures" '(2 4 6)
              (eval '(letrec ((double-all
                               (lambda (items)
                                 (cond ((null? items) '())
                                       (else (cons (* 2 (car items))
                                                   (double-all (cdr items))))))))
                       (double-all `(1 ,(+ 1 1) 3)))
                    r5rs))
  (test-equal "a macro written with R5RS syntax-rules" '(3 2 1)
              (let ((env (environment '(scheme r5rs))))
                (eval '(define-syntax backwards
                         (syntax-rules () ((_ item ...) (reverse (list item ...)))))
                      env)
                (eval '(backwards 1 2 3) env)))
  (test-equal "eval and a promise" 6
              (eval '(force (delay (eval '(* 2 3) (scheme-report-environment 5)))) r5rs))

  (test-equal "scheme-report-environment has the R5RS bindings" '(2 . 0.5)
              (eval '(cons (cadr '(1 2)) (exact->inexact 1/2)) (scheme-report-environment 5)))
  (test-assert "scheme-report-environment has no R7RS additions"
               (r5rs-fails? (lambda () (eval '(when #t 1) (scheme-report-environment 5)))))
  (test-equal "null-environment has the syntax" 3
              (eval '(let ((x 1)) (if #t (begin (set! x 3) x) 0)) (null-environment 5)))
  (test-equal "null-environment has syntax-rules" 'kept
              (let ((env (null-environment 5)))
                (eval '(define-syntax keep (syntax-rules () ((_ x) x))) env)
                (eval '(keep 'kept) env)))
  (test-assert "null-environment has no procedures"
               (and (r5rs-fails? (lambda () (eval '(car '(1)) (null-environment 5))))
                    (r5rs-fails? (lambda () (eval '(+ 1 2) (null-environment 5))))))
  (test-assert "the environments are those of version 5"
               (and (r5rs-fails? (lambda () (scheme-report-environment 7)))
                    (r5rs-fails? (lambda () (null-environment 4))))))
