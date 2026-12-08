(import (scheme base)
        (srfi 1)
        (srfi 64)
        (srfi 69))

(test-begin "srfi-69")
(define table (make-hash-table))
(test-assert "make-hash-table" (hash-table? table))
(test-equal "empty size" 0 (hash-table-size table))

(hash-table-set! table "name" "terrain")
(hash-table-set! table "height" 120)
(test-equal "hash-table-ref" "terrain" (hash-table-ref table "name"))
(test-equal "hash-table-ref/default present"
            120
            (hash-table-ref/default table "height" 0))
(test-equal "hash-table-ref/default missing"
            "missing"
            (hash-table-ref/default table "absent" "missing"))
(test-equal "hash-table-ref thunk"
            "fallback"
            (hash-table-ref table "absent"
                            (lambda ()
                              (if #t "fallback" "unreachable"))))
(test-error "hash-table-ref thunk must be callable"
            TypeError
            (hash-table-ref table "absent" "not-a-thunk"))
(test-assert "hash-table-exists?"
             (hash-table-exists? table "name"))
(test-equal "hash-table-size" 2 (hash-table-size table))

(hash-table-update! table "height" (lambda (value) (+ value 1)))
(test-equal "hash-table-update!" 121 (hash-table-ref table "height"))
(hash-table-update!/default table "visits" (lambda (value) (+ value 1)) 0)
(test-equal "hash-table-update!/default" 1 (hash-table-ref table "visits"))

(hash-table-delete! table "name")
(test-equal "hash-table-delete!" #f (hash-table-exists? table "name"))
(test-error "hash-table-ref missing" KeyError (hash-table-ref table "name"))

(define from-alist
  (alist->hash-table
    (list (cons "a" 1)
          (cons "b" 2)
          (cons "a" 99))))
(test-equal "alist->hash-table keeps first duplicate"
            1
            (hash-table-ref from-alist "a"))
(test-equal "hash-table->alist round-trip"
            2
            (length (hash-table->alist from-alist)))

(define copied (hash-table-copy from-alist))
(hash-table-set! copied "c" 3)
(test-equal "hash-table-copy original unchanged"
            #f
            (hash-table-exists? from-alist "c"))

(hash-table-merge! from-alist copied)
(test-equal "hash-table-merge!" 3 (hash-table-ref from-alist "c"))

(define key-total
  (hash-table-fold
    from-alist
    (lambda (key value total) (+ total value))
    0))
(test-equal "hash-table-fold" 6 key-total)

(define walked-total 0)
(hash-table-walk
  from-alist
  (lambda (key value)
    (set! walked-total (+ walked-total value))))
(test-equal "hash-table-walk" 6 walked-total)

(test-equal "hash-table-keys length"
            3
            (length (hash-table-keys from-alist)))
(test-equal "hash-table-values length"
            3
            (length (hash-table-values from-alist)))

(test-assert "hash-table-equivalence-function"
             ((hash-table-equivalence-function from-alist) "x" "x"))
(test-assert "hash-table-hash-function"
             (< ((hash-table-hash-function from-alist) "x" 10) 10))

(define structural (make-hash-table))
(define shared (list 1 2))
(hash-table-set! structural (list shared shared) 'proper)
(hash-table-set! structural (cons shared (vector 3 4)) 'dotted)
(test-eq "shared and independently constructed list keys match" 'proper
         (hash-table-ref structural (list (list 1 2) (list 1 2))))
(test-eq "dotted keys compare their vector tails by value" 'dotted
         (hash-table-ref structural (cons (list 1 2) (vector 3 4))))
(test-eq "a dotted tail is distinct from a final element" 'missing
         (hash-table-ref/default structural (list shared (vector 3 4)) 'missing))

;; A symbol key is looked up as it is where the table's own functions
;; allow. It stays apart from a string of the same spelling.
(define mixed (make-hash-table))
(hash-table-set! mixed 'name 'symbol)
(hash-table-set! mixed "name" 'string)
(hash-table-set! mixed 1 'exact)
(hash-table-set! mixed 1.0 'inexact)
(hash-table-set! mixed 'name 'symbol-again)
(test-equal "a symbol and a string of the same spelling are two keys"
            '(symbol-again string)
            (list (hash-table-ref mixed 'name) (hash-table-ref mixed "name")))
(test-equal "an exact and an inexact number are two keys"
            '(exact inexact)
            (list (hash-table-ref mixed 1) (hash-table-ref/default mixed 1.0 #f)))
(test-equal "setting a symbol key again keeps one entry" 4 (hash-table-size mixed))
(test-equal "keys come back in the order they were first set"
            '(name "name" 1 1.0)
            (hash-table-keys mixed))
(test-equal "a walk meets symbol keys with the others"
            '(symbol-again string exact inexact)
            (let ((seen '()))
              (hash-table-walk mixed (lambda (key value) (set! seen (cons value seen))))
              (reverse seen)))
(define mixed-copy (hash-table-copy mixed))
(hash-table-delete! mixed 'name)
(test-equal "deleting a symbol key leaves the string" '(#f #t)
            (list (hash-table-exists? mixed 'name) (hash-table-exists? mixed "name")))
(test-eq "a copy keeps its symbol keys" 'symbol-again (hash-table-ref mixed-copy 'name))
(hash-table-update!/default mixed-copy 'count (lambda (n) (+ n 1)) 0)
(hash-table-update! mixed-copy 'count (lambda (n) (+ n 1)))
(test-equal "updates find a symbol key" 2 (hash-table-ref mixed-copy 'count))
(test-eq "a missing symbol key calls the thunk" 'absent
         (hash-table-ref mixed-copy 'nowhere (lambda () 'absent)))
(test-error "a missing symbol key with no thunk is an error" KeyError
            (hash-table-ref mixed-copy 'nowhere))

(for-each
  (lambda (same?)
    (let ((by-symbol (make-hash-table same?)))
      (hash-table-set! by-symbol 'first 1)
      (hash-table-set! by-symbol 'second 2)
      (test-equal "eq?, eqv? and equal? tables find symbol keys" '(1 2 #f)
                  (list (hash-table-ref by-symbol 'first)
                        (hash-table-ref/default by-symbol 'second #f)
                        (hash-table-exists? by-symbol 'third)))))
  (list eq? eqv? equal?))

(define asked '())
(define counting
  (make-hash-table eq? (lambda (key . bound)
                         (set! asked (cons key asked))
                         (apply hash key bound))))
(hash-table-set! counting 'tracked 1)
(test-assert "a table's own hash function is asked about a symbol key"
             (memq 'tracked asked))
(define folded
  (make-hash-table (lambda (a b) (string=? (symbol->string a) (symbol->string b)))
                   (lambda (key . bound) 0)))
(hash-table-set! folded 'only 1)
(test-equal "a table's own equivalence is asked about a symbol key" 1
            (hash-table-ref folded (string->symbol "only")))
(test-eq "alist->hash-table keeps the first of two symbol keys" 'first
         (hash-table-ref (alist->hash-table '((key . first) (key . second))) 'key))

(define cycle (list 1 2 3))
(set-cdr! (cdr (cdr cycle)) (cdr cycle))
(test-error "hash detects a circular list" ValueError (hash cycle))
(set-car! cycle cycle)
(test-error "hash detects a circular tail before following a circular element"
            ValueError (hash cycle))

(test-assert "hash bound"
             (< (hash "abc" 10) 10))
(test-assert "string-hash bound"
             (< (string-hash "abc" 10) 10))
(test-equal "string-ci-hash ignores case"
            (string-ci-hash "ABC" 1000)
            (string-ci-hash "abc" 1000))
(test-assert "hash-by-identity bound"
             (< (hash-by-identity table 10) 10))
(test-end "srfi-69")
