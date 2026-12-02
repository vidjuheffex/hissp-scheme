(define-library (concurrency futures)
  (export future make-future future? touch async spawn await await-all future-ready?)
  (import (scheme base)
          (only (srfi 18) make-thread thread-start! thread-join!))
  (begin
    (define-record-type <future>
      (wrap-future worker)
      future?
      (worker future-worker))

    (define (spawn thunk)
      ;; The worker returns a procedure for either outcome. Polling can then
      ;; distinguish a pending future from any Scheme value or raised object.
      (define (run)
        (guard (reason (else (lambda () (raise reason))))
          (call-with-values thunk
            (lambda results (lambda () (apply values results))))))
      (unless (procedure? thunk) (error "spawn expects a thunk" thunk))
      (wrap-future (thread-start! (make-thread run))))

    (define-syntax async
      (syntax-rules ()
        ((_ first rest ...) (spawn (lambda () first rest ...)))))

    (define (future-ready? f)
      (procedure? (thread-join! (future-worker f) 0 #f)))

    (define (await f)
      ((thread-join! (future-worker f))))

    (define-syntax future
      (syntax-rules ()
        ((_ expression) (spawn (lambda () expression)))))
    (define make-future spawn)
    (define touch await)

    (define (await-all tasks)
      (unless (list? tasks) (error "await-all expects a proper list"))
      (map (lambda (task) (let-values (((value) (await task))) value))
           tasks))))
