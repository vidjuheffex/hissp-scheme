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
