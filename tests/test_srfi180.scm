(import (scheme base) (only (scheme python) dot-syntax) (srfi 180) (srfi 64))

(define (json-from text) (json-read (open-input-string text)))
(define (json-to value)
  (let ((out (open-output-string)))
    (json-write value out)
    (get-output-string out)))
(define (json-drain generate)
  (let loop ((items '()))
    (let ((item (generate)))
      (if (eof-object? item) (reverse items) (loop (cons item items))))))
(define (raises-json-error? thunk)
  (guard (e ((json-error? e) (string? (json-error-reason e))))
    (thunk)
    #f))

(test-group "SRFI 180"
  (test-assert "feature and library discovery"
    (cond-expand ((and srfi-180 (library (srfi 180))) #t) (else #f)))
  (test-assert "null differs from a string and EOF"
    (and (json-null? (json-from "null")) (not (json-null? "null"))
         (eof-object? (json-from " \r\n"))))
  (test-equal "empty object and array" (vector '() #()) (json-from "[{},[]]"))
  (test-equal "symbol keys preserve order and duplicates"
    '((z . #t) (a . #f) (z . null)) (json-from "{\"z\":true,\"a\":false,\"z\":null}"))
  (let ((keys "{\"𝐀\":1,\"A\":2,\"_Zminus_\":3,\"-\":4,\"\":5,\"_Zxffffffffffffff_\":6}"))
    (test-equal "data keys round trip with their exact spellings" keys (json-to (json-from keys))))
  (test-equal "Unicode escapes, paired surrogates, and control escapes"
    "A𝄞\n" (json-from "\"\\u0041\\uD834\\uDD1E\\n\""))
  (test-equal "JSON integer, fraction and exponent" #(0 -12 0.25 100.0)
    (json-from "[0,-12,2.5e-1,1E+2]"))
  (for-each
    (lambda (text)
      (test-assert text (raises-json-error? (lambda () (json-from text)))))
    '("[1,]" "{\"a\" 1}" "{\"a\":}" "[}" "[1 2]" "[01]" "[-.1]"
      "[1.]" "[1e+]" "[+1]" "[NaN]" "[Infinity]" "[tru]" "\"\\x00\"" "\"\\uD800\""))

  (let ((in (open-input-string "42 101 1337")))
    (parameterize ((current-input-port in))
      (test-equal "successive reads and intervening Scheme port reads" '(42 #\space 101 1337)
        (let* ((a (json-read)) (space (read-char)) (b (json-read)))
          (list a space b (json-read))))))
  (let* ((in (open-input-string "1[2]")) (char-gen (lambda () (read-char in))))
    (test-equal "numeric lookahead persists across reads on a generator" '(1 #(2))
      (let ((a (json-read char-gen))) (list a (json-read char-gen)))))
  (let ((allow-rest #f) (first #t) (rest (open-input-string "1]")))
    (define (slow-source)
      (cond (first (set! first #f) #\[)
            (allow-rest (read-char rest))
            (else (error "read past opening bracket"))))
    (let ((generate (json-generator slow-source)))
      (test-eq "first array event arrives before the rest of the input" 'array-start (generate))
      (set! allow-rest #t)
      (test-equal "stream resumes at the first element" '(1 array-end) (json-drain generate))
      (test-assert "EOF is stable" (eof-object? (generate)))))
  (test-equal "event keys and ordinary strings stay strings"
    '(object-start "k" array-start "array-end" null array-end object-end)
    (json-drain (json-generator (open-input-string "{\"k\":[\"array-end\",null]}"))))
  (test-equal "fold restores parent seed and processes finished containers" 21
    (json-fold (lambda (item seed) (+ seed item))
               (lambda (parent) 1) (lambda (seed) (* 2 seed))
               (lambda (parent) 0) (lambda (seed) seed)
               5 (open-input-string "[1,[2]]")))
  (test-equal "empty fold returns its seed" 17
    (json-fold + list reverse list reverse 17 (open-input-string "")))

  (parameterize ((json-nesting-depth-limit 1) (json-number-of-character-limit 5))
    (test-equal "exact character budget and shallow siblings" #(1 2) (json-from "[1,2]"))
    (test-assert "depth limit" (raises-json-error? (lambda () (json-from "[[]]"))))
    (test-assert "character limit" (raises-json-error? (lambda () (json-from "\"abcd\"")))))
  (parameterize ((json-nesting-depth-limit 2))
    (test-equal "depth counts open containers" #(#() #() #()) (json-from "[[],[],[]]")))
  (let* ((in (open-input-string "[12]")) (chars (lambda () (read-char in))))
    (parameterize ((json-number-of-character-limit 2))
      (test-assert "character generators enforce the budget inside a token"
        (raises-json-error? (lambda () (json-drain (json-generator chars)))))))
  (parameterize ((json-nesting-depth-limit 0))
    (test-assert "fold enforces the depth budget before starting a container"
      (raises-json-error? (lambda () (json-fold + list reverse list reverse 0
                                       (open-input-string "[]"))))))
  (test-equal "JSON Lines with CRLF and final unterminated line" '(null #f #(2))
    (json-drain (json-lines-read (open-input-string "null\r\nfalse\n[2]"))))
  (for-each (lambda (text)
              (test-assert "invalid JSON line"
                (raises-json-error? (lambda () (json-drain (json-lines-read (open-input-string text)))))))
            '("\n" "1 2\n" "[\n1]\n"))
  (test-equal "RFC 7464 resynchronizes at RS and discards truncated scalars" '(1 #(2) #t)
    (json-drain (json-sequence-read
      (open-input-string "\x1e;1\n\x1e;{bad\n\x1e;\x1e;[2]\x1e;123\x1e;true\n\x1e;null"))))
  (parameterize ((json-number-of-character-limit 2))
    (test-assert "sequence recovery propagates resource limit errors"
      (raises-json-error? (lambda () (json-drain (json-sequence-read
        (open-input-string "\x1e;[12]\n\x1e;1\n")))))))

  (let ((out (open-output-string)))
    (define put-event (json-accumulator (lambda (piece) (write-string piece out))))
    (for-each put-event '(object-start "a" array-start #f array-end object-end))
    (put-event (eof-object))
    (test-equal "event accumulator accepts the generator protocol" "{\"a\":[false]}"
      (get-output-string out))
    (test-assert "extra root event" (raises-json-error? (lambda () (put-event 2)))))
  (for-each (lambda (events)
              (test-assert "invalid event nesting or key"
                (raises-json-error? (lambda () (for-each (json-accumulator (open-output-string)) events)))))
            (list '(array-end) '(array-start object-end) '(object-start null)
                  '(object-start "key" object-end) (list 'array-start (eof-object))))
  (let ((out (open-output-string)))
    (parameterize ((current-output-port out))
      (json-write (vector "a\n" 'null #f)))
    (test-equal "default output port" "[\"a\\n\",null,false]" (get-output-string out)))
  (let ((cycle (vector 0)) (out (open-output-string)))
    (vector-set! cycle 0 cycle)
    (for-each (lambda (invalid)
                (test-assert "json-write rejects invalid data"
                  (raises-json-error? (lambda () (json-write (vector 1 invalid) out)))))
              (list cycle 'object-start 1/3 +inf.0 +nan.0 (builtins..complex 1 2)
                    '(("k" . 1)) '(a . 3)))
    (test-equal "invalid writes leave the destination untouched" "" (get-output-string out)))
  (let ((shared (vector 2)))
    (test-equal "shared acyclic input" "[[2],[2]]" (json-to (vector shared shared))))
  (let ((cycle (list (cons 'k 1))))
    (set-cdr! cycle cycle)
    (test-assert "circular association list" (raises-json-error? (lambda () (json-to cycle))))))
