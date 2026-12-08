;; Calling a Python function, math.isqrt, from a Scheme loop.
(define (run)
  (let loop ((i 0) (total 0))
    (if (= i 100000)
        total
        (loop (+ i 1) (+ total (isqrt (* i i)))))))
