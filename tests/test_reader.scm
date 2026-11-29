(import (scheme base)
        (srfi 64))

(test-group "reader"
  (test-equal "hex escape consumes terminator" '(27)
              (map char->integer (string->list "\x1b;")))
  (test-equal "second semicolon is literal" '(27 59)
              (map char->integer (string->list "\x1b;;")))
  (test-equal "variable-width hex escapes" '(10 128512)
              (map char->integer (string->list "\xa;\x1F600;")))
  (test-equal "escaped backslash before x" '(92 120 52 49 59)
              (map char->integer (string->list "\\x41;")))

  (define quoted-list '(1 2 3))
  (test-equal "quote list" (list 1 2 3) quoted-list)
  (test-assert "quoted list is pair" (pair? quoted-list))
  (test-equal "quote nested" (list 1 (list 2 3)) '(1 (2 3)))
  (test-equal "quote dotted" (cons 1 2) '(1 . 2))

  (define quasiquote-value 9)
  (define quasiquote-splice (list 2 3))
  (test-equal "quasiquote unquote" '(1 9 3) `(1 ,quasiquote-value 3))
  (test-equal "quasiquote splice" '(1 2 3 4) `(1 ,@quasiquote-splice 4)))
