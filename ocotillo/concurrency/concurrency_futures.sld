;;> Futures for concurrent Scheme computation, inspired by
;;> \hyperlink["https://www.gnu.org/software/guile/manual/html_node/Futures.html"]{Guile's (ice-9 futures)}
;;> and related to
;;> \hyperlink["https://www.practical-scheme.net/gauche/man/gauche-refe/Futures.html"]{Gauche's control.future}.
;;> The Guile-style interface provides \code{future}, \code{make-future},
;;> \code{future?}, and \code{touch}. Ocotillo adds \code{async},
;;> \code{spawn}, \code{await}, \code{await-all}, and \code{future-ready?}.
;;>
;;> Unlike Guile's worker pool, each Ocotillo future starts its own
;;> SRFI 18 thread, similar to Gauche's execution model.
(define-library (concurrency futures)
  (export future make-future future? touch async spawn await await-all future-ready?)
  (import (scheme base)
          (only (srfi 18) make-thread thread-start! thread-join!))
  (begin
    (define-record-type <future>
      (wrap-future worker)
      future?
      (worker future-worker))

    ;;> Start a future by running the thunk on a new SRFI 18 thread.
    ;;> This requires desktop thread support.
    (define (spawn thunk)
      ;; The worker returns a procedure for either outcome. Polling can then
      ;; distinguish a pending future from any Scheme value or raised object.
      (define (run)
        (guard (reason (else (lambda () (raise reason))))
          (call-with-values thunk
            (lambda results (lambda () (apply values results))))))
      (unless (procedure? thunk) (error "spawn expects a thunk" thunk))
      (wrap-future (thread-start! (make-thread run))))

    ;;> Evaluate a body asynchronously and return a future.
    (define-syntax async
      (syntax-rules ()
        ((_ first rest ...) (spawn (lambda () first rest ...)))))

    ;;> Test whether a future has completed without blocking.
    (define (future-ready? f)
      (procedure? (thread-join! (future-worker f) 0 #f)))

    ;;> Wait for a future and return its values, or raise its exception.
    (define (await f)
      ((thread-join! (future-worker f))))

    ;;> Evaluate one expression asynchronously and return a future.
    (define-syntax future
      (syntax-rules ()
        ((_ expression) (spawn (lambda () expression)))))
    ;;> Alias of \code{spawn}; accepts a thunk.
    (define make-future spawn)
    ;;> Alias of \code{await}.
    (define touch await)

    ;;> Wait for a list of futures in order; each future must yield one value.
    (define (await-all tasks)
      (unless (list? tasks) (error "await-all expects a proper list"))
      (map (lambda (task) (let-values (((value) (await task))) value))
           tasks))))
