;; Creating closures and assigning the variables they capture.
(define (make-counter step)
  (let ((total 0))
    (lambda ()
      (set! total (+ total step))
      total)))

(define (run)
  (let loop ((i 0) (sum 0))
    (if (= i 20000)
        sum
        (let ((counter (make-counter i)))
          (counter)
          (counter)
          (loop (+ i 1) (+ sum (counter)))))))
