(import (scheme base)
        (scheme eval)
        (scheme read)
        (scheme write)
        (only (srfi 160 base) s16vector->list)
        (srfi 64))

(test-group "homogeneous vector literals"
  (test-equal "signed source literal" '(-32768 32767)
              (s16vector->list #s16(-32768 32767)))
  (let ((p (open-output-string))
        (v '#(#s32(-3 8) #U64(18446744073709551615) #c128(1.0-2.0i))))
    (write v p)
    (test-equal "numeric vector literals round-trip through read and write"
                v (read (open-input-string (get-output-string p)))))
  (test-error "out-of-range typed datum" SyntaxError (read (open-input-string "#s8(128)")))
  (test-error "expressions cannot be literal elements" SyntaxError
              (read (open-input-string "#s16((+ 1 2))"))))

(test-begin "reader")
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

(test-equal "#true and #false are the booleans" '(#t #f #t #f #t #f)
            (list #true #false '#true (car '(#false)) #T #F))
(test-assert "quoted Python constant names are interned symbols"
  (and (eq? 'None (string->symbol "None"))
       (eq? 'True (string->symbol "True"))
       (eq? 'False (string->symbol "False"))))
(test-equal "quoted list distinguishes identifiers from booleans"
            (list (string->symbol "None") (string->symbol "True")
                  (string->symbol "False") #t #f)
            (quote (None True False #t #f)))

(define quasiquote-value 9)
(define quasiquote-splice (list 2 3))
(test-equal "quasiquote unquote" '(1 9 3) `(1 ,quasiquote-value 3))
(test-equal "quasiquote splice" '(1 2 3 4) `(1 ,@quasiquote-splice 4))
;; The compiler spells `-` as `__` in the names it gives Python, and `?` as
;; `_Zq_`. A name written with one of its spellings is its own identifier.
(define foo__bar 1)
(define foo-bar 2)
(test-equal "an identifier spelled like an escape is its own variable" '(1 2)
            (list foo__bar foo-bar))
(test-assert "and its own symbol" (not (eq? 'foo__bar 'foo-bar)))
(test-equal "which keeps its spelling" "foo__bar" (symbol->string 'foo__bar))
(test-assert "and is the one its string names"
             (eq? 'foo__bar (string->symbol "foo__bar")))
(test-assert "written with bars or without" (eq? 'foo__bar '|foo__bar|))
(test-equal "a parameter spelled like an escape" '(1 2)
            ((lambda (x__y x-y) (list x__y x-y)) 1 2))
(test-equal "a name spelled like a word for a character" '(1 2 3)
            (let ((null_Zq_ 1) (null? 2) (null_q 3)) (list null_Zq_ null? null_q)))
(test-equal "a name spelled like a renamed keyword isn't the keyword" 5
            (let ((_Z_kw_if (lambda (a b c) 5))) (_Z_kw_if #f 1 2)))
(test-equal "evaluated" 7
            (eval '(let ((foo__bar 7) (foo-bar 8)) foo__bar)
                  (environment '(scheme base))))
(test-end "reader")

(test-group "quasiquote nesting"
  (let ((x 7) (xs '(1 2)))
    (test-equal "quoted abbreviations are ordinary data"
                '(quasiquote (a (unquote x) (unquote-splicing xs)))
                '`(a ,x ,@xs))
    (test-equal "nested unquote evaluates at its own depth"
                '(quasiquote ((unquote x) (unquote 7)))
                ``(,x ,,x))
    (test-equal "explicit splice in a vector"
                #(0 1 2 3)
                (quasiquote #(0 (unquote-splicing xs) 3)))
    (test-equal "active unquote in dotted tail" '(a . 7) `(a . ,x))))
