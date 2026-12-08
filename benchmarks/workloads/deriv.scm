;; Symbolic differentiation: quoted data, symbols compared with eq?, and map.
(define (deriv a)
  (cond ((not (pair? a)) (if (eq? a 'x) 1 0))
        ((eq? (car a) '+) (cons '+ (map deriv (cdr a))))
        ((eq? (car a) '-) (cons '- (map deriv (cdr a))))
        ((eq? (car a) '*)
         (list '* a (cons '+ (map (lambda (term) (list '/ (deriv term) term)) (cdr a)))))
        (else
         (let ((top (cadr a))
               (bottom (car (cddr a))))
           (list '-
                 (list '/ (deriv top) bottom)
                 (list '/ top (list '* bottom bottom (deriv bottom))))))))

(define (count-pairs tree)
  (if (pair? tree)
      (+ 1 (count-pairs (car tree)) (count-pairs (cdr tree)))
      0))

(define (run)
  (let loop ((i 0) (total 0))
    (if (= i 1000)
        total
        (loop (+ i 1)
              (+ total (count-pairs (deriv '(+ (* 3 x x) (* a x x) (/ b x) 5))))))))
