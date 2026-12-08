;; A counting loop written as a self tail call.
(define (sum-to n)
  (let loop ((i 0) (total 0))
    (if (= i n)
        total
        (loop (+ i 1) (+ total i)))))

(define (run) (sum-to 300000))
