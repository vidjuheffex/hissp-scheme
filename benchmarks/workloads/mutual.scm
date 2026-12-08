;; Two procedures that tail-call each other 100,000 times.
(define (even-steps? n)
  (if (= n 0) #t (odd-steps? (- n 1))))

(define (odd-steps? n)
  (if (= n 0) #f (even-steps? (- n 1))))

(define (run) (if (even-steps? 100000) 1 0))
