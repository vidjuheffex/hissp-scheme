;; Building and walking lists: cons, append, reverse, length, and recursion on cdr.
(define (range-list from to)
  (if (= from to)
      '()
      (cons from (range-list (+ from 1) to))))

(define (sum-list items)
  (if (null? items)
      0
      (+ (car items) (sum-list (cdr items)))))

(define (run)
  (let loop ((i 0) (total 0))
    (if (= i 40)
        total
        (let* ((items (range-list i (+ i 500)))
               (both (append items (reverse items))))
          (loop (+ i 1) (+ total (length both) (sum-list both)))))))
