;; Leaving a for-each early through an escaping continuation.
(define (count-up n)
  (let loop ((i (- n 1)) (items '()))
    (if (< i 0)
        items
        (loop (- i 1) (cons i items)))))

(define (find-first wanted? items)
  (call/cc
   (lambda (return)
     (for-each (lambda (item) (if (wanted? item) (return item) #f))
               items)
     #f)))

(define numbers (count-up 50))

(define (run)
  (let loop ((i 0) (total 0))
    (if (= i 2000)
        total
        (let ((target (remainder i 50)))
          (loop (+ i 1)
                (+ total (find-first (lambda (x) (= x target)) numbers)))))))
