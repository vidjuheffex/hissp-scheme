;;> Futures for concurrent Scheme computation, inspired by
;;> \hyperlink["https://www.gnu.org/software/guile/manual/html_node/Futures.html"]{Guile's (ice-9 futures)}
;;> and related to
;;> \hyperlink["https://www.practical-scheme.net/gauche/man/gauche-refe/Futures.html"]{Gauche's control.future}.
;;> The Guile-style interface provides \code{future}, \code{make-future},
;;> \code{future?}, and \code{touch}; the Gauche-style names are
;;> \code{future-get} and \code{future-done?}. Ocotillo also provides
;;> \code{async}, \code{spawn}, \code{await}, \code{await-all}, and
;;> \code{future-ready?}.
;;>
;;> Unlike Guile's worker pool, Ocotillo uses an SRFI 18 thread per
;;> future. The default scheduling policy is \code{'eager}; the worker
;;> becomes runnable before the future is returned. With \code{'lazy},
;;> execution is deferred until the future is demanded by \code{await},
;;> \code{touch}, \code{future-get}, or \code{await-all}. Polling does not
;;> start a future.
;;> Both policies inherit the active parameter bindings at creation time,
;;> not from the thread that later awaits the result.
;;>
;;> \codeblock{
;;> (import (scheme base) (concurrency futures))
;;> (define eager-job (future (* 6 7)))
;;> (await eager-job) ; => 42
;;> (define lazy-job (future (* 6 7) 'lazy))
;;> (future-ready? lazy-job) ; => #f
;;> (touch lazy-job) ; => 42
;;> (future-ready? lazy-job) ; => #t
;;> }
(define-library (concurrency futures)
  (export future make-future future? touch async spawn await await-all
          future-ready? future-get future-done?)
  (import (scheme base)
          (only (scheme inexact) finite?)
          (only (srfi 18) make-thread thread-start! thread-join!
                          make-mutex mutex-lock! mutex-unlock! time?))
  (begin
    (define-record-type <future>
      (wrap-future worker lock started?)
      future?
      (worker future-worker)
      (lock future-lock)
      (started? future-started? future-started-set!))

    ;; Serialize activation, not execution or joining. Concurrent demand
    ;; for a lazy future must never start its worker twice.
    (define (ensure-started! f)
      (let ((lock (future-lock f)))
        (dynamic-wind
          (lambda () (mutex-lock! lock))
          (lambda ()
            (unless (future-started? f)
              (thread-start! (future-worker f))
              (future-started-set! f #t)))
          (lambda () (mutex-unlock! lock)))))

    ;;> Create a future from a thunk. The optional scheduling symbol is
    ;;> \code{'eager} (default) or \code{'lazy}. The latter defers execution
    ;;> until demand. This implementation requires desktop thread support.
    (define (spawn thunk . policy)
      ;; The worker returns a procedure for either outcome. Polling can then
      ;; distinguish a pending future from any Scheme value or raised object.
      (define (run)
        (guard (reason (else (lambda () (raise reason))))
          (call-with-values thunk
            (lambda results (lambda () (apply values results))))))
      (unless (procedure? thunk) (error "spawn expects a thunk" thunk))
      (when (and (pair? policy) (pair? (cdr policy)))
        (error "spawn expects at most one scheduling policy" policy))
      (let ((scheduling (if (null? policy) 'eager (car policy))))
        (unless (memq scheduling '(eager lazy))
          (error "invalid future scheduling policy" scheduling))
        (let ((f (wrap-future (make-thread run) (make-mutex) #f)))
          (when (eq? scheduling 'eager)
            (ensure-started! f))
          f)))

    ;;> Evaluate a body asynchronously and return an eager future.
    (define-syntax async
      (syntax-rules ()
        ((_ first rest ...) (spawn (lambda () first rest ...)))))

    ;;> Test whether a future has completed (successfully or exceptionally)
    ;;> without waiting. An unstarted lazy future returns #f and is not started.
    (define (future-ready? f)
      (procedure? (thread-join! (future-worker f) 0 #f)))

    ;;> Gauche-style alias of \code{future-ready?}.
    (define future-done? future-ready?)

    (define (wait-timeout value)
      (cond ((eq? value #f) #f)
            ((time? value) value)
            ((and (real? value) (finite? value) (>= value 0))
             (inexact value))
            (else (error "invalid future timeout" value))))

    ;;> Wait for a future and return its values, or raise its exception.
    ;;> Optional arguments are timeout and timeout-value. Timeout is a
    ;;> nonnegative finite real number of seconds, an absolute SRFI 18
    ;;> time object, or \code{#f} (wait indefinitely). On expiration the
    ;;> timeout-value (default \code{#f}) is returned, without cancelling
    ;;> the computation. A timed wait starts a lazy future, even with a
    ;;> zero timeout. Polling with \code{future-ready?} does not.
    ;;> Completed outcomes are retained for subsequent calls.
    (define (await f . options)
      (when (and (pair? options) (pair? (cdr options))
                 (pair? (cddr options)))
        (error "await expects at most two optional arguments" options))
      (let ((timeout (wait-timeout (if (null? options) #f (car options))))
            (fallback (if (and (pair? options) (pair? (cdr options)))
                          (cadr options)
                          #f)))
        (ensure-started! f)
        ;; Every worker outcome is wrapped in a procedure. A private #f
        ;; sentinel distinguishes timeout even if the user's fallback or
        ;; successful result is itself a procedure or #f.
        (let ((outcome (thread-join! (future-worker f) timeout #f)))
          (if outcome (outcome) fallback))))

    ;;> Evaluate one expression asynchronously and return a future.
    ;;> Accepts an optional scheduling expression, evaluated by the caller.
    (define-syntax future
      (syntax-rules ()
        ((_ expression) (spawn (lambda () expression)))
        ((_ expression scheduling) (spawn (lambda () expression) scheduling))))
    ;;> Alias of \code{spawn}; accepts a thunk and optional scheduling policy.
    (define make-future spawn)
    ;;> Alias of \code{await}, including its optional timeout arguments.
    (define touch await)
    ;;> Gauche-style alias of \code{await}.
    (define future-get await)

    ;;> Start all lazy futures in a proper list, then collect the results in
    ;;> list order. Each future must yield one value. A failed future raises
    ;;> its exception when reached; the other futures are not cancelled.
    (define (await-all tasks)
      (unless (list? tasks) (error "await-all expects a proper list"))
      (for-each (lambda (task)
                  (unless (future? task)
                    (error "await-all expects futures" task)))
                tasks)
      (for-each ensure-started! tasks)
      (let loop ((remaining tasks) (results '()))
        (if (null? remaining)
            (reverse results)
            ;; R7RS does not require an arity-mismatch error from
            ;; let-values. Validate the result count explicitly.
            (let ((returned (call-with-values
                                (lambda () (await (car remaining)))
                              list)))
              (unless (and (pair? returned) (null? (cdr returned)))
                (error "await-all expects one value per future" (car remaining)))
              (loop (cdr remaining) (cons (car returned) results))))))))
