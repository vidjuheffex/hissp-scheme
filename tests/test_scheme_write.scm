(import (scheme base)
        (only (scheme python) dot-syntax)
        (scheme write)
        (srfi 64)
        (only io StringIO))

(test-group "scheme write"
  (define display-port (StringIO))
  (display "hello" display-port)
  (display " " display-port)
  (write "world" display-port)
  (newline display-port)

  (test-equal "display/write/newline"
              "hello \"world\"\n"
              (.getvalue display-port)))

(import (scheme read))
(test-group "symbol output"
  (for-each
    (lambda (name)
      (let ((port (open-output-string))
            (symbol (string->symbol name)))
        (write symbol port)
        (test-assert name
          (eq? symbol (read (open-input-string (get-output-string port)))))))
    '("" "." "#t" "a b" "a|b" "a\\b" "42" "_Zminus_" "a__b" "a\nλ"))
  (test-equal "literal bar identifiers retain their names in lists"
              '("." "#t" "" "|" "a b")
              (map symbol->string '(|.| |#t| || |\|| |a\x20;b|)))
  (let ((port (open-output-string)))
    (display (string->symbol "a|b") port)
    (test-equal "display uses the symbol name" "a|b" (get-output-string port))))

(test-group "datum labels"
  (define (written-datum value)
    (let ((port (open-output-string)))
      (write value port)
      (get-output-string port)))
  (define (round-trip value)
    (read (open-input-string (written-datum value))))
  (let ((p (list 'head 'tail)))
    (set-cdr! (cdr p) (cdr p))
    (let ((copy (round-trip p)))
      (test-assert "cycle in a non-root cdr" (eq? (cdr copy) (cddr copy)))))
  (let* ((v (vector #f)) (p (list v)))
    (vector-set! v 0 p)
    (let ((copy (round-trip v)))
      (test-assert "cycle through vector and pair" (eq? copy (car (vector-ref copy 0))))))
  (let ((tail (list 2 3)))
    (test-equal "acyclic shared tail is written in full" "((1 2 3) (0 2 3))"
                (written-datum (list (cons 1 tail) (cons 0 tail))))))

(define-record-type written-node
  (make-written-node name next)
  written-node?
  (name written-node-name)
  (next written-node-next set-written-node-next!))

(define-record-type written-other
  (make-written-other)
  written-other?
  (field written-other-field))

(test-group "records that hold themselves"
  (define (text-of write value)
    (let ((port (open-output-string)))
      (write value port)
      (get-output-string port)))
  (define (written value) (text-of write value))
  (let ((a (make-written-node 'a #f)))
    (test-equal "a record" "#<written-node name: a next: #f>" (written a))
    (test-equal "a record twice in a list is written twice"
                "(#<written-node name: a next: #f> #<written-node name: a next: #f>)"
                (written (list a a)))
    (test-equal "write-shared labels a record that is there twice"
                "(#0=#<written-node name: a next: #f> #0#)"
                (text-of write-shared (list a a)))
    (set-written-node-next! a a)
    (test-equal "a record that holds itself"
                "#0=#<written-node name: a next: #0#>"
                (written a))
    (test-equal "displayed"
                "#0=#<written-node name: a next: #0#>"
                (text-of display a))
    (test-equal "in a list"
                "(#0=#<written-node name: a next: #0#>)"
                (written (list a)))
    (test-equal "in the error of another type's accessor"
                "written-other-field expected a written-other record, got #0=#<written-node name: a next: #0#>"
                (guard (condition (#t (builtins..str condition)))
                  (written-other-field a))))
  (let* ((a (make-written-node "a" #f))
         (b (make-written-node "b" a)))
    (set-written-node-next! a b)
    (test-equal "two records that hold each other"
                "#0=#<written-node name: \"a\" next: #<written-node name: \"b\" next: #0#>>"
                (written a))
    (test-equal "displayed, a string in a record is as display has it"
                "#0=#<written-node name: a next: #<written-node name: b next: #0#>>"
                (text-of display a)))
  (let ((c (make-written-node 'c #f)))
    (set-written-node-next! c (list (vector c)))
    (test-equal "through a list and a vector"
                "#0=#<written-node name: c next: (#(#0#))>"
                (written c)))
  (let* ((r (make-written-node 'r #f))
         (items (list 1 r)))
    (set-written-node-next! r items)
    (test-equal "a list that holds a record that holds the list"
                "#0=(1 #<written-node name: r next: #0#>)"
                (written items))))
