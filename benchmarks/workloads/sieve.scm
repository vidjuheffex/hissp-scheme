;; Sieve of Eratosthenes: vector reads and writes in nested loops.
(define (count-primes limit)
  (let ((prime? (make-vector (+ limit 1))))
    (let fill ((i 0))
      (if (<= i limit)
          (begin
            (vector-set! prime? i #t)
            (fill (+ i 1)))
          #f))
    (let scan ((i 2) (count 0))
      (cond ((> i limit) count)
            ((vector-ref prime? i)
             (let strike ((j (* i i)))
               (if (<= j limit)
                   (begin
                     (vector-set! prime? j #f)
                     (strike (+ j i)))
                   #f))
             (scan (+ i 1) (+ count 1)))
            (else (scan (+ i 1) count))))))

(define (run) (count-primes 30000))
