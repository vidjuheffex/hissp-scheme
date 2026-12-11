(import (scheme base)
        (scheme read)
        (scheme write)
        (only (scheme python) dot-syntax)
        (only (srfi 1) iota unfold)
        (only (srfi 18) current-exception-handler make-thread thread-start! thread-join! thread-sleep!)
        (srfi 64)
        (only (srfi 132) list-sort)
        (srfi 158)
        (rename (only gc collect) (collect collect-garbage))
        (rename (only threading current-thread) (current-thread python-thread))
        (only ocotillo.runtime.control_runtime ContinuationError)
        (only ocotillo.runtime.srfi158_runtime CoroutineError))

(test-begin "srfi-158")

;; A generator and a procedure that tells how often it has been called.
(define (g158-counted gen)
  (let ((calls 0))
    (values (lambda () (set! calls (+ calls 1)) (gen))
            (lambda () calls))))

(define (g158-exhausted? gen)
  (and (eof-object? (gen)) (eof-object? (gen))))

;; ---------------------------------------------------------------------------
;; Constructors
;; ---------------------------------------------------------------------------

(test-group "generator and circular-generator"
  (test-equal '() (generator->list (generator)))
  (test-equal '(1 2 3) (generator->list (generator 1 2 3)))
  (test-assert "an exhausted generator stays exhausted"
    (let ((g (generator 1)))
      (g)
      (g158-exhausted? g)))
  (test-equal '(1 2 3 1 2) (generator->list (circular-generator 1 2 3) 5))
  (test-equal '(x x x) (generator->list (circular-generator 'x) 3))
  (test-error "circular-generator needs a value" #t (circular-generator)))

(test-group "make-iota-generator"
  (test-equal '(0 1 2) (generator->list (make-iota-generator 3)))
  (test-equal '(8 9 10) (generator->list (make-iota-generator 3 8)))
  (test-equal '(8 10 12) (generator->list (make-iota-generator 3 8 2)))
  (test-equal '() (generator->list (make-iota-generator 0)))
  (test-equal '(1 3/2) (generator->list (make-iota-generator 2 1 1/2)))
  (test-equal "an inexact start makes every number inexact"
    '(0.5 1.5 2.5) (generator->list (make-iota-generator 3 0.5)))
  (test-equal "an inexact step makes every number inexact, the first too"
    '(1.0 1.5 2.0) (generator->list (make-iota-generator 3 1 0.5)))
  (test-equal "the count's exactness doesn't matter"
    '(1 2) (generator->list (make-iota-generator 2.0 1)))
  (test-equal "inexact steps don't add up their errors"
    1.0 (list-ref (generator->list (make-iota-generator 11 0 0.1)) 10))
  (test-error "the count can't be negative" #t (make-iota-generator -1))
  (test-error "the count is an integer" #t (make-iota-generator 1.5)))

(test-group "make-range-generator"
  (test-equal '(3 4 5 6) (generator->list (make-range-generator 3) 4))
  (test-equal '(3 4 5 6 7) (generator->list (make-range-generator 3 8)))
  (test-equal '(3 5 7) (generator->list (make-range-generator 3 8 2)))
  (test-equal '() (generator->list (make-range-generator 3 3)))
  (test-equal '(0 1/4 1/2 3/4) (generator->list (make-range-generator 0 1 1/4)))
  (test-equal "an inexact step makes every number inexact, the first too"
    '(0.0 0.25 0.5 0.75) (generator->list (make-range-generator 0 1 0.25)))
  (test-equal '(1.0 2.0) (generator->list (make-range-generator 1.0 3)))
  (test-equal "the end's exactness doesn't matter"
    '(0 1 2) (generator->list (make-range-generator 0 2.5)))
  (test-equal "inexact steps don't add up their errors"
    10 (length (generator->list (make-range-generator 0 1 0.1))))
  (test-assert "stays exhausted"
    (let ((g (make-range-generator 0 2)))
      (generator->list g)
      (g158-exhausted? g))))

(test-group "generators over lists, vectors, strings and bytevectors"
  (test-equal '(1 2 3 4 5) (generator->list (list->generator '(1 2 3 4 5))))
  (test-equal '() (generator->list (list->generator '())))
  (test-equal '(1 2 3 4 5) (generator->list (vector->generator '#(1 2 3 4 5))))
  (test-equal '(5 4 3 2 1) (generator->list (reverse-vector->generator '#(1 2 3 4 5))))
  (test-equal '(#\a #\b #\c #\d #\e) (generator->list (string->generator "abcde")))
  (test-equal '(#\λ #\🙂) (generator->list (string->generator (string-append "λ" "🙂"))))
  (test-equal '(10 20 30) (generator->list (bytevector->generator (bytevector 10 20 30))))
  (test-equal '(c d e) (generator->list (vector->generator '#(a b c d e) 2)))
  (test-equal '(c d) (generator->list (vector->generator '#(a b c d e) 2 4)))
  (test-equal '(e d c) (generator->list (reverse-vector->generator '#(a b c d e) 2)))
  (test-equal '(d c) (generator->list (reverse-vector->generator '#(a b c d e) 2 4)))
  (test-equal '(b a) (generator->list (reverse-vector->generator '#(a b c d e) 0 2)))
  (test-equal '() (generator->list (vector->generator '#(a b c) 3)))
  (test-equal '(#\b #\c) (generator->list (string->generator "abcde" 1 3)))
  (test-equal '(#\d #\e) (generator->list (string->generator "abcde" 3)))
  (test-equal '(20 30) (generator->list (bytevector->generator (bytevector 10 20 30) 1)))
  (test-equal '(20) (generator->list (bytevector->generator (bytevector 10 20 30) 1 2)))
  (test-equal "a generator reads its vector when it is called"
    '(2 changed)
    (let* ((v (vector 1 2 3))
           (g (vector->generator v)))
      (g)
      (vector-set! v 2 'changed)
      (generator->list g)))
  (test-equal "a generator reads its list when it is called"
    '(2 changed)
    (let* ((items (list 1 2 3))
           (g (list->generator items)))
      (g)
      (set-car! (cddr items) 'changed)
      (generator->list g)))
  (test-error "the start is within the vector" #t (vector->generator (vector 1 2) 3))
  (test-error "the end is within the vector" #t (vector->generator (vector 1 2) 0 3))
  (test-error "the start isn't after the end" #t (vector->generator (vector 1 2) 2 1))
  (test-error "the start isn't negative" #t (reverse-vector->generator (vector 1 2) -1))
  (test-error "the end is within the string" #t (string->generator "abc" 0 9))
  (test-error "the end is within the bytevector" #t (bytevector->generator (bytevector 1) 0 2)))

(define (g158-for-each-digit proc n)
  (when (> n 0)
    (let-values (((div rem) (truncate/ n 10)))
      (proc rem)
      (g158-for-each-digit proc div))))

(test-group "make-for-each-generator and make-unfold-generator"
  (test-equal '(5 4 3 2 1)
    (generator->list (make-for-each-generator g158-for-each-digit 12345)))
  (test-equal '(1 2 3) (generator->list (make-for-each-generator for-each '(1 2 3))))
  (test-equal '(1 2 3) (generator->list (make-for-each-generator vector-for-each (vector 1 2 3))))
  (test-equal '(#\a #\b #\c) (generator->list (make-for-each-generator string-for-each "abc")))
  (test-equal '() (generator->list (make-for-each-generator for-each '())))
  (test-equal '(0 2 4 6 8 10)
    (generator->list (make-unfold-generator (lambda (s) (> s 5))
                                            (lambda (s) (* s 2))
                                            (lambda (s) (+ s 1))
                                            0)))
  (test-assert "an unfold generator stays exhausted"
    (let ((g (make-unfold-generator (lambda (s) (> s 1)) (lambda (s) s) (lambda (s) (+ s 1)) 0)))
      (generator->list g)
      (g158-exhausted? g))))

;; ---------------------------------------------------------------------------
;; Coroutine generators
;; ---------------------------------------------------------------------------

(define (g158-count-from n yield)
  (let loop ((i n))
    (yield i)
    (loop (+ i 1))))

(define (g158-walk tree yield)
  (cond ((pair? tree) (g158-walk (car tree) yield) (g158-walk (cdr tree) yield))
        ((null? tree) #f)
        (else (yield tree))))

(define (g158-leaves tree)
  (make-coroutine-generator (lambda (yield) (g158-walk tree yield))))

(define g158-log '())
(define (g158-note! item) (set! g158-log (cons item g158-log)))
(define (g158-notes)
  (let ((notes (reverse g158-log)))
    (set! g158-log '())
    notes))

(test-group "make-coroutine-generator"
  (test-equal '(0 1 2)
    (generator->list
      (make-coroutine-generator
        (lambda (yield)
          (let loop ((i 0))
            (when (< i 3) (yield i) (loop (+ i 1))))))))
  (test-equal "an empty body" '() (generator->list (make-coroutine-generator (lambda (yield) 'unused))))
  (test-assert "what the body returns is ignored, and the generator stays exhausted"
    (let ((g (make-coroutine-generator (lambda (yield) (yield 1) 'returned))))
      (g)
      (g158-exhausted? g)))
  (test-equal "the body can go on for ever"
    '(5 6 7 8) (generator->list (make-coroutine-generator (lambda (yield) (g158-count-from 5 yield))) 4))
  (test-equal "yield can be called from other procedures"
    '(a b c d e) (generator->list (g158-leaves '((a (b)) () (c . d) e))))
  (test-equal "yield can be called from the procedures given to for-each and map"
    '(1 2 3 #\a #\b 10 20)
    (generator->list
      (make-coroutine-generator
        (lambda (yield)
          (for-each yield '(1 2 3))
          (string-for-each yield "ab")
          (map (lambda (x) (yield (* x 10))) '(1 2))))))
  (test-equal "the body runs only when a value is asked for"
    '(made start 1 between 2 end)
    (let ((g (make-coroutine-generator
               (lambda (yield)
                 (g158-note! 'start)
                 (yield 1)
                 (g158-note! 'between)
                 (yield 2)
                 (g158-note! 'end)))))
      (g158-note! 'made)
      (g158-note! (g))
      (g158-note! (g))
      (g)
      (g158-notes)))
  (test-equal "two generators keep their own place"
    '(0 100 1 101 2 102)
    (let ((a (make-coroutine-generator (lambda (yield) (g158-count-from 0 yield))))
          (b (make-coroutine-generator (lambda (yield) (g158-count-from 100 yield)))))
      (let* ((a0 (a)) (b0 (b)) (a1 (a)) (b1 (b)) (a2 (a)) (b2 (b)))
        (list a0 b0 a1 b1 a2 b2))))
  (test-equal "a body can read another coroutine generator"
    '((a . 0) (b . 1) (c . 2))
    (generator->list
      (make-coroutine-generator
        (lambda (yield)
          (let ((numbers (make-coroutine-generator (lambda (yield) (g158-count-from 0 yield)))))
            (generator-for-each (lambda (leaf) (yield (cons leaf (numbers))))
                                (g158-leaves '(a (b) c))))))))
  (test-equal "a body can recurse deeply"
    (* 20000 19999 1/2)
    (generator-fold + 0
      (g158-leaves (let loop ((tree '()) (i 0))
                     (if (= i 20000) tree (loop (list tree i) (+ i 1)))))))
  (test-equal "a body can loop for a long time between values"
    '(100000 200000)
    (generator->list
      (make-coroutine-generator
        (lambda (yield)
          (let loop ((i 1))
            (when (= 0 (remainder i 100000)) (yield i))
            (loop (+ i 1)))))
      2))
  (test-assert "yield can pass an end-of-file object, and the body goes on after it"
    (let* ((g (make-coroutine-generator (lambda (yield) (yield (eof-object)) (yield 'more))))
           (first (g)))
      (and (eof-object? first) (eq? 'more (g)) (g158-exhausted? g))))
  ;; A body built on re-entered continuations would leave its dynamic-wind
  ;; at each yield and enter it again at the next call.
  (test-equal "a body stays inside its dynamic-wind from one value to the next"
    '(in 1 2 out #t)
    (let ((g (make-coroutine-generator
               (lambda (yield)
                 (dynamic-wind
                   (lambda () (g158-note! 'in))
                   (lambda () (yield 1) (yield 2))
                   (lambda () (g158-note! 'out)))))))
      (g158-note! (g))
      (g158-note! (g))
      (g158-note! (eof-object? (g)))
      (g158-notes)))
  (test-error "yield takes one value" #t
    ((make-coroutine-generator (lambda (yield) (yield 1 2))))))

(test-group "errors in a coroutine generator's body"
  (test-equal "an error reaches the call that asked for the value"
    '(1 "broken" (2 3))
    (let* ((g (make-coroutine-generator (lambda (yield) (yield 1) (error "broken" 2 3))))
           (first (g)))
      (guard (e ((error-object? e) (list first (error-object-message e) (error-object-irritants e))))
        (g))))
  (test-equal "any raised object does"
    'boom
    (guard (e ((symbol? e) e))
      ((make-coroutine-generator (lambda (yield) (raise 'boom))))))
  (test-error "so does an error from Python" ZeroDivisionError
    ((make-coroutine-generator (lambda (yield) (yield (/ 1 0))))))
  (test-assert "the generator is exhausted after an error"
    (let ((g (make-coroutine-generator (lambda (yield) (raise 'boom)))))
      (guard (e (#t #f)) (g))
      (g158-exhausted? g)))
  (test-equal "a handler's value goes back into the body from raise-continuable"
    '(42 after)
    (with-exception-handler
      (lambda (condition) (if (eq? condition 'ask) 42 'unexpected))
      (lambda ()
        (generator->list
          (make-coroutine-generator
            (lambda (yield)
              (yield (raise-continuable 'ask))
              (yield 'after)))))))
  (test-equal "a handler runs before the body is left"
    '(in handler out caught)
    (begin
      (guard (e (#t (g158-note! 'caught)))
        (with-exception-handler
          (lambda (condition) (g158-note! 'handler) (raise condition))
          (lambda ()
            ((make-coroutine-generator
               (lambda (yield)
                 (dynamic-wind
                   (lambda () (g158-note! 'in))
                   (lambda () (raise 'boom))
                   (lambda () (g158-note! 'out)))))))))
      (g158-notes)))
  (test-equal "the handlers are those of the call that asked, each time"
    '(1 (second late))
    (let* ((g (make-coroutine-generator (lambda (yield) (yield 1) (raise 'late))))
           (first (guard (e (#t (list 'first e))) (g)))
           (second (guard (e (#t (list 'second e))) (g))))
      (list first second)))
  (test-equal "a body's guard holds across values"
    '(1 2 (caught oops) after)
    (generator->list
      (make-coroutine-generator
        (lambda (yield)
          (guard (e (#t (yield (list 'caught e))))
            (yield 1)
            (yield 2)
            (raise 'oops))
          (yield 'after)))))
  (test-equal "what a body's guard lets through reaches the call that asked"
    '(1 (second late))
    (let* ((g (make-coroutine-generator
                (lambda (yield)
                  (guard (e ((string? e) 'unused))
                    (yield 1)
                    (raise 'late)))))
           (first (guard (e (#t (list 'first e))) (g)))
           (second (guard (e (#t (list 'second e))) (g))))
      (list first second)))
  (test-equal "a body's handler holds across values"
    '(1 10 after)
    (generator->list
      (make-coroutine-generator
        (lambda (yield)
          (with-exception-handler
            (lambda (condition) 10)
            (lambda ()
              (yield 1)
              (yield (raise-continuable 'ask))))
          (yield 'after)))))
  (test-assert "the current exception handler is that of the call that asked"
    (let ((handler (lambda (condition) 'unused)))
      (with-exception-handler
        handler
        (lambda ()
          ((make-coroutine-generator
             (lambda (yield)
               (yield (eq? handler (current-exception-handler))))))))))
  (test-equal "a handler that returns from raise gets no second chance, the outer one does"
    '(inner outer)
    (begin
      (guard (e (#t (g158-note! 'outer)))
        (with-exception-handler
          (lambda (condition) (g158-note! 'inner))
          (lambda () ((make-coroutine-generator (lambda (yield) (raise 'boom)))))))
      (g158-notes)))
  (test-equal "an error passes through each generator on the way out"
    '(deep #t #t)
    (let* ((inner (make-coroutine-generator (lambda (yield) (raise 'deep))))
           (outer (make-coroutine-generator (lambda (yield) (yield (inner)))))
           (caught (guard (e (#t e)) (outer))))
      (list caught (g158-exhausted? inner) (g158-exhausted? outer)))))

(define g158-setting (make-parameter 'default))

(test-group "parameters in a coroutine generator's body"
  (test-equal "the body sees the bindings of the call that asked, each time"
    '(default one two default)
    (let* ((g (make-coroutine-generator
                (lambda (yield)
                  (let loop ()
                    (yield (g158-setting))
                    (loop)))))
           (a (g))
           (b (parameterize ((g158-setting 'one)) (g)))
           (c (parameterize ((g158-setting 'two)) (g)))
           (d (g)))
      (list a b c d)))
  (test-equal "the body's own bindings hold across values and stay in the body"
    '(mine default mine theirs default)
    (let* ((g (make-coroutine-generator
                (lambda (yield)
                  (parameterize ((g158-setting 'mine))
                    (yield (g158-setting))
                    (yield (g158-setting)))
                  (yield (g158-setting))
                  (yield (g158-setting)))))
           (a (g))
           (b (g158-setting))
           (c (parameterize ((g158-setting 'theirs)) (g)))
           (d (parameterize ((g158-setting 'theirs)) (g)))
           (e (g)))
      (list a b c d e)))
  (test-equal "bindings reach a body through another body"
    '(default outer mine)
    (let* ((inner (make-coroutine-generator
                    (lambda (yield)
                      (let loop ()
                        (yield (g158-setting))
                        (loop)))))
           (outer (make-coroutine-generator
                    (lambda (yield)
                      (yield (inner))
                      (yield (inner))
                      (parameterize ((g158-setting 'mine))
                        (yield (inner))))))
           (a (outer))
           (b (parameterize ((g158-setting 'outer)) (outer)))
           (c (parameterize ((g158-setting 'outer)) (outer))))
      (list a b c)))
  (test-equal "the body writes to the current output port of the call that asked"
    "one two "
    (let ((g (make-coroutine-generator
               (lambda (yield)
                 (write-string "one ")
                 (yield 1)
                 (write-string "two ")
                 (yield 2))))
          (port (open-output-string)))
      (parameterize ((current-output-port port))
        (generator->list g))
      (get-output-string port)))
  (test-equal "a parameter's converter isn't applied again"
    '(2 2)
    (let* ((doubled (make-parameter 0 (lambda (x) (* x 2))))
           (g (make-coroutine-generator
                (lambda (yield)
                  (yield (doubled))
                  (yield (doubled))))))
      (parameterize ((doubled 1))
        (generator->list g)))))

(test-group "continuations in a coroutine generator's body"
  (test-equal "the body can leave through a continuation of the call that asked"
    '(1 in out escaped #t)
    (let* ((leave #f)
           (g (make-coroutine-generator
                (lambda (yield)
                  (yield 1)
                  (dynamic-wind
                    (lambda () (g158-note! 'in))
                    (lambda () (leave 'escaped) (yield 'unreached))
                    (lambda () (g158-note! 'out))))))
           (first (g))
           (second (call/cc (lambda (k) (set! leave k) (g)))))
      (g158-note! second)
      `(,first ,@(g158-notes) ,(g158-exhausted? g))))
  (test-equal "…through another body"
    'escaped
    (call/cc
      (lambda (leave)
        (let* ((inner (make-coroutine-generator (lambda (yield) (leave 'escaped))))
               (outer (make-coroutine-generator (lambda (yield) (yield (inner))))))
          (outer)))))
  (test-equal "a continuation taken in the body works there across values"
    '(1 2 left after)
    (generator->list
      (make-coroutine-generator
        (lambda (yield)
          (yield (call/cc (lambda (k) (yield 1) (yield 2) (k 'left) 'unreached)))
          (yield 'after)))))
  (test-error "a continuation of an earlier call has expired" ContinuationError
    (let* ((leave #f)
           (g (make-coroutine-generator (lambda (yield) (yield 1) (leave 'late)))))
      (call/cc (lambda (k) (set! leave k) (g)))
      (g)))
  (test-error "a continuation taken in the body can't be used outside it" ContinuationError
    (let ((g (make-coroutine-generator
               (lambda (yield)
                 (call/cc (lambda (k) (yield k) (yield 'unreached)))))))
      ((g) 'value))))

(test-group "misuse of a coroutine generator"
  (letrec ((g (make-coroutine-generator (lambda (yield) (yield (g))))))
    (test-error "it can't be called from its own body" CoroutineError (g))
    (test-assert "…which exhausts it" (g158-exhausted? g)))
  (test-equal "the error says what was done"
    "a coroutine generator was called from within its own body"
    (letrec ((g (make-coroutine-generator (lambda (yield) (yield (g))))))
      (guard (e (#t (error-object-message e))) (g))))
  (test-error "…or from a body its own is waiting for" CoroutineError
    (letrec* ((outer (make-coroutine-generator (lambda (yield) (yield (inner)))))
              (inner (make-coroutine-generator (lambda (yield) (yield (outer))))))
      (outer)))
  (let* ((kept #f)
         (g (make-coroutine-generator (lambda (yield) (set! kept yield) (yield 1) (yield 2)))))
    (g)
    (test-error "yield can't be called from outside the body" CoroutineError (kept 'outside))
    (test-equal "…and the generator is as it was" 2 (g))
    (g)
    (test-error "…or after the body has returned" CoroutineError (kept 'late)))
  (test-error "yield can't be called from another generator's body" CoroutineError
    (generator->list
      (make-coroutine-generator
        (lambda (yield)
          (generator->list (make-coroutine-generator (lambda (inner-yield) (yield 'wrong)))))))))

;; Reads two values and lets go of the generator, whose body is then
;; suspended. The body calls `started` first.
(define (g158-start-and-drop! started)
  (let ((g (make-coroutine-generator
             (lambda (yield)
               (started)
               (dynamic-wind
                 (lambda () (g158-note! 'in))
                 (lambda () (g158-count-from 0 yield))
                 (lambda () (g158-note! (list 'out (g158-setting)))))))))
    (parameterize ((g158-setting 'of-the-last-call))
      (generator->list g 2))))

;; Reads one value of a generator whose body is in a `dynamic-wind`, and
;; lets go of it. The exit of the `dynamic-wind` calls `exit` with the
;; body's `yield`.
(define (g158-read-one-and-drop! exit)
  (let ((g (make-coroutine-generator
             (lambda (yield)
               (dynamic-wind
                 (lambda () #f)
                 (lambda () (yield 1) (yield 2))
                 (lambda () (exit yield)))))))
    (g)
    #t))

;; A browser's Python can't start a thread. A body has a stack of its own
;; there, on the thread of its caller.
(cond-expand
  ((not emscripten)
   (define (g158-eventually? condition)
     (let loop ((tries 300))
       (cond ((condition) #t)
             ((= tries 0) #f)
             (else (thread-sleep! 0.01) (loop (- tries 1))))))

   (test-group "a coroutine generator that is dropped part way"
     (let ((thread #f))
       (g158-start-and-drop! (lambda () (set! thread (python-thread))))
       (collect-garbage)
       (test-assert "its thread ends" (g158-eventually? (lambda () (not (.is_alive thread)))))
       (test-equal "…after the body has left its dynamic-wind, in no call's environment"
         '(in (out default)) (g158-notes))))

   (test-group "a coroutine generator and threads"
     (test-equal "it can be made on one thread and read on another"
       '(a b c)
       (let ((g (g158-leaves '(a b c))))
         (thread-join! (thread-start! (make-thread (lambda () (generator->list g)))))))
     (test-equal "it can be read from a thread, then from another"
       '(a (b c))
       (let* ((g (g158-leaves '(a b c)))
              (first (thread-join! (thread-start! (make-thread g)))))
         (list first (generator->list g))))
     (test-equal "two threads reading it at once each get values of their own"
       (iota 1000)
       (let* ((g (make-coroutine-generator (lambda (yield) (g158-count-from 0 yield))))
              (read (lambda () (generator->list g 500)))
              (one (thread-start! (make-thread read)))
              (two (thread-start! (make-thread read))))
         (list-sort < (append (thread-join! one) (thread-join! two)))))))
  (else
   (test-group "a coroutine generator that is dropped part way"
     (g158-start-and-drop! (lambda () #f))
     (collect-garbage)
     (test-equal "its body stays where it is while no coroutine generator is called"
       '(in) (g158-notes))
     (test-equal "…and leaves its dynamic-wind, in no call's environment, before the next one starts"
       '((out default) started 1)
       (begin
         (parameterize ((g158-setting 'of-another-call))
           (g158-note!
             ((make-coroutine-generator (lambda (yield) (g158-note! 'started) (yield 1))))))
         (g158-notes)))
     (test-equal "one that is dropped in a body does the same, before that body goes on"
       '(dropped out resumed)
       (let ((outer (make-coroutine-generator
                      (lambda (yield)
                        (g158-read-one-and-drop! (lambda (yield) (g158-note! 'out)))
                        (collect-garbage)
                        (g158-note! 'dropped)
                        (yield 1)
                        (g158-note! 'resumed)))))
         (generator->list outer)
         (g158-notes)))
     (test-equal "a body that unwinds can call a coroutine generator"
       '((out a b))
       (begin
         (g158-read-one-and-drop!
           (lambda (yield) (g158-note! (cons 'out (generator->list (g158-leaves '(a b)))))))
         (collect-garbage)
         ((make-coroutine-generator (lambda (yield) (yield 1))))
         (g158-notes)))
     (test-equal "…and can't yield"
       '(out)
       (begin
         (g158-read-one-and-drop!
           (lambda (yield) (g158-note! 'out) (yield 3) (g158-note! 'unreached)))
         (collect-garbage)
         ((make-coroutine-generator (lambda (yield) (yield 1))))
         (g158-notes))))))

;; ---------------------------------------------------------------------------
;; Operations
;; ---------------------------------------------------------------------------

(test-group "gcons*, gappend and gflatten"
  (test-equal '(a b 0 1) (generator->list (gcons* 'a 'b (make-range-generator 0 2))))
  (test-equal '(1 2) (generator->list (gcons* (generator 1 2))))
  (test-error "gcons* needs a generator" #t (gcons*))
  (test-equal '(0 1 2 0 1)
    (generator->list (gappend (make-range-generator 0 3) (make-range-generator 0 2))))
  (test-equal '() (generator->list (gappend)))
  (test-equal '(1 2 3)
    (generator->list (gappend (generator) (generator 1) (generator) (generator 2 3) (generator))))
  (test-assert "gappend stays exhausted"
    (let ((g (gappend (generator 1) (generator 2))))
      (generator->list g)
      (g158-exhausted? g)))
  (test-equal '(1 2 3 a b c) (generator->list (gflatten (generator '(1 2 3) '(a b c)))))
  (test-equal '(1 2) (generator->list (gflatten (generator '() '(1) '() '() '(2) '()))))
  (test-equal '() (generator->list (gflatten (generator)))))

(test-group "ggroup"
  (test-equal '((1 2 3) (4 5 6) (7 8))
    (generator->list (ggroup (generator 1 2 3 4 5 6 7 8) 3)))
  (test-equal '((1 2 3) (4 5 6) (7 8 0))
    (generator->list (ggroup (generator 1 2 3 4 5 6 7 8) 3 0)))
  (test-equal '((1 2) (3 4)) (generator->list (ggroup (generator 1 2 3 4) 2)))
  (test-equal "no group of padding alone"
    '((1 2) (3 4)) (generator->list (ggroup (generator 1 2 3 4) 2 'pad)))
  (test-equal '() (generator->list (ggroup (generator) 2 'pad)))
  (test-equal '((1) (2)) (generator->list (ggroup (generator 1 2) 1)))
  (test-assert "stays exhausted"
    (let ((g (ggroup (generator 1 2 3) 2)))
      (generator->list g)
      (g158-exhausted? g)))
  (test-error "a group has at least one item" #t (ggroup (generator 1) 0)))

(test-group "gmerge"
  (test-equal '(1 2 3) (generator->list (gmerge < (generator 1 2 3))))
  (test-assert "one generator is returned as it is"
    (let ((g (generator 1)))
      (eq? g (gmerge < g))))
  (test-equal '(1 2 3 4 5 6) (generator->list (gmerge < (generator 1 2 3) (generator 4 5 6))))
  (test-equal '(1 2 3 4 4 5 6)
    (generator->list (gmerge < (generator 1 2 4 6) (generator) (generator 3 4 5))))
  (test-equal '(1 2 3 4 5 6 7 8 9 10 11 12 13 14 15)
    (generator->list (gmerge <
                             (generator 1 10 11)
                             (generator 2 9 12)
                             (generator 3 8 13)
                             (generator 4 7 14)
                             (generator 5 6 15))))
  (test-equal "of equal items the leftmost generator's come first"
    '((1 a) (1 e) (1 b) (1 c) (1 d))
    (generator->list (gmerge (lambda (x y) (< (car x) (car y)))
                             (generator '(1 a) '(1 e))
                             (generator '(1 b))
                             (generator '(1 c) '(1 d)))))
  (test-equal "generators that never end"
    '(0 1 2 3 4 5)
    (generator->list (gmerge < (make-range-generator 0 +inf.0 2) (make-range-generator 1 +inf.0 2)) 6))
  (test-equal "nothing is read before the first call"
    0
    (let-values (((g calls) (g158-counted (generator 1 2))))
      (gmerge < g (generator 3))
      (calls)))
  (test-assert "stays exhausted"
    (let ((g (gmerge < (generator 1) (generator 2))))
      (generator->list g)
      (g158-exhausted? g))))

(test-group "gmap and gcombine"
  (test-equal '(0 -1 -2) (generator->list (gmap - (make-range-generator 0 3))))
  (test-equal '((1 . 4) (2 . 5)) (generator->list (gmap cons (generator 1 2 3) (generator 4 5))))
  (test-equal '(54 140 264)
    (generator->list (gmap * (generator 1 2 3 4 5) (generator 6 7 8) (generator 9 10 11 12 13))))
  (test-equal "an exhausted gmap reads nothing more"
    '(#t 0)
    (let-values (((long calls) (g158-counted (make-range-generator 0))))
      (let ((g (gmap + long (generator 10 20))))
        (generator->list g)
        (let ((before (calls)))
          (list (g158-exhausted? g) (- (calls) before))))))
  (test-equal '(15 22 31)
    (generator->list
      (gcombine (lambda args (values (apply + args) (apply + args)))
                10
                (generator 1 2 3)
                (generator 4 5 6 7))))
  (test-equal '(1 3 6 10)
    (generator->list
      (gcombine (lambda (item sum) (values (+ item sum) (+ item sum))) 0 (generator 1 2 3 4))))
  (test-assert "gcombine stays exhausted"
    (let ((g (gcombine (lambda (a b seed) (values a seed)) 0 (generator 1 2 3) (generator 1))))
      (generator->list g)
      (g158-exhausted? g))))

(test-group "gfilter, gremove and gstate-filter"
  (test-equal '(1 3 5 7 9) (generator->list (gfilter odd? (make-range-generator 1 11))))
  (test-equal '(2 4 6 8 10) (generator->list (gremove odd? (make-range-generator 1 11))))
  (test-equal '() (generator->list (gfilter odd? (generator 2 4))))
  (test-equal "a long run of rejected items"
    100000 ((gfilter (lambda (x) (= x 100000)) (make-range-generator 0))))
  (test-equal '(a c e g i)
    (generator->list
      (gstate-filter (lambda (item state) (values (even? state) (+ 1 state)))
                     0
                     (generator 'a 'b 'c 'd 'e 'f 'g 'h 'i 'j)))))

(test-group "gtake and gdrop"
  (let ((g (make-range-generator 1 5)))
    (test-equal '(1 2 3) (generator->list (gtake g 3)))
    (test-equal "gtake reads no more than it gives" '(4) (generator->list g)))
  (test-equal '(1 2) (generator->list (gtake (make-range-generator 1 3) 3)))
  (test-equal '(1 2 0) (generator->list (gtake (make-range-generator 1 3) 3 0)))
  (test-equal '(pad pad) (generator->list (gtake (generator) 2 'pad)))
  (test-equal "taking nothing reads nothing"
    '(() 0)
    (let-values (((g calls) (g158-counted (generator 1 2))))
      (list (generator->list (gtake g 0)) (calls))))
  (test-assert "gtake stays exhausted"
    (let ((g (gtake (make-range-generator 0) 2)))
      (generator->list g)
      (g158-exhausted? g)))
  (test-error "gtake's count can't be negative" #t (gtake (generator) -1))
  (test-equal '(3 4) (generator->list (gdrop (make-range-generator 1 5) 2)))
  (test-equal '() (generator->list (gdrop (make-range-generator 1 5) 9)))
  (test-equal '(1 2) (generator->list (gdrop (generator 1 2) 0)))
  (test-equal "gdrop reads nothing before the first call"
    0
    (let-values (((g calls) (g158-counted (generator 1 2 3))))
      (gdrop g 2)
      (calls)))
  (test-error "gdrop's count can't be negative" #t (gdrop (generator) -1)))

(test-group "gtake-while and gdrop-while"
  (test-equal '(1 2) (generator->list (gtake-while (lambda (x) (< x 3)) (make-range-generator 1 5))))
  (test-equal '() (generator->list (gtake-while odd? (generator 2 3))))
  (test-assert "gtake-while stays exhausted after an item fails"
    (let ((g (gtake-while odd? (generator 1 2 3))))
      (generator->list g)
      (g158-exhausted? g)))
  (test-equal '(3 4) (generator->list (gdrop-while (lambda (x) (< x 3)) (make-range-generator 1 5))))
  (test-equal '() (generator->list (gdrop-while (lambda args #t) (generator 1 2 3))))
  (test-equal "gdrop-while only drops from the front"
    '(4 5 6) (generator->list (gdrop-while odd? (generator 1 3 4 5 6)))))

(test-group "gdelete and gdelete-neighbor-dups"
  (test-equal '(1 2 4 5 6 7) (generator->list (gdelete 3 (generator 1 2 3 4 5 3 6 7))))
  (test-equal '(0.0 1.0 0 2) (generator->list (gdelete 1 (generator 0.0 1.0 0 1 2))))
  (test-equal '(0.0 0 2) (generator->list (gdelete 1 (generator 0.0 1.0 0 1 2) =)))
  (test-equal "the item is the predicate's first argument"
    '(1 2 3) (generator->list (gdelete 3 (generator 1 2 3 4 5) <)))
  (test-equal '(a b c a d c)
    (generator->list (gdelete-neighbor-dups (list->generator '(a a b c a a a d c)))))
  (test-equal '(1 2 3) (generator->list (gdelete-neighbor-dups (generator 1 1 2 3 3 3) =)))
  (test-equal '(1) (generator->list (gdelete-neighbor-dups (generator 1 2 3) (lambda args #t))))
  (test-equal '() (generator->list (gdelete-neighbor-dups (generator))))
  (test-equal "the earlier item is the predicate's first argument"
    '(2 1) (generator->list (gdelete-neighbor-dups (generator 2 1 3) <)))
  (test-equal "an item that is false is compared like any other"
    '(#f 1 #f) (generator->list (gdelete-neighbor-dups (generator #f #f 1 #f)))))

(test-group "gindex and gselect"
  (test-equal '(a c e)
    (generator->list (gindex (list->generator '(a b c d e f)) (list->generator '(0 2 4)))))
  (test-equal '(b) (generator->list (gindex (generator 'a 'b 'c) (generator 1))))
  (test-equal "the values can run out" '(a) (generator->list (gindex (generator 'a 'b) (generator 0 5))))
  (test-error "the indices increase" #t
    (generator->list (gindex (generator 'a 'b 'c) (generator 1 1))))
  (test-assert "stays exhausted"
    (let ((g (gindex (generator 'a 'b 'c) (generator 0))))
      (generator->list g)
      (g158-exhausted? g)))
  (test-equal '(a d e)
    (generator->list (gselect (list->generator '(a b c d e f))
                              (list->generator '(#t #f #f #t #t #f)))))
  (test-equal "the truths can run out" '(a) (generator->list (gselect (generator 'a 'b 'c) (generator #t #f))))
  (test-equal "the values can run out" '(b) (generator->list (gselect (generator 'a 'b) (generator #f #t #t)))))

;; ---------------------------------------------------------------------------
;; Consumers
;; ---------------------------------------------------------------------------

(test-group "generator->list and its kin"
  (test-equal '(1 2 3) (generator->list (generator 1 2 3 4 5) 3))
  (test-equal '(1 2) (generator->list (generator 1 2) 3))
  (let ((g (generator 1 2 3)))
    (test-equal '() (generator->list g 0))
    (test-equal '(1 2) (generator->list g 2))
    (test-equal "the count is all that is read" '(3) (generator->list g)))
  (test-error "the count can't be negative" #t (generator->list (generator) -1))
  (test-equal '(5 4 3 2 1) (generator->reverse-list (generator 1 2 3 4 5)))
  (test-equal '(2 1) (generator->reverse-list (generator 1 2 3 4 5) 2))
  (test-equal '#(1 2 3 4 5) (generator->vector (generator 1 2 3 4 5)))
  (test-equal '#(1 2 3) (generator->vector (generator 1 2 3 4 5) 3))
  (test-equal '#() (generator->vector (generator)))
  (test-equal "abc" (generator->string (generator #\a #\b #\c)))
  (test-equal "ab" (generator->string (generator #\a #\b #\c) 2))
  (test-equal "" (generator->string (generator)))
  (test-error "a string is made of characters" #t (generator->string (generator #\a 1)))
  (test-equal "a long generator"
    100000 (length (generator->list (make-range-generator 0 100000)))))

(test-group "generator->vector!"
  (test-equal '(3 #(0 0 1 2 4))
    (let* ((v (make-vector 5 0))
           (count (generator->vector! v 2 (generator 1 2 4))))
      (list count v)))
  (test-equal "a generator that never ends fills the vector"
    '(2 #(0 0 0 x x))
    (let* ((v (make-vector 5 0))
           (count (generator->vector! v 3 (circular-generator 'x))))
      (list count v)))
  (test-equal "what doesn't fit isn't read"
    '(3)
    (let ((g (generator 1 2 3)))
      (generator->vector! (make-vector 2 0) 0 g)
      (generator->list g)))
  (test-equal 0 (generator->vector! (make-vector 2 0) 2 (generator 1)))
  (test-error "the start is within the vector" #t (generator->vector! (make-vector 2 0) 3 (generator 1))))

(test-group "generator-fold, generator-for-each and generator-map->list"
  (test-equal '(e d c b a . z)
    (parameterize ((current-input-port (open-input-string "a b c d e")))
      (generator-fold cons 'z read)))
  (test-equal 6 (generator-fold + 0 (generator 1 2 3) (generator 1 2)))
  (test-equal 'seed (generator-fold + 'seed (generator)))
  (test-equal 6
    (let ((n 0))
      (generator-for-each (lambda values (set! n (apply + values)))
                          (generator 1) (generator 2) (generator 3))
      n))
  (test-equal '(3 2 1)
    (let ((seen '()))
      (generator-for-each (lambda (x) (set! seen (cons x seen))) (generator 1 2 3))
      seen))
  (test-equal '(-1 -2) (generator-map->list - (generator 1 2)))
  (test-equal '(6 15)
    (generator-map->list (lambda values (apply + values))
                         (generator 1 4) (generator 2 5) (generator 3 6)))
  (test-equal '() (generator-map->list + (generator 1) (generator))))

(test-group "generator-find, generator-count, generator-any and generator-every"
  (let ((g (make-range-generator 1 5)))
    (test-equal 3 (generator-find (lambda (x) (> x 2)) g))
    (test-equal "the rest isn't read" '(4) (generator->list g)))
  (test-equal #f (generator-find (lambda (x) (> x 10)) (make-range-generator 1 5)))
  (test-equal 2 (generator-count odd? (make-range-generator 1 5)))
  (test-equal 0 (generator-count odd? (generator)))
  (let ((g (make-range-generator 2 5)))
    (test-equal #t (generator-any odd? g))
    (test-equal '(4) (generator->list g)))
  (test-equal 3 (generator-any (lambda (x) (and (odd? x) x)) (make-range-generator 2 5)))
  (test-equal #f (generator-any odd? (generator 2 4)))
  (test-equal #f (generator-any odd? (generator)))
  (let ((g (make-range-generator 2 5)))
    (test-equal #f (generator-every odd? g))
    (test-equal '(3 4) (generator->list g)))
  (test-equal 4 (generator-every (lambda (x) (and (> x 1) x)) (make-range-generator 2 5)))
  (test-equal #t (generator-every odd? (generator))))

(test-group "generator-unfold"
  (test-equal '(#\a #\b #\c)
    (generator-unfold (make-for-each-generator string-for-each "abc") unfold))
  (test-equal "the other arguments go to unfold"
    '(1 2 end)
    (generator-unfold (generator 1 2) unfold (lambda (seed) '(end)))))

;; ---------------------------------------------------------------------------
;; Accumulators
;; ---------------------------------------------------------------------------

(define (g158-accumulate accumulator . items)
  (for-each accumulator items)
  (accumulator (eof-object)))

(test-group "accumulators"
  (test-equal -8 (g158-accumulate (make-accumulator * 1 -) 1 2 4))
  (test-equal "kons takes the item, then the state"
    '(c b a) (g158-accumulate (make-accumulator cons '() (lambda (state) state)) 'a 'b 'c))
  (test-equal "the finalizer is called for each end-of-file object"
    '(3 3 2)
    (let* ((calls 0)
           (a (make-accumulator + 0 (lambda (sum) (set! calls (+ calls 1)) sum))))
      (a 1)
      (a 2)
      (let* ((first (a (eof-object)))
             (second (a (eof-object))))
        (list first second calls))))
  (test-error "make-accumulator rejects values after end-of-file" #t
    (let ((a (make-accumulator + 0 identity)))
      (a (eof-object))
      (a 1)))
  (test-error "a built-in accumulator rejects values after end-of-file" #t
    (let ((a (list-accumulator)))
      (a (eof-object))
      (a 'late)))
  (test-equal "built-in accumulators allow repeated end-of-file"
    '(0 0)
    (let ((a (count-accumulator)))
      (list (a (eof-object)) (a (eof-object)))))
  (test-equal 3 (g158-accumulate (count-accumulator) 1 2 4))
  (test-equal 0 (g158-accumulate (count-accumulator)))
  (test-equal '(1 2 4) (g158-accumulate (list-accumulator) 1 2 4))
  (test-equal '() (g158-accumulate (list-accumulator)))
  (test-equal '(4 2 1) (g158-accumulate (reverse-list-accumulator) 1 2 4))
  (test-equal '#(1 2 4) (g158-accumulate (vector-accumulator) 1 2 4))
  (test-equal '#() (g158-accumulate (vector-accumulator)))
  (test-equal '#(4 2 1) (g158-accumulate (reverse-vector-accumulator) 1 2 4))
  (test-equal '#(0 0 1 2 4) (g158-accumulate (vector-accumulator! (vector 0 0 0 0 0) 2) 1 2 4))
  (test-assert "vector-accumulator! returns its vector"
    (let ((v (vector 0 0)))
      (eq? v (g158-accumulate (vector-accumulator! v 0) 1))))
  (test-error "vector-accumulator! rejects values after end-of-file" #t
    (let ((a (vector-accumulator! (vector 0 0) 0)))
      (a (eof-object))
      (a 1)))
  (test-equal "vector-accumulator! allows repeated end-of-file"
    '#(0 0)
    (let ((a (vector-accumulator! (vector 0 0) 0)))
      (a (eof-object))
      (a (eof-object))))
  (test-error "vector-accumulator! can't hold more than its vector" #t
    (g158-accumulate (vector-accumulator! (vector 0 0) 1) 1 2))
  (test-error "vector-accumulator! starts within its vector" #t (vector-accumulator! (vector 0 0) 3))
  (test-equal "abc" (g158-accumulate (string-accumulator) #\a #\b #\c))
  (test-equal "" (g158-accumulate (string-accumulator)))
  (test-error "a string is made of characters" #t (g158-accumulate (string-accumulator) 1))
  (test-equal (bytevector 1 2 4) (g158-accumulate (bytevector-accumulator) 1 2 4))
  (test-equal (bytevector) (g158-accumulate (bytevector-accumulator)))
  (test-error "a bytevector is made of bytes" #t (g158-accumulate (bytevector-accumulator) 256))
  (test-equal (bytevector 0 0 1 2 4)
    (g158-accumulate (bytevector-accumulator! (bytevector 0 0 0 0 0) 2) 1 2 4))
  (test-error "bytevector-accumulator! can't hold more than its bytevector" #t
    (g158-accumulate (bytevector-accumulator! (bytevector 0 0) 1) 1 2))
  (test-error "bytevector-accumulator! rejects values after end-of-file" #t
    (let ((a (bytevector-accumulator! (bytevector 0 0) 0)))
      (a (eof-object))
      (a 1)))
  (test-equal "bytevector-accumulator! allows repeated end-of-file"
    (bytevector 0 0)
    (let ((a (bytevector-accumulator! (bytevector 0 0) 0)))
      (a (eof-object))
      (a (eof-object))))
  (test-equal 7 (g158-accumulate (sum-accumulator) 1 2 4))
  (test-equal 0 (g158-accumulate (sum-accumulator)))
  (test-equal 8 (g158-accumulate (product-accumulator) 1 2 4))
  (test-equal 1 (g158-accumulate (product-accumulator)))
  (test-equal "an end-of-file object gives the same result again"
    '((1 2) (1 2))
    (let ((a (list-accumulator)))
      (a 1)
      (a 2)
      (let* ((first (a (eof-object)))
             (second (a (eof-object))))
        (list first second))))
  (test-equal "a generator's values go into an accumulator"
    "abc"
    (let ((a (string-accumulator)))
      (generator-for-each a (string->generator "abc"))
      (a (eof-object)))))

(test-end "srfi-158")
