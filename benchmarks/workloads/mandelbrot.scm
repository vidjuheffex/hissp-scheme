;; Floating-point arithmetic in nested loops.
(define (escape-time cr ci limit)
  (let loop ((zr 0.0) (zi 0.0) (i 0))
    (if (= i limit)
        i
        (let ((zr2 (* zr zr))
              (zi2 (* zi zi)))
          (if (> (+ zr2 zi2) 4.0)
              i
              (loop (+ (- zr2 zi2) cr)
                    (+ (* 2.0 (* zr zi)) ci)
                    (+ i 1)))))))

(define (row-total ci width limit)
  (let loop ((x 0) (total 0))
    (if (= x width)
        total
        (loop (+ x 1)
              (+ total (escape-time (- (* x 0.05) 2.0) ci limit))))))

(define (run)
  (let loop ((y 0) (total 0))
    (if (= y 40)
        total
        (loop (+ y 1) (+ total (row-total (- (* y 0.05) 1.0) 60 50))))))
