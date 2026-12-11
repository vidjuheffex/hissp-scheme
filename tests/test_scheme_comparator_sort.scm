(import (scheme base) (scheme eval) (scheme comparator) (scheme sort) (srfi 64))

(import (only (scheme comparator)
  comparator? comparator-ordered? comparator-hashable? make-comparator
  make-pair-comparator make-list-comparator make-vector-comparator
  make-eq-comparator make-eqv-comparator make-equal-comparator
  boolean-hash char-hash char-ci-hash string-hash string-ci-hash symbol-hash
  number-hash make-default-comparator default-hash comparator-register-default!
  comparator-type-test-predicate comparator-equality-predicate
  comparator-ordering-predicate comparator-hash-function comparator-test-type
  comparator-check-type comparator-hash hash-bound hash-salt =? <? >? <=? >=?
  comparator-if<=>))
(import (only (scheme sort)
  list-sorted? vector-sorted? list-sort list-stable-sort list-sort!
  list-stable-sort! vector-sort vector-stable-sort vector-sort!
  vector-stable-sort! list-merge list-merge! vector-merge vector-merge!
  list-delete-neighbor-dups list-delete-neighbor-dups!
  vector-delete-neighbor-dups vector-delete-neighbor-dups!
  vector-find-median vector-find-median! vector-select! vector-separate!))

(test-assert "default comparator" (comparator? (make-default-comparator)))
(test-equal "comparator ordering" #t (<? (make-default-comparator) 1 2))
(test-assert "hash macros" (integer? (+ (hash-bound) (hash-salt))))
(test-equal "comparator-if<=> macro" 'equal
  (comparator-if<=> (make-default-comparator) 2 2 'less 'equal 'greater))
(test-assert "comparator canonical binding identity"
  (eq? make-comparator (eval 'make-comparator
    (environment '(only (srfi 128) make-comparator)))))
(test-assert "only comparator modifier"
  (comparator? ((eval 'make-default-comparator
    (environment '(only (scheme comparator) make-default-comparator))))))
(test-assert "prefix comparator modifier"
  ((eval 'cmp-comparator? (environment '(prefix
    (only (scheme comparator) comparator?) cmp-))) (make-default-comparator)))
(test-assert "rename comparator modifier"
  ((eval 'is-comparator? (environment '(rename
    (only (scheme comparator) comparator?) (comparator? is-comparator?))))
    (make-default-comparator)))
(test-assert "except comparator modifier"
  ((eval 'comparator? (environment '(except (scheme comparator) make-comparator)))
    (make-default-comparator)))
(test-error "except removes comparator export" #t
  (eval 'make-comparator (environment '(except (scheme comparator) make-comparator))))
(test-error "comparator facade excludes base exports" #t
  (eval 'make-vector (environment '(scheme comparator))))

(test-equal "scheme sort list-sort" '(1 2 3) (list-sort < '(3 1 2)))
(test-assert "sort canonical binding identity"
  (eq? list-sort (eval 'list-sort (environment '(only (srfi 132) list-sort)))))
(test-assert "only sort modifier"
  (equal? '(1 2 3) ((eval 'list-sort (environment '(only (scheme sort) list-sort))) < '(3 1 2))))
(test-assert "prefix sort modifier"
  (equal? '(1 2 3) ((eval 's-list-sort (environment '(prefix
    (only (scheme sort) list-sort) s-))) < '(3 1 2))))
(test-assert "rename sort modifier"
  (equal? '(1 2 3) ((eval 'ordered (environment '(rename
    (only (scheme sort) list-sort) (list-sort ordered)))) < '(3 1 2))))
(test-assert "except sort modifier"
  (equal? '(1 2 3) ((eval 'list-sort (environment '(except
    (scheme sort) vector-sort))) < '(3 1 2))))
(test-error "except removes sort export" #t
  (eval 'vector-sort (environment '(except (scheme sort) vector-sort))))
(test-error "sort facade excludes base exports" #t
  (eval 'make-vector (environment '(scheme sort))))

(define sort-vector (vector 4 1 3 2))
((eval 'vector-sort! (environment '(only (scheme sort) vector-sort!))) < sort-vector)
(test-equal "vector-sort! SRFI-132 comparator-first order" #(1 2 3 4) sort-vector)
(define stable-vector (vector '(2 . a) '(1 . b) '(2 . c) '(1 . d)))
((eval 'vector-stable-sort! (environment '(only (scheme sort) vector-stable-sort!)))
  (lambda (a b) (< (car a) (car b))) stable-vector)
(test-equal "vector-stable-sort! comparator-first order and stability"
  #((1 . b) (1 . d) (2 . a) (2 . c)) stable-vector)
(test-equal "vector-find-median" 5/2
  ((eval 'vector-find-median (environment '(only (scheme sort) vector-find-median)))
    < (vector 4 1 3 2) 'none))
(test-equal "vector-select!" 3
  ((eval 'vector-select! (environment '(only (scheme sort) vector-select!)))
    < (vector 5 3 1 4 2) 2))
(define separated-vector (vector 5 3 1 4 2))
((eval 'vector-separate! (environment '(only (scheme sort) vector-separate!)))
  < separated-vector 2)
(test-assert "vector-separate! partition"
  (and (<= (vector-ref separated-vector 0) (vector-ref separated-vector 1))
       (<= (vector-ref separated-vector 1) (vector-ref separated-vector 2))
       (<= (vector-ref separated-vector 2) (vector-ref separated-vector 3))
       (<= (vector-ref separated-vector 3) (vector-ref separated-vector 4)))
)
