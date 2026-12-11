;;> Central Log Exchange.
(define-library (srfi 215)
  (export send-log current-log-fields current-log-callback
          EMERGENCY ALERT CRITICAL ERROR WARNING NOTICE INFO DEBUG)
  (import (scheme base)
          (only ocotillo.runtime.printer write-string)
          (only ocotillo.runtime.srfi215_runtime make-log-parameter make-callback-parameter))
  (begin
    (define EMERGENCY 0)
    (define ALERT 1)
    (define CRITICAL 2)
    (define ERROR 3)
    (define WARNING 4)
    (define NOTICE 5)
    (define INFO 6)
    (define DEBUG 7)
    (define current-log-fields (make-log-parameter '()))
    ;;> Its default callback retains the most recent 64 messages and replays them in order when a callback is installed.
    (define current-log-callback (make-callback-parameter))

    (define (log-value value)
      (if (or (string? value) (bytevector? value)
              (exact-integer? value) (error-object? value))
          value
          (write-string value)))

    (define (send-log severity message . fields)
      (unless (and (exact-integer? severity) (<= 0 severity 7))
        (error "invalid log severity" severity))
      (unless (string? message) (error "expected log message string" message))
      (let loop ((rest (append fields (current-log-fields)))
                 (entries (list (cons 'MESSAGE message) (cons 'SEVERITY severity))))
        (cond ((null? rest) ((current-log-callback) (reverse entries)))
              ((or (not (pair? rest)) (not (pair? (cdr rest))))
               (error "expected a log field value"))
              ((not (symbol? (car rest))) (error "expected log field symbol" (car rest)))
              (else (loop (cddr rest)
                          (cons (cons (car rest) (log-value (cadr rest))) entries))))))))
