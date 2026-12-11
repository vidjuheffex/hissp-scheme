(import (scheme base)
        (srfi 18)
        (srfi 64))

(test-begin "srfi-18")
(test-assert "current-thread is thread"
             (thread? (current-thread)))

(define worker
  (make-thread
    (lambda ()
      (+ 20 22))
    "worker"))

(test-assert "make-thread"
             (thread? worker))
(test-equal "thread-name" "worker" (thread-name worker))

(thread-specific-set! worker "specific-value")
(test-equal "thread-specific" "specific-value" (thread-specific worker))

(thread-start! worker)
(test-equal "thread-join!" 42 (thread-join! worker))

(define sleeper
  (thread-start!
    (make-thread
      (lambda ()
        (thread-sleep! 0.05)
        "awake"))))
(test-equal "thread-join! timeout value"
            "timeout"
            (thread-join! sleeper 0 "timeout"))
(test-equal "thread-sleep! and join"
            "awake"
            (thread-join! sleeper))

(define uncaught-thread
  (thread-start!
    (make-thread
      (lambda ()
        (raise "boom")))))
(define uncaught
  (guard (error (#t error))
    (thread-join! uncaught-thread)))
(test-assert "uncaught-exception?"
             (uncaught-exception? uncaught))
(test-equal "uncaught-exception-reason"
            "boom"
            (uncaught-exception-reason uncaught))

(test-equal "with-exception-handler"
            "handled"
            (with-exception-handler
              (lambda (obj)
                (if #t "handled" "unreachable"))
              (lambda ()
                (raise "ignored"))))

(define timeout-thread
  (thread-start!
    (make-thread
      (lambda ()
        (thread-sleep! 0.05)))))
(define timeout-error
  (guard (error (#t error))
    (thread-join! timeout-thread 0)))
(test-assert "join-timeout-exception?"
             (join-timeout-exception? timeout-error))
(thread-join! timeout-thread)

(define mutex (make-mutex "mutex"))
(test-assert "mutex?" (mutex? mutex))
(test-equal "mutex-name" "mutex" (mutex-name mutex))
(mutex-specific-set! mutex "mutex-specific")
(test-equal "mutex-specific" "mutex-specific" (mutex-specific mutex))
(test-assert "mutex-lock!" (mutex-lock! mutex))
(test-equal "mutex-state owned" (current-thread) (mutex-state mutex))
(test-equal "mutex-lock! timeout" #f (mutex-lock! mutex 0 #f))
(test-assert "mutex-unlock!" (mutex-unlock! mutex))
(test-equal "mutex-state unlocked" 'not-abandoned (mutex-state mutex))

(define condition-variable
  (make-condition-variable "condition-variable"))
(test-assert "condition-variable?"
             (condition-variable? condition-variable))
(test-equal "condition-variable-name"
            "condition-variable"
            (condition-variable-name condition-variable))
(condition-variable-specific-set! condition-variable "cv-specific")
(test-equal "condition-variable-specific"
            "cv-specific"
            (condition-variable-specific condition-variable))
(condition-variable-signal! condition-variable)
(condition-variable-broadcast! condition-variable)

(define now (current-time))
(test-assert "time?" (time? now))
(test-assert "time->seconds"
             (> (time->seconds now) 0))
(test-assert "seconds->time"
             (time? (seconds->time (+ 0.001 (time->seconds now)))))

(define new-thread
  (make-thread
    (lambda ()
      "never-started")))
(thread-terminate! new-thread)
(define terminated-error
  (guard (error (#t error))
    (thread-join! new-thread)))
(test-assert "terminated-thread-exception?"
             (terminated-thread-exception? terminated-error))

(thread-yield!)
(test-end "srfi-18")

;; Independent tile checksums exercise compiled arithmetic and tail calls.
(define (tile-checksum seed cells)
  (let loop ((left cells) (value seed))
    (if (= left 0)
        value
        (loop (- left 1) (modulo (+ (* value 1664525) 1013904223) 4294967296)))))

(define (sequential-tiles cells)
  (list (tile-checksum 17 cells) (tile-checksum 31 cells)))

(define (concurrent-tiles cells)
  (let* ((a (thread-start! (make-thread (lambda () (tile-checksum 17 cells)))))
         (b (thread-start! (make-thread (lambda () (tile-checksum 31 cells))))))
    (list (thread-join! a) (thread-join! b))))

(test-equal "independent SRFI 18 tile workers"
            (sequential-tiles 4096)
            (concurrent-tiles 4096))

(test-group "SRFI 18 parameter inheritance"
  (let* ((p (make-parameter 'default))
         (q (make-parameter 'other))
         (worker (parameterize ((p 'outer) (q 'captured))
                   (parameterize ((p 'creation))
                     (make-thread
                       (lambda ()
                         (list (p) (q)
                               (parameterize ((p 'local)) (p))
                               (p))))))))
    (test-equal "creator's bindings restored" 'default (p))
    (parameterize ((p 'starter) (q 'changed))
      (thread-start! worker)
      (test-equal "thread inherits creation-time bindings"
        '(creation captured local creation) (thread-join! worker))
      (test-equal "worker does not alter starter bindings" 'starter (p))
      (test-equal "worker does not alter other bindings" 'changed (q))))
  (let* ((p (make-parameter 'default))
         (worker (parameterize ((p 'captured))
                   (make-thread
                     (lambda ()
                       (thread-join! (thread-start! (make-thread p))))))))
    (thread-start! worker)
    (test-equal "nested threads inherit inherited parameters" 'captured (thread-join! worker)))
  (let* ((conversions (vector 0))
         (p (make-parameter 1
               (lambda (v)
                 (vector-set! conversions 0 (+ 1 (vector-ref conversions 0)))
                 (+ v 1))))
         (worker (parameterize ((p 10)) (make-thread p))))
    (thread-start! worker)
    (test-equal "inherited value is already converted" 11 (thread-join! worker))
    (test-equal "converter is not rerun in worker" 2 (vector-ref conversions 0))))

(test-group "SRFI 18 exception-handler isolation"
  (let* ((reason (list 'worker-failure))
         (creator-calls (vector 0))
         (starter-calls (vector 0))
         (worker
           (with-exception-handler
             (lambda (obj)
               (vector-set! creator-calls 0 (+ 1 (vector-ref creator-calls 0)))
               'creator-handled)
             (lambda ()
               (make-thread (lambda () (raise reason)))))))
    (with-exception-handler
      (lambda (obj)
        (vector-set! starter-calls 0 (+ 1 (vector-ref starter-calls 0)))
        'starter-handled)
      (lambda () (thread-start! worker)))
    (let ((outcome (guard (e (else e))
                     (thread-join! worker 5 'timeout))))
      (test-assert "unhandled worker exception reaches joiner"
        (uncaught-exception? outcome))
      (test-eq "joiner receives original raised object" reason
        (and (uncaught-exception? outcome)
             (uncaught-exception-reason outcome))))
    (test-equal "creator handler is not inherited" 0 (vector-ref creator-calls 0))
    (test-equal "starter handler is not inherited" 0 (vector-ref starter-calls 0)))

  (let* ((reason (list 'guarded-worker-failure))
         (worker (guard (e (else 'unexpected))
                   (make-thread (lambda () (raise reason))))))
    (thread-start! worker)
    (let ((outcome (guard (e (else e))
                     (thread-join! worker 5 'timeout))))
      (test-assert "worker does not inherit creator's guard"
        (uncaught-exception? outcome))
      (test-eq "creator guard cannot replace worker's exception reason" reason
        (and (uncaught-exception? outcome)
             (uncaught-exception-reason outcome)))))

  (let* ((reason (list 'initial-handler-failure))
         (worker
           (with-exception-handler
             (lambda (obj) 'creator-handled)
             (lambda ()
               (make-thread
                 (lambda () ((current-exception-handler) reason)))))))
    (thread-start! worker)
    (let ((outcome (guard (e (else e))
                     (thread-join! worker 5 'timeout))))
      (test-assert "current-exception-handler is the worker's initial handler"
        (uncaught-exception? outcome))
      (test-eq "direct initial handler call preserves original reason" reason
        (and (uncaught-exception? outcome)
             (uncaught-exception-reason outcome)))))

  (let ((worker
          (thread-start!
            (make-thread
              (lambda ()
                (with-exception-handler
                  (lambda (obj) (list 'worker-handled obj))
                  (lambda () (raise 'local-failure))))))))
    (test-equal "worker's locally installed handler still works"
      '(worker-handled local-failure)
      (thread-join! worker 5 'timeout)))

  (test-eq "creating a thread leaves the creator's own handler installed"
    'creator-handled
    (with-exception-handler
      (lambda (obj) 'creator-handled)
      (lambda ()
        (let ((worker (thread-start! (make-thread (lambda () 'ok)))))
          (thread-join! worker 5 'timeout)
          (raise 'parent-failure))))))
