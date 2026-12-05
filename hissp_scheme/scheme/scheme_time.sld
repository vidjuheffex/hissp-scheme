(define-library (scheme time)
  (export current-second current-jiffy jiffies-per-second)
  (import (scheme base))
  (begin
    (define current-second hissp_scheme.runtime.system_interface..current_second)
    (define current-jiffy time..monotonic_ns)
    (define (jiffies-per-second) 1000000000)))
