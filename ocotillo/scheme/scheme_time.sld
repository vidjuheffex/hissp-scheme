(define-library (scheme time)
  (export current-second current-jiffy jiffies-per-second)
  (import ocotillo.lang.dot_syntax)
  (import (scheme base))
  (begin
    (define current-second ocotillo.runtime.system_interface..current_second)
    (define current-jiffy time..monotonic_ns)
    (define (jiffies-per-second) 1000000000)))
