;; R7RS-style `(scheme write)` library.

(define-library (scheme write)
  (export display write write-simple write-shared)
  (import ocotillo.lang.dot_syntax)
  (import (scheme base))
  (begin
    (define (optional-output-port maybe-port)
      (if (null? maybe-port)
        (current-output-port)
        (car maybe-port)))

    (define (display value . maybe-port)
      (.write (optional-output-port maybe-port)
              (ocotillo.runtime.printer..display_string value))
      #f)

    (define (write value . maybe-port)
      (.write (optional-output-port maybe-port)
              (ocotillo.runtime.printer..write_string value))
      #f)

    (define (write-simple value . maybe-port)
      (.write (optional-output-port maybe-port)
              (ocotillo.runtime.printer..write_simple_string value))
      #f)

    (define (write-shared value . maybe-port)
      (.write (optional-output-port maybe-port)
              (ocotillo.runtime.printer..write_shared_string value))
      #f)))
