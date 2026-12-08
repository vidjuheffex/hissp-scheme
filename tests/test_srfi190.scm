(import (scheme base)
        (scheme eval)
        (srfi 64)
        (only (srfi 158) generator->list gmap gtake)
        (srfi 190)
        (rename (only (srfi 190) yield coroutine-generator)
                (yield s190-emit)
                (coroutine-generator s190-generator))
        (prefix (only builtins str isinstance SyntaxError) py-)
        (rename (only operator contains) (contains py-contains)))

(test-begin "srfi-190")

;; The message of the syntax error that evaluating `forms` raises, or #f.
(define (s190-error forms)
  (let ((env (environment '(scheme base) '(srfi 158) '(srfi 190))))
    (guard (e ((py-isinstance e py-SyntaxError) (py-str e)))
      (for-each (lambda (form) (eval form env)) forms)
      #f)))

(define (s190-rejects? text . forms)
  (let ((message (s190-error forms)))
    (and message (py-contains message text))))

;; ---------------------------------------------------------------------------
;; The examples of the SRFI document, as it has them
;; ---------------------------------------------------------------------------

(define-coroutine-generator (s190-g n)
  (do ((i 0 (+ i 1)))
      ((<= n i))
    (yield i)))

(test-group "the document's examples"
  (test-equal "coroutine-generator" '(0 1 2)
              (generator->list
               (coroutine-generator
                 (do ((i 0 (+ i 1)))
                     ((<= 3 i))
                   (yield i)))))
  (test-equal "the yielding procedure passed to a helper procedure" '(0 1 4)
              (generator->list
               (let ((yield-square (lambda (yield i) (yield (* i i)))))
                 (coroutine-generator
                   (do ((i 0 (+ i 1)))
                       ((<= 3 i))
                     (yield-square yield i))))))
  (test-equal "a local macro that yields" '(0 1 4)
              (generator->list
               (let-syntax ((yield-square (syntax-rules () ((_ i) (yield (* i i))))))
                 (coroutine-generator
                   (do ((i 0 (+ i 1)))
                       ((<= 3 i))
                     (yield-square i))))))
  (test-equal "define-coroutine-generator" '(0 1 2 3)
              (generator->list (s190-g 4))))

;; ---------------------------------------------------------------------------
;; coroutine-generator and yield
;; ---------------------------------------------------------------------------

(define-syntax s190-yield-twice
  (syntax-rules () ((_ x) (begin (yield x) (yield x)))))

(test-group "coroutine-generator"
  (test-equal "the body starts when the generator is first called"
              '(made started 1)
              (let* ((log '())
                     (g (coroutine-generator
                          (set! log (cons 'started log))
                          (yield 1))))
                (set! log (cons 'made log))
                (let ((value (g)))
                  (reverse (cons value log)))))
  (test-equal "the end of the body is the end of the generator" '(1 #t #t)
              (let ((g (coroutine-generator (yield 1))))
                (let* ((a (g)) (b (g)) (c (g)))
                  (list a (eof-object? b) (eof-object? c)))))
  (test-equal "a body that yields nothing" '()
              (generator->list (coroutine-generator #f)))
  (test-equal "a body with definitions" '(1 2)
              (generator->list
               (coroutine-generator
                 (define x 1)
                 (define (next) (+ x 1))
                 (yield x)
                 (yield (next)))))
  (test-equal "a body that never ends" '(0 1 2 3 4)
              (generator->list
               (gtake (coroutine-generator
                        (let loop ((i 0))
                          (yield i)
                          (loop (+ i 1))))
                      5)))
  (test-equal "with a generator procedure of SRFI 158" '(1 4 9)
              (generator->list
               (gmap (lambda (x) (* x x))
                     (coroutine-generator (for-each yield '(1 2 3))))))
  (test-equal "an error in the body is raised in the caller" 'caught
              (guard (e (#t 'caught))
                ((coroutine-generator (error "no")))))
  (test-equal "under other names" '(1 2)
              (generator->list (s190-generator (s190-emit 1) (yield 2)))))

(test-group "yield"
  (test-equal "it's a procedure" '(#t (1 2 3))
              (let* ((procedure 'unknown)
                     (items (generator->list
                             (coroutine-generator
                               (set! procedure (procedure? yield))
                               (for-each yield '(1 2 3))))))
                (list procedure items)))
  (test-equal "applied" '(1)
              (generator->list (coroutine-generator (apply yield '(1)))))
  (test-equal "kept in a variable" '(1)
              (generator->list
               (coroutine-generator
                 (let ((out yield))
                   (out 1)))))
  (test-equal "in a procedure written in the body" '(1 2)
              (generator->list
               (coroutine-generator
                 (define (both) (yield 1) (yield 2))
                 (both))))
  (test-equal "in a macro written outside the body" '(a a)
              (generator->list (coroutine-generator (s190-yield-twice 'a))))
  (test-equal "a generator in a body has its own" '((1 2) done)
              (generator->list
               (coroutine-generator
                 (yield (generator->list
                         (coroutine-generator (yield 1) (yield 2))))
                 (yield 'done))))
  (test-equal "a variable named yield is the variable" '((1))
              (generator->list
               (coroutine-generator
                 (yield (let ((yield list))
                          (yield 1))))))
  (test-equal "a variable of the name the form uses for the procedure" '(mine)
              (let ((%yield 'mine))
                (generator->list (coroutine-generator (yield %yield))))))

;; ---------------------------------------------------------------------------
;; define-coroutine-generator
;; ---------------------------------------------------------------------------

(define-coroutine-generator s190-once
  (yield 'a)
  (yield 'b))

(define-coroutine-generator (s190-rest first . rest)
  (yield first)
  (for-each yield rest))

(define-coroutine-generator (s190-all . items)
  (for-each yield items))

(test-group "define-coroutine-generator"
  (test-equal "each call makes a generator" '((0) (0 1))
              (list (generator->list (s190-g 1))
                    (generator->list (s190-g 2))))
  (test-equal "a name alone is defined as a generator" '(a b)
              (generator->list s190-once))
  (test-equal "formals with a rest" '(1 2 3)
              (generator->list (s190-rest 1 2 3)))
  (test-equal "a rest alone" '(1 2)
              (generator->list (s190-all 1 2)))
  (test-equal "in a body" '(3 2 1)
              (let ()
                (define-coroutine-generator (down n)
                  (let loop ((n n))
                    (when (> n 0)
                      (yield n)
                      (loop (- n 1)))))
                (generator->list (down 3)))))

;; ---------------------------------------------------------------------------
;; Errors
;; ---------------------------------------------------------------------------

(test-group "yield outside the body of a coroutine generator"
  (test-equal "alone" #t
              (s190-rejects? "yield used outside of a coroutine generator" 'yield))
  (test-equal "called" #t
              (s190-rejects? "yield used outside of a coroutine generator" '(yield 1)))
  (test-equal "in a procedure that a body calls" #t
              (s190-rejects? "yield used outside of a coroutine generator"
                             '(define (outside) (yield 1))
                             '(coroutine-generator (outside))))
  (test-equal "after the form" #t
              (s190-rejects? "yield used outside of a coroutine generator"
                             '(begin (coroutine-generator (yield 1)) (yield 2)))))

(test-group "malformed forms"
  (test-equal "yield assigned" #t
              (s190-rejects? "set!: yield is a syntax keyword"
                             '(coroutine-generator (set! yield 1))))
  (test-equal "no body" #t
              (s190-rejects? "a body needs an expression" '(coroutine-generator)))
  (test-equal "define-coroutine-generator alone" #t
              (s190-rejects? "no syntax-rules pattern matched for define-coroutine-generator"
                             '(define-coroutine-generator))))

(test-group "features"
  (test-equal "the library" #t
              (cond-expand ((library (srfi 190)) #t) (else #f)))
  (test-equal "the feature identifiers" '(#t #t)
              (list (cond-expand (srfi-139 #t) (else #f))
                    (cond-expand (srfi-190 #t) (else #f)))))

(test-end "srfi-190")
