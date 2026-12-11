(import (scheme base)
        (srfi 64)
        (srfi 132))

(test-begin "srfi-132")
(test-assert "list-sorted? empty" (list-sorted? < '()))
(test-assert "list-sorted? ascending" (list-sorted? < '(1 2 2 3)))
(test-equal "list-sorted? unsorted" #f (list-sorted? < '(1 3 2)))
(test-assert "vector-sorted?" (vector-sorted? < (vector 1 2 3)))
(test-equal "vector-sorted? unsorted" #f (vector-sorted? < (vector 3 1 2)))
(test-assert "vector-sorted? range"
             (vector-sorted? < (vector 9 1 2 3 0) 1 4))

(test-equal "list-sort" '(1 2 3 4 5) (list-sort < '(3 1 4 5 2)))
(test-equal "list-sort empty" '() (list-sort < '()))
(test-equal "list-sort descending" '(5 4 3 1) (list-sort > '(3 1 4 5)))
(test-equal "list-sort strings"
            '("apple" "fig" "pear")
            (list-sort string<? '("pear" "apple" "fig")))

(define (car< a b) (< (car a) (car b)))
(define records '((2 . a) (1 . b) (2 . c) (1 . d) (0 . e)))
(test-equal "list-stable-sort keeps equal elements in order"
            '((0 . e) (1 . b) (1 . d) (2 . a) (2 . c))
            (list-stable-sort car< records))
(test-equal "list-sort is stable too"
            '((0 . e) (1 . b) (1 . d) (2 . a) (2 . c))
            (list-sort car< records))

(test-equal "comparator truth is Scheme truth"
            '(1 2 3)
            (list-sort (lambda (a b) (if (< a b) 0 #f)) '(3 1 2)))

(define to-sort (list 3 1 2))
(define sorted-in-place (list-sort! < to-sort))
(test-equal "list-sort!" '(1 2 3) sorted-in-place)
(test-equal "list-stable-sort!" '((1 . b) (2 . a))
            (list-stable-sort! car< (list '(2 . a) '(1 . b))))

(define source (vector 5 3 1 4 2))
(test-equal "vector-sort" (vector 1 2 3 4 5) (vector-sort < source))
(test-equal "vector-sort leaves source alone" (vector 5 3 1 4 2) source)
(test-equal "vector-sort range" (vector 1 3 4) (vector-sort < source 1 4))
(test-equal "vector-sort start only" (vector 1 2 4) (vector-sort < source 2))
(test-equal "vector-stable-sort"
            (vector '(1 . b) '(1 . d) '(2 . a))
            (vector-stable-sort car< (vector '(2 . a) '(1 . b) '(1 . d))))

(define in-place (vector 5 3 1 4 2))
(vector-sort! < in-place)
(test-equal "vector-sort!" (vector 1 2 3 4 5) in-place)
(define partial (vector 5 3 1 4 2))
(vector-sort! < partial 1 4)
(test-equal "vector-sort! range" (vector 5 1 3 4 2) partial)
(define stable-records (vector '(2 . a) '(1 . b) '(2 . c) '(1 . d)))
(vector-stable-sort! car< stable-records)
(test-equal "vector-stable-sort! preserves equal-element order"
            (vector '(1 . b) '(1 . d) '(2 . a) '(2 . c))
            stable-records)
(define stable-in-place (vector 3 2 1))
(vector-stable-sort! < stable-in-place)
(test-equal "vector-stable-sort!" (vector 1 2 3) stable-in-place)

(test-equal "list-merge" '(1 2 3 4 5 6) (list-merge < '(1 3 5) '(2 4 6)))
(test-equal "list-merge empty" '(1 2) (list-merge < '() '(1 2)))
(test-equal "list-merge stable: first list wins ties"
            '((1 . a) (1 . b) (2 . c))
            (list-merge car< '((1 . a) (2 . c)) '((1 . b))))
(test-equal "list-merge!" '(1 2 3 4) (list-merge! < (list 1 4) (list 2 3)))
(test-equal "list-merge! empty" '() (list-merge! < '() '()))

(test-equal "vector-merge"
            (vector 1 2 3 4 5 6)
            (vector-merge < (vector 1 3 5) (vector 2 4 6)))
(test-equal "vector-merge ranges"
            (vector 3 4 5)
            (vector-merge < (vector 1 3 5) (vector 2 4 6) 1 3 1 2))
(define merge-target (make-vector 6 0))
(vector-merge! < merge-target (vector 1 5) (vector 2 3))
(test-equal "vector-merge!" (vector 1 2 3 5 0 0) merge-target)
(define merge-offset (make-vector 5 0))
(vector-merge! < merge-offset (vector 1 5) (vector 2) 2)
(test-equal "vector-merge! at start" (vector 0 0 1 2 5) merge-offset)
(test-error "vector-merge! overflow" IndexError
            (vector-merge! < (make-vector 2 0) (vector 1 2) (vector 3)))

(test-equal "list-delete-neighbor-dups"
            '(1 2 7 0 -2)
            (list-delete-neighbor-dups = '(1 1 2 7 7 7 0 -2 -2)))
(test-equal "list-delete-neighbor-dups empty"
            '()
            (list-delete-neighbor-dups = '()))
(test-equal "list-delete-neighbor-dups!"
            '(1 2 7 0 -2)
            (list-delete-neighbor-dups! = (list 1 1 2 7 7 7 0 -2 -2)))
(test-equal "vector-delete-neighbor-dups"
            (vector 1 2 7 0 -2)
            (vector-delete-neighbor-dups = (vector 1 1 2 7 7 7 0 -2 -2)))
(test-equal "vector-delete-neighbor-dups range"
            (vector 2 7)
            (vector-delete-neighbor-dups = (vector 1 1 2 7 7 7 0) 2 6))
(define dups (vector 1 1 2 7 7 7 0 -2 -2))
(define dups-end (vector-delete-neighbor-dups! = dups))
(test-equal "vector-delete-neighbor-dups! end" 5 dups-end)
(test-equal "vector-delete-neighbor-dups! prefix"
            (vector 1 2 7 0 -2)
            (vector-copy dups 0 dups-end))
(define dups-range (vector 9 9 3 3 4 9))
(test-equal "vector-delete-neighbor-dups! range end"
            4
            (vector-delete-neighbor-dups! = dups-range 1 5))
(test-equal "vector-delete-neighbor-dups! range prefix"
            (vector 9 9 3 4)
            (vector-copy dups-range 0 4))

(test-equal "vector-find-median odd" 3 (vector-find-median < (vector 5 1 3) 0))
(test-equal "vector-find-median even" 5/2
            (vector-find-median < (vector 4 1 3 2) 0))
(test-equal "vector-find-median empty" 'none
            (vector-find-median < (vector) 'none))
(test-equal "vector-find-median custom mean" 3
            (vector-find-median < (vector 4 1 3 2) 0 max))
(define median-duplicates (vector 7 2 2 9 1 2 7 4))
(test-equal "vector-find-median handles duplicate middle ranks" 3
            (vector-find-median < median-duplicates 'none))
(test-equal "vector-find-median does not mutate input"
            (vector 7 2 2 9 1 2 7 4)
            median-duplicates)
(define median-adversarial (vector 16 1 14 3 12 5 10 7 8 9 6 11 4 13 2 15 0))
(test-equal "vector-find-median adversarial permutation" 8
            (vector-find-median < median-adversarial 'none))
(test-equal "vector-find-median adversarial input unchanged"
            (vector 16 1 14 3 12 5 10 7 8 9 6 11 4 13 2 15 0)
            median-adversarial)

(define duplicate-ranks (vector 8 2 4 2 9 1 2 7 4))
(test-equal "vector-select! rank 0 with duplicates" 1
            (vector-select! < duplicate-ranks 0))
(test-equal "vector-select! duplicate rank 1" 2
            (vector-select! < (vector 8 2 4 2 9 1 2 7 4) 1))
(test-equal "vector-select! duplicate rank 3" 2
            (vector-select! < (vector 8 2 4 2 9 1 2 7 4) 3))
(test-equal "vector-select! rank 4 with duplicates" 4
            (vector-select! < (vector 8 2 4 2 9 1 2 7 4) 4))
(test-equal "vector-select! last rank with duplicates" 9
            (vector-select! < (vector 8 2 4 2 9 1 2 7 4) 8))
(define select-range (vector 99 8 2 4 2 9 1 2 7 4 -99))
(test-equal "vector-select! range outside remains untouched" 2
            (vector-select! < select-range 2 1 10))
(test-equal "vector-select! range preserves elements"
            '(1 2 2 2 4 4 7 8 9)
            (list-sort < (vector->list (vector-copy select-range 1 10))))
(test-equal "vector-select! leaves outside sentinels untouched"
            '(99 -99)
            (list (vector-ref select-range 0) (vector-ref select-range 10)))
(test-equal "vector-select! places selected rank in its partition"
            2
            (vector-ref select-range 3))

(define (selection-comparisons operation n shape)
  (let ((v (make-vector n 0)) (calls 0))
    (let ((less (lambda (a b)
                  (set! calls (+ calls 1))
                  (< a b))))
      (do ((i 0 (+ i 1))) ((= i n))
        (vector-set!
         v i
         (cond ((eq? shape 'increasing) i)
               ((eq? shape 'reverse) (- n i))
               ((eq? shape 'duplicates) (modulo (* i 17) 9))
               (else (modulo (* i 7919) n)))))
      (cond ((eq? operation 'median)
             (vector-find-median less v 'none))
            ((eq? operation 'select)
             (vector-select! less v (quotient n 2)))
            (else
             (vector-separate! less v (quotient n 2))))
      calls)))

(test-assert "median comparisons linear on increasing input"
             (< (selection-comparisons 'median 2048 'increasing) 81920))
(test-assert "selection comparisons linear on reverse input"
             (< (selection-comparisons 'select 2048 'reverse) 81920))
(test-assert "separation comparisons linear on duplicate input"
             (< (selection-comparisons 'separate 2048 'duplicates) 81920))
(test-assert "median comparisons linear on adversarial input"
             (< (selection-comparisons 'median 2048 'adversarial) 81920))
(test-assert "selection comparisons linear on increasing input"
             (< (selection-comparisons 'select 2048 'increasing) 81920))
(test-assert "separation comparisons linear on reverse input"
             (< (selection-comparisons 'separate 2048 'reverse) 81920))

(define (partition-correct? v k)
  (let outer ((i 0))
    (if (= i k)
        #t
        (let inner ((j k))
          (if (= j (vector-length v))
              (outer (+ i 1))
              (and (not (< (vector-ref v j) (vector-ref v i)))
                   (inner (+ j 1))))))))

(define separated-duplicates (vector 99 5 1 2 2 9 2 4 2 -99))
(vector-separate! < separated-duplicates 4 1 9)
(test-assert "vector-separate! range partition with ties"
             (partition-correct? (vector-copy separated-duplicates 1 9) 4))
(test-equal "vector-separate! range preserves elements and sentinels"
            '(99 -99)
            (list (vector-ref separated-duplicates 0)
                  (vector-ref separated-duplicates 9)))
(test-equal "vector-separate! range preserves multiset"
            '(1 2 2 2 2 4 5 9)
            (list-sort < (vector->list (vector-copy separated-duplicates 1 9))))
(define separate-empty (vector 3 1 2))
(vector-separate! < separate-empty 0)
(test-equal "vector-separate! zero split" (vector 3 1 2) separate-empty)
(vector-separate! < separate-empty 3)
(test-equal "vector-separate! full split" (vector 3 1 2) separate-empty)
(define median-source (vector 4 1 3 2))
(test-equal "vector-find-median!" 5/2
            (vector-find-median! < median-source 0))
(test-equal "vector-find-median! sorts" (vector 1 2 3 4) median-source)

(test-equal "vector-select! smallest" 1 (vector-select! < (vector 5 3 1 4 2) 0))
(test-equal "vector-select! k" 4 (vector-select! < (vector 5 3 1 4 2) 3))
(test-equal "vector-select! range" 4
            (vector-select! < (vector 0 5 3 4 0) 1 1 4))
(test-error "vector-select! k out of range" IndexError
            (vector-select! < (vector 1 2) 2))

(define separated (vector 5 3 1 4 2))
(vector-separate! < separated 2)
(test-equal "vector-separate! smallest k first"
            '(1 2)
            (list-sort < (vector->list separated 0 2)))
(test-equal "vector-separate! keeps elements"
            '(1 2 3 4 5)
            (list-sort < (vector->list separated)))

(test-error "list-sort requires a list" TypeError (list-sort < (vector 1 2)))
(test-error "vector-sort requires a vector" TypeError (vector-sort < '(1 2)))
(test-error "vector-sort bad range" IndexError (vector-sort < (vector 1 2) 1 5))
(test-error "list-sort requires a procedure" TypeError (list-sort 1 '(1 2)))
(test-error "vector-sort! requires a procedure" TypeError
            (vector-sort! 1 (vector 2 1)))
(test-error "vector-sort! rejects legacy vector-first order" TypeError
            (vector-sort! (vector 2 1) <))
(test-error "vector-sort! requires a vector" TypeError
            (vector-sort! < '(2 1)))
(test-error "vector-stable-sort! requires a procedure" TypeError
            (vector-stable-sort! 1 (vector 2 1)))
(test-error "vector-stable-sort! requires a vector" TypeError
            (vector-stable-sort! < '(2 1)))
(test-error "vector-sort! bad range" IndexError
            (vector-sort! < (vector 1 2) 1 5))
(test-error "vector-stable-sort! bad range" IndexError
            (vector-stable-sort! < (vector 1 2) 2 1))
(test-end "srfi-132")
