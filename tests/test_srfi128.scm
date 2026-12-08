(import (scheme base) (srfi 64) (srfi 128))

(test-group "SRFI 128 comparators"
  (let* ((cmp (make-comparator real? = < number-hash))
         (lists (make-list-comparator cmp list? null? car cdr)))
    (test-equal #t (<? cmp 1 2 3))
    (test-equal #f (<? lists '(1 2) '(1 2)))
    (test-equal #t (=? lists '(1 2) '(1 2))))
  (let ((calls 0))
    (test-equal "implicit comparator" 'greater
      (comparator-if<=> (begin (set! calls (+ calls 1)) 2) 1 'less 'equal 'greater))
    (test-equal "evaluate each expression once" 1 calls))
  (test-equal (string-hash "A") (default-hash "A"))
  (test-equal (char-ci-hash #\a) (char-ci-hash #\A)))
