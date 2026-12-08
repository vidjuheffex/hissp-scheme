(import (scheme base)
        (only (scheme python) dot-syntax)
        (scheme char)
        (scheme read)
        (scheme write)
        (srfi 64))

(test-group "strings"
  (define seen (vector))

  (test-assert "string?" (string? "abc"))
  (test-equal "string? rejects non-string" #f (string? 123))

  (test-equal "make-string" "xxx" (make-string 3 #\x))
  (test-equal "string" "abc" (string #\a #\b #\c))
  (test-error "string rejects non-character" TypeError (string #\a "b"))

  (test-equal "string-length" 5 (string-length "hello"))
  (test-equal "string-ref" #\e (string-ref "hello" 1))

  (test-assert "string=?" (string=? "same" "same"))
  (test-assert "string<?" (string<? "abc" "abd"))
  (test-assert "string>?" (string>? "abd" "abc"))
  (test-assert "string<=? equal" (string<=? "abc" "abc"))
  (test-assert "string>=? equal" (string>=? "abc" "abc"))

  (test-equal "substring" "ell" (substring "hello" 1 4))
  (test-equal "string-append" "hello" (string-append "he" "ll" "o"))

  (test-equal "string->list" (list #\a #\b #\c) (string->list "abc"))
  (test-equal "string->list slice" (list #\b #\c) (string->list "abcd" 1 3))
  (test-equal "list->string" "abc" (list->string (list #\a #\b #\c)))

  (test-equal "string-copy" "ell" (string-copy "hello" 1 4))
  (test-equal "string-map" "ABC" (string-map char-upcase "abc"))

  (string-for-each
    (lambda (ch)
      (.append seen ch))
    "xyz")
  (test-equal "string-for-each" (vector #\x #\y #\z) seen)

  (test-equal "string->vector" (vector #\a #\b #\c) (string->vector "abc"))

  (test-error "string-set! immutable" TypeError (string-set! "abc" 1 #\x))
  (test-error "string-copy! immutable" TypeError (string-copy! "abc" 0 "z"))
  (test-error "string-fill! immutable" TypeError (string-fill! "abc" #\z)))

(test-group "mutable strings and distinct characters"
  (let* ((text (string-copy "aλc"))
         (alias text)
         (copy (string-copy text))
         (out (open-output-string)))
    (string-set! text 1 #\x1f600)
    (test-equal "aliases observe mutation" "a😀c" alias)
    (test-equal "copies own their characters" "aλc" copy)
    (test-assert "copies have their own identity" (not (eqv? text copy)))
    (write-string text out)
    (test-equal "ports see current text" "a😀c" (get-output-string out))
    (test-equal "Python str sees current text" "A😀C" (.upper (str text)))
    (test-error "destination too short" IndexError (string-copy! text 2 "xy"))
    (test-error "invalid range" IndexError (string-fill! text #\x 2 1))
    (test-equal "failed mutation preserves contents" "a😀c" text))

  (let-syntax ((text-kind (syntax-rules ()
                            ((_ "a") 'string)
                            ((_ #\a) 'character)
                            ((_ _) 'other))))
    (test-equal "syntax-rules distinguishes string and character patterns"
                '(string character other)
                (list (text-kind "a") (text-kind #\a) (text-kind #\b))))
  (let ((table (vector #\a "a" (string #\a))))
    (test-assert "character and string differ" (not (equal? (vector-ref table 0)
                                                            (vector-ref table 1))))
    (test-equal "literal and mutable strings compare by content"
                (vector-ref table 1) (vector-ref table 2)))
  (let* ((text (string-copy "ab")) (out (open-output-string)))
    (write-shared (vector text text) out)
    (let ((items (read (open-input-string (get-output-string out)))))
      (string-set! (vector-ref items 0) 1 #\x)
      (test-equal "write-shared and read preserve string aliases" "ax" (vector-ref items 1))))
  (for-each
    (lambda (ch)
      (let ((out (open-output-string)))
        (write ch out)
        (test-eqv ch (read (open-input-string (get-output-string out))))))
    '(#\space #\newline #\( #\; #\| #\x1f600))
  (let ((out (open-output-string)))
    (write #\space out)
    (display #\! out)
    (test-equal "write names the character and display emits it" "#\\space!"
                (get-output-string out))))
