(import (scheme base)
        (scheme write)
        (scheme process-context)
        (only (srfi 18) make-thread thread-start! thread-join!))

(define p (make-parameter 'default))

;; Construct the thread inside a binding; start it outside that binding.
(define worker
  (parameterize ((p 'creation))
    (make-thread (lambda () (p)))))

(thread-start! worker)
(define delayed (thread-join! worker))

;; Also distinguish the creator's environment from the starter's.
(define other
  (parameterize ((p 'creation))
    (make-thread (lambda () (p)))))
(define different-starter
  (parameterize ((p 'start))
    (thread-start! other)
    (thread-join! other)))

;; The binding is still active during the entire operation.
(define immediate
  (parameterize ((p 'creation))
    (thread-join! (thread-start! (make-thread (lambda () (p)))))))

;; Test a standard dynamic binding specifically mentioned by SRFI 18.
(define port (open-output-string))
(define port-worker
  (parameterize ((current-output-port port))
    (make-thread (lambda () (eq? (current-output-port) port)))))
(thread-start! port-worker)
(define inherited-port (thread-join! port-worker))

(define (report label expected actual)
  (write (list label 'expected expected 'actual actual))
  (newline)
  (equal? expected actual))

(define checks
  (list (report 'delayed 'creation delayed)
        (report 'different-starter 'creation different-starter)
        (report 'immediate 'creation immediate)
        (report 'output-port #t inherited-port)
        (report 'parent-restored 'default (p))))
(exit (not (memq #f checks)))
