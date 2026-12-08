(import (scheme base)
        (only (scheme python) dot-syntax)
        (srfi 64)
        (srfi 177)
        (only (srfi 18) current-exception-handler)
        (only weakref ref)
        (only ocotillo.runtime.control_runtime ContinuationError))

;; ---------------------------------------------------------------------------
;; Tail calls
;; ---------------------------------------------------------------------------

(define (tc-count-down n)
  (if (= n 0)
    'done
    (tc-count-down (- n 1))))

(define (tc-even? n)
  (if (= n 0) #t (tc-odd? (- n 1))))

(define (tc-odd? n)
  (if (= n 0) #f (tc-even? (- n 1))))

(define (tc-internal-even? n)
  (define (ev? n)
    (if (= n 0) #t (od? (- n 1))))
  (define (od? n)
    (if (= n 0) #f (ev? (- n 1))))
  (ev? n))

(define (tc-named-let-sum n)
  (let loop ((i 0) (acc 0))
    (if (= i n)
      acc
      (loop (+ i 1) (+ acc i)))))

;; A tail call to an earlier definition that makes no tail calls of its own
;; is an ordinary call. These hold either way.
(define (tc-plain x) (list 'plain x))
(define (tc-calls-plain x) (tc-plain x))
(define (tc-calls-given tc-plain x) (tc-plain x))
(define (tc-plain-at-the-end n)
  (if (= n 0) (tc-plain 'done) (tc-plain-at-the-end (- n 1))))
(define tc-replaced (lambda (x) (list 'first x)))
(define (tc-calls-replaced x) (tc-replaced x))
(set! tc-replaced (lambda (x) (list 'second x)))
(define (tc-countdown-through n) (if (= n 0) 'through (tc-calls-countdown (- n 1))))
(define (tc-calls-countdown n) (tc-countdown-through n))

;; Each call leaves its loop by a tail call, so the stack stays level.
(define (tc-named-let-into-tail n)
  (let loop ((i 0))
    (cond ((< i 3) (loop (+ i 1)))
          ((= n 0) 'done)
          (else (tc-named-let-into-tail (- n 1))))))

(define (tc-cond-loop n)
  (cond
    ((= n 0) 'cond-done)
    (else (tc-cond-loop (- n 1)))))

(define (tc-cond-arrow-loop n)
  (cond
    ((= n 0) 'arrow-done)
    ((> n 0) => (lambda (ignored) (tc-cond-arrow-loop (- n 1))))))

(define (tc-case-loop n)
  (case (if (= n 0) "zero" "more")
    (("zero") 'case-done)
    (else (tc-case-loop (- n 1)))))

(define (tc-and-loop n)
  (if (= n 0) 'and-done (and #t (tc-and-loop (- n 1)))))

(define (tc-or-loop n)
  (if (= n 0) 'or-done (or #f (tc-or-loop (- n 1)))))

(define (tc-when-loop n)
  (if (= n 0) 'when-done (when #t (tc-when-loop (- n 1)))))

(define (tc-unless-loop n)
  (if (= n 0) 'unless-done (unless #f (tc-unless-loop (- n 1)))))

(define (tc-let-loop n)
  (if (= n 0)
    'let-done
    (let ((next (- n 1)))
      (tc-let-loop next))))

(define (tc-let*-loop n)
  (if (= n 0)
    'let*-done
    (let* ((a (- n 1))
           (b a))
      (tc-let*-loop b))))

(define (tc-do-sum n)
  (do ((i 0 (+ i 1))
       (acc 0 (+ acc i)))
      ((= i n) acc)))

(define (tc-do-exit n)
  (do () (#t (if (= n 0) 'done (tc-do-exit (- n 1))))))

(define (tc-apply-loop n)
  (if (= n 0)
    'apply-done
    (apply tc-apply-loop (list (- n 1)))))

(define (tc-lambda-loop n)
  ((lambda (m)
     (if (= m 0) 'lambda-done (tc-lambda-loop (- m 1))))
   n))

(test-group "tail calls"
  (test-equal "self tail call" 'done (tc-count-down 200000))
  (test-equal "named let 1,000,000 iterations"
              499999500000
              (tc-named-let-sum 1000000))
  (test-equal "tail call to an earlier plain procedure" '(plain 1) (tc-calls-plain 1))
  (test-equal "a parameter shadows an earlier plain procedure" '(given 1)
              (tc-calls-given (lambda (x) (list 'given x)) 1))
  (test-equal "self tail calls ending in a plain procedure" '(plain done)
              (tc-plain-at-the-end 200000))
  (test-equal "tail call to an earlier definition sees its assignment" '(second 1)
              (tc-calls-replaced 1))
  (test-equal "mutual tail calls through an earlier definition" 'through
              (tc-countdown-through 200000))
  (test-equal "mutual top-level tail calls" #t (tc-even? 100000))
  (test-equal "mutual top-level tail calls odd" #f (tc-odd? 100000))
  (test-equal "mutual internal-define tail calls" #t (tc-internal-even? 100000))
  (test-equal "cond tail" 'cond-done (tc-cond-loop 100000))
  (test-equal "cond => tail" 'arrow-done (tc-cond-arrow-loop 100000))
  (test-equal "case tail" 'case-done (tc-case-loop 100000))
  (test-equal "and tail" 'and-done (tc-and-loop 100000))
  (test-equal "or tail" 'or-done (tc-or-loop 100000))
  (test-equal "when tail" 'when-done (tc-when-loop 100000))
  (test-equal "unless tail" 'unless-done (tc-unless-loop 100000))
  (test-equal "let body tail" 'let-done (tc-let-loop 100000))
  (test-equal "let* body tail" 'let*-done (tc-let*-loop 100000))
  (test-equal "do loop" 4999950000 (tc-do-sum 100000))
  (test-equal "tail call from do exit" 'done (tc-do-exit 200000))
  (test-equal "do updates bindings simultaneously" '(2 1)
    (do ((i 0 (+ i 1)) (x 1 y) (y 2 x)) ((= i 3) (list x y))))
  (test-equal "do uses fresh mutable bindings for closures" '(12 11 10)
    (let ((saved '()))
      (do ((i 0 (+ i 1)) (x 0 (+ i 1)))
          ((= i 3) (map (lambda (get) (get)) saved))
        (set! saved (cons (lambda () x) saved))
        (set! x (+ x 10)))))
  (test-equal "do preserves a tuple-valued exit in argument position" '(1 ())
    (list (do () (0 1)) (do () (#t '()))))
  (test-equal "apply tail" 'apply-done (tc-apply-loop 100000))
  (test-equal "immediate lambda tail" 'lambda-done (tc-lambda-loop 100000)))

;; ---------------------------------------------------------------------------
;; Derived binding forms
;; ---------------------------------------------------------------------------

(test-group "binding forms"
  (test-equal "let*" 3 (let* ((a 1) (b (+ a 1))) (+ a b)))
  (test-equal "letrec"
              #t
              (letrec ((ev? (lambda (n) (if (= n 0) #t (od? (- n 1)))))
                       (od? (lambda (n) (if (= n 0) #f (ev? (- n 1))))))
                (ev? 10)))
  (test-equal "letrec*" 2 (letrec* ((a 1) (b (+ a 1))) b))
  (test-equal "named let" '(3 2 1)
              (let build ((n 1) (acc '()))
                (if (> n 3) acc (build (+ n 1) (cons n acc)))))
  (test-equal "named let releases its recursive procedure" #f
              (let ((weak (let loop ((n 1))
                            (if (= n 0) (ref loop) (loop 0)))))
                (procedure? (weak))))
  (test-equal "escaped closure keeps the named let callable" 42
              (let ((resume (let loop ((n 0))
                              (if (= n 0) (lambda () (loop 42)) n))))
                (resume)))
  (test-equal "named let assignment is shared across invocations" 'changed
              (let loop ((read-tag #f))
                (if read-tag
                    (begin (set! loop 'changed) (read-tag))
                    (loop (lambda () loop)))))
  ;; A named let that only calls its tag from its own tail positions runs
  ;; as a loop. These hold either way.
  (test-equal "named let through cond, when and let" '(0 2 4)
              (let loop ((n 5) (evens '()))
                (cond ((< n 0) evens)
                      ((odd? n) (loop (- n 1) evens))
                      (else (let ((found (cons n evens)))
                              (when (>= n 0) (loop (- n 1) found)))))))
  (test-equal "named let with a one-armed if that doesn't loop" 3
              (let ((seen 0))
                (let loop ((n 0))
                  (set! seen n)
                  (if (< n 3) (loop (+ n 1))))
                seen))
  (test-equal "named let with no variables" 3
              (let ((n 0))
                (let loop ()
                  (set! n (+ n 1))
                  (if (< n 3) (loop) n))))
  (test-equal "named let closures keep their own iteration's variables" '(0 1 2)
              (let loop ((i 0) (made '()))
                (if (= i 3)
                    (map (lambda (thunk) (thunk)) (reverse made))
                    (loop (+ i 1) (cons (lambda () i) made)))))
  (test-equal "named let assigning its own variable" 10
              (let loop ((i 0) (total 0))
                (set! total (+ total i))
                (if (= i 4) total (loop (+ i 1) total))))
  (test-equal "named let inside a named let" '((1 1) (1 0) (0 1) (0 0))
              (let outer ((i 0) (pairs '()))
                (if (= i 2)
                    pairs
                    (outer (+ i 1)
                           (let inner ((j 0) (pairs pairs))
                             (if (= j 2) pairs (inner (+ j 1) (cons (list i j) pairs))))))))
  (test-equal "named let whose tag an inner binding shadows" '(inner 2)
              (let loop ((n 0))
                (if (< n 2)
                    (loop (+ n 1))
                    (let ((loop (lambda (x) (list 'inner x))))
                      (loop n)))))
  (test-equal "named let that recurses outside tail position" '(3 2 1)
              (let build ((n 3))
                (if (= n 0) '() (cons n (build (- n 1))))))
  (test-equal "named let passing its tag as a value" '(2 3 4)
              (let bump ((x '(1 2 3)))
                (if (pair? x) (map bump x) (+ x 1))))
  (test-equal "named let leaving through a do loop" 6
              (let loop ((n 0))
                (if (< n 3)
                    (loop (+ n 1))
                    (do ((i 0 (+ i 1)) (sum n (+ sum i))) ((= i 3) sum)))))
  (test-equal "named let whose result is a tail call" 'done
              (tc-named-let-into-tail 100000))
  (test-equal "do with body" '(2 1 0)
              (let ((acc '()))
                (do ((i 0 (+ i 1)))
                    ((= i 3) acc)
                  (set! acc (cons i acc))))))

;; ---------------------------------------------------------------------------
;; Escape continuations
;; ---------------------------------------------------------------------------

(define (tc-find-first pred lst)
  (call/cc
    (lambda (escape)
      (let loop ((rest lst))
        (unless (null? rest)
          (when (pred (car rest))
            (escape (car rest)))
          (loop (cdr rest))))
      #f)))

(define (tc-find-pair target rows)
  (call-with-current-continuation
    (lambda (escape)
      (let outer ((rows rows))
        (unless (null? rows)
          (let inner ((cols (car rows)))
            (unless (null? cols)
              (when (= (car cols) target)
                (escape (list 'found target)))
              (inner (cdr cols))))
          (outer (cdr rows))))
      'missing)))

(define tc-saved-k #f)

(test-group "escape continuations"
  (test-equal "call/cc normal return" 5 (call/cc (lambda (k) 5)))
  (test-equal "call/cc escape value" 7 (+ 1 (call/cc (lambda (k) (k 6) 100))))
  (test-equal "early exit from loop" 3 (tc-find-first (lambda (x) (> x 2)) '(1 2 3 4)))
  (test-equal "no exit" #f (tc-find-first (lambda (x) (> x 9)) '(1 2 3)))
  (test-equal "escape from nested loops" '(found 5) (tc-find-pair 5 '((1 2) (3 4) (5 6))))
  (test-equal "nested loops miss" 'missing (tc-find-pair 9 '((1 2) (3 4))))
  (test-equal "inner continuation escapes outer call/cc"
              'outer
              (call/cc
                (lambda (outer)
                  (call/cc
                    (lambda (inner)
                      (outer 'outer)))
                  'not-reached)))
  (test-equal "multiple values through continuation"
              '(1 2)
              (call-with-values
                (lambda () (call/cc (lambda (k) (k 1 2))))
                list))
  (test-error "re-entering an exited continuation"
              ContinuationError
              (begin
                (call/cc (lambda (k) (set! tc-saved-k k) 1))
                (tc-saved-k 2))))

;; ---------------------------------------------------------------------------
;; values
;; ---------------------------------------------------------------------------

(test-group "values"
  (test-equal "call-with-values" 3 (call-with-values (lambda () (values 1 2)) +))
  (test-equal "single value" 4 (values 4))
  (test-equal "zero values to consumer" '() (call-with-values (lambda () (values)) list)))

;; ---------------------------------------------------------------------------
;; dynamic-wind
;; ---------------------------------------------------------------------------

(define (tc-wind-normal)
  (let ((trace '()))
    (define (note! x) (set! trace (cons x trace)))
    (dynamic-wind
      (lambda () (note! 'before))
      (lambda () (note! 'during))
      (lambda () (note! 'after)))
    (reverse trace)))

(define (tc-wind-escape)
  (let ((trace '()))
    (define (note! x) (set! trace (cons x trace)))
    (call/cc
      (lambda (k)
        (dynamic-wind
          (lambda () (note! 'before))
          (lambda () (k 'escaped) (note! 'unreachable))
          (lambda () (note! 'after)))))
    (note! 'resumed)
    (reverse trace)))

(define (tc-wind-error)
  (let ((trace '()))
    (define (note! x) (set! trace (cons x trace)))
    (guard (e (#t (note! 'caught)))
      (dynamic-wind
        (lambda () (note! 'before))
        (lambda () (car 1))
        (lambda () (note! 'after))))
    (reverse trace)))

(test-group "dynamic-wind"
  (test-equal "dynamic-wind result" 'during
              (dynamic-wind (lambda () #f) (lambda () 'during) (lambda () #f)))
  (test-equal "normal order" '(before during after) (tc-wind-normal))
  (test-equal "escape runs after" '(before after resumed) (tc-wind-escape))
  (test-equal "python error runs after" '(before after caught) (tc-wind-error)))

;; ---------------------------------------------------------------------------
;; Exceptions
;; ---------------------------------------------------------------------------

(test-group "exceptions"
  (test-equal "guard catches raised symbol" 'boom (guard (e (#t e)) (raise 'boom)))
  (test-equal "guard clause test"
              '(caught boom)
              (guard (e ((= e 'other) 'wrong)
                        ((= e 'boom) (list 'caught e)))
                (raise 'boom)))
  (test-equal "guard else" 'fallback (guard (e ((= e 'other) 'wrong) (else 'fallback)) (raise 'boom)))
  (test-equal "guard => clause" 'boom (guard (e ((= e 'boom) => (lambda (ignored) e))) (raise 'boom)))
  (test-equal "guard body value" 3 (guard (e (#t 'raised)) (+ 1 2)))
  (test-equal "guard error object"
              (list "bad thing" '(1 2))
              (guard (e ((error-object? e)
                         (list (error-object-message e) (error-object-irritants e))))
                (error "bad thing" 1 2)))
  (test-equal "guard catches python TypeError"
              'type-error
              (guard (e ((isinstance e TypeError) 'type-error))
                (car 1)))
  (test-assert "python exceptions are error objects"
               (guard (e (#t (error-object? e))) (car 1)))
  (test-error "guard with no matching clause re-raises"
              #t
              (guard (e ((= e 'other) 'wrong)) (raise 'boom)))
  (test-equal "nested guard re-raise reaches outer"
              '(outer boom)
              (guard (outer-e (#t (list 'outer outer-e)))
                (guard (inner-e ((= inner-e 'other) 'wrong))
                  (raise 'boom))))
  (test-equal "with-exception-handler and raise-continuable"
              43
              (with-exception-handler
                (lambda (condition) 42)
                (lambda () (+ (raise-continuable 'oops) 1))))
  (test-equal "with-exception-handler escape through call/cc"
              '(handled bad)
              (call/cc
                (lambda (k)
                  (with-exception-handler
                    (lambda (e) (k (list 'handled e)))
                    (lambda () (raise 'bad))))))
  (test-equal "with-exception-handler sees python errors"
              'saw-type-error
              (call/cc
                (lambda (k)
                  (with-exception-handler
                    (lambda (e) (k (if (isinstance e TypeError) 'saw-type-error 'other)))
                    (lambda () (car 1))))))
  (test-equal "handler runs with outer handler installed"
              '(outer inner-value)
              (call/cc
                (lambda (k)
                  (with-exception-handler
                    (lambda (e) (k (list 'outer e)))
                    (lambda ()
                      (with-exception-handler
                        (lambda (e) (raise 'inner-value))
                        (lambda () (raise 'first))))))))
  (test-error "handler returning from raise is an error"
              #t
              (with-exception-handler
                (lambda (e) 'returned)
                (lambda () (raise 'non-continuable))))
  (test-assert "error-object? false for non-errors" (not (error-object? 'sym)))
  (test-assert "file-error?"
               (guard (e (#t (file-error? e)))
                 (open "/nonexistent/ocotillo/file.txt")))
  (test-error "uncaught error" #t (raise 'uncaught))
  (test-assert "srfi-18 shares the base handler stack"
               (let ((handler (lambda (e) e)))
                 (with-exception-handler
                   handler
                   (lambda () (eq? (current-exception-handler) handler))))))

;; ---------------------------------------------------------------------------
;; Parameters
;; ---------------------------------------------------------------------------

(define tc-param (make-parameter 10))
(define tc-doubled (make-parameter 5 (lambda (x) (* x 2))))

(test-group "parameterize"
  (test-equal "initial value" 10 (tc-param))
  (test-equal "parameterize binds" 20 (parameterize ((tc-param 20)) (tc-param)))
  (test-equal "restored after exit" 10 (tc-param))
  (test-equal "escape out of parameterize"
              'out
              (call/cc (lambda (k) (parameterize ((tc-param 30)) (k 'out)))))
  (test-equal "restored after escape" 10 (tc-param))
  (test-equal "converter on initial value" 10 (tc-doubled))
  (test-equal "converter on parameterize" 6 (parameterize ((tc-doubled 3)) (tc-doubled))))

;; ---------------------------------------------------------------------------
;; Local binding
;; ---------------------------------------------------------------------------

(define (tc-make-counter)
  (let ((tc-local-count 0))
    (lambda ()
      (set! tc-local-count (+ tc-local-count 1))
      tc-local-count)))

(define tc-counter (tc-make-counter))

(define (tc-bump-formal tc-formal-value)
  (set! tc-formal-value (+ tc-formal-value 1))
  tc-formal-value)

(define (tc-internal-helper-user)
  (define (tc-hidden-helper) 7)
  (tc-hidden-helper))

(test-group "local binding"
  (test-equal "closure counter first" 1 (tc-counter))
  (test-equal "closure counter second" 2 (tc-counter))
  (test-assert "local set! does not create a global"
               (not (operator..contains (builtins..globals) 'tc-local-count)))
  (test-equal "set! on a formal" 6 (tc-bump-formal 5))
  (test-assert "formal set! does not create a global"
               (not (operator..contains (builtins..globals) 'tc-formal-value)))
  (test-equal "internal define" 7 (tc-internal-helper-user))
  (test-assert "internal define does not leak"
               (not (operator..contains (builtins..globals) 'tc-hidden-helper))))

;; ---------------------------------------------------------------------------
;; Python interop
;; ---------------------------------------------------------------------------

(define (tc-make-documented value)
  (lambda (use-value?) "Select a value." (if use-value? value "fallback")))

(define (tc-make-forwarder target)
  (lambda (x) "Forward a call." (target x)))

(test-group "interop"
  (test-equal "scheme procedure as sorted key"
              (vector 3 2 1)
              (call/kw sorted (vector 1 3 2) (key (lambda (x) (- 0 x)))))
  (test-equal "python calling a tail-recursive procedure"
              (vector 'done)
              (builtins..list (builtins..map tc-count-down (vector 50000))))
  (test-assert "procedures are callable" (callable tc-count-down))
  (test-equal "procedure metadata"
              '("tc-make-documented" "tc-make-documented" "None")
              (list (ocotillo.names..demunge (getattr tc-make-documented "__qualname__"))
                    (ocotillo.names..demunge
                     (getattr (getattr tc-make-documented "__code__") "co_name"))
                    (builtins..repr (getattr tc-make-documented "__doc__"))))
  (let ((f (tc-make-documented 1)))
    (test-equal "closure metadata"
                '("tc__make__documented.<locals>.lambda_" "lambda_" "Select a value.")
      (list (getattr f "__qualname__") (getattr (getattr f "__code__") "co_name")
            (getattr f "__doc__"))))
  (let* ((a (tc-make-documented 1)) (b (tc-make-documented 2))
         (forward-a (tc-make-forwarder a)) (forward-b (tc-make-forwarder b)))
    (test-assert "closures from the same lambda reuse code"
                 (eq? (getattr a "__code__") (getattr b "__code__")))
    (test-equal "documented closures retain their cells and constants"
                '(1 2 "fallback" "Select a value.")
                (list (a #t) (b #t) (a #f) (getattr a "__doc__")))
    (test-equal "documented trampolines retain their targets and metadata"
                '(1 2 "tc__make__forwarder.<locals>.lambda_" "lambda_" "Forward a call.")
                (list (forward-a #t) (forward-b #t)
                      (getattr forward-a "__qualname__") (getattr forward-a "__name__")
                      (getattr forward-a "__doc__")))
    (test-equal "an undocumented trampoline has no docstring" '(#t "None")
                (list (ocotillo.runtime.control_runtime..is_trampoline tc-count-down)
                      (builtins..repr (getattr tc-count-down "__doc__")))))
  (test-assert "procedure?" (procedure? tc-count-down))
  (test-equal "procedure name" "tc-count-down" (ocotillo.names..demunge (getattr tc-count-down "__name__"))))

(test-group "apply final argument"
  (test-equal "empty argument list" 0 (apply + '()))
  (test-error "a vector is not an argument list" TypeError (apply + #(1 2))))

(test-group "case recipient"
  (let ((calls 0))
    (test-equal "recipient receives the key" 5
      (case (begin (set! calls (+ calls 1)) 4)
        ((3) => (error "unselected recipient"))
        ((4) => (lambda (key) (+ key 1)))))
    (test-equal "key evaluated once" 1 calls))
  (let loop ((n 10000))
    (case n
      ((0) (test-assert "recipient call stays in tail position" #t))
      (else => (lambda (key) (loop (- key 1)))))))
