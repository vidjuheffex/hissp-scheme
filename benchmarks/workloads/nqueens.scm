;; Counting the solutions of the 8 queens puzzle with lists and backtracking.
(define (one-to n)
  (let loop ((i n) (items '()))
    (if (= i 0)
        items
        (loop (- i 1) (cons i items)))))

(define (ok? row distance placed)
  (if (null? placed)
      #t
      (and (not (= (car placed) (+ row distance)))
           (not (= (car placed) (- row distance)))
           (ok? row (+ distance 1) (cdr placed)))))

(define (try-row candidates skipped placed)
  (if (null? candidates)
      (if (null? skipped) 1 0)
      (+ (if (ok? (car candidates) 1 placed)
             (try-row (append (cdr candidates) skipped)
                      '()
                      (cons (car candidates) placed))
             0)
         (try-row (cdr candidates)
                  (cons (car candidates) skipped)
                  placed))))

(define (run) (try-row (one-to 8) '() '()))
