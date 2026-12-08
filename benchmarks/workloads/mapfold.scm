;; Higher-order procedures: map, a fold, and composed lambdas.
(define (count-up n)
  (let loop ((i (- n 1)) (items '()))
    (if (< i 0)
        items
        (loop (- i 1) (cons i items)))))

(define (fold step total items)
  (if (null? items)
      total
      (fold step (step total (car items)) (cdr items))))

(define (compose f g)
  (lambda (x) (f (g x))))

(define (run)
  (let* ((numbers (count-up 20000))
         (increment-then-double (compose (lambda (x) (* x 2)) (lambda (x) (+ x 1))))
         (doubled (map increment-then-double numbers)))
    (+ (fold + 0 doubled)
       (fold (lambda (sum x) (+ sum (* x x))) 0 numbers))))
