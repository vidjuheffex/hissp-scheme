;; Standalone conformance program for the proposed Fetch SRFI.
;; No Ocotillo internals, test SRFI, threads, or futures are required.
;; Run against a fresh instance of fetch_fixture.py; see fetch-conformance.md.
(import (scheme base) (scheme process-context) (scheme write)
        (net fetch) (srfi 180))

(define origin (cadr (command-line)))
(define checks 0)
(define (url path) (string-append origin path))
(define (get path) (fetch (url path)))
(define (check label expected actual)
  (set! checks (+ checks 1))
  (unless (equal? expected actual)
    (error label expected actual)))
(define (fails? pred thunk)
  (guard (e (else (pred e))) (thunk) #f))
(define (any-error? e) #t)
(define (header r name) (headers-ref (response-headers r) name))

;; URL processing and request construction.
(check "canonical URL" "https://xn--fa-hia.example/c/%FF%GG?#f"
       (request-url (make-request "HTTPS://faß.example:443/a/%2e%2e/c/%FF%GG?#f")))
(check "default method" "GET" (request-method (make-request (url "/"))))
(check "request has no body" #f (request-body (make-request (url "/"))))
(check "request has no signal" #f (request-signal (make-request (url "/"))))
(for-each
 (lambda (options)
   (check "invalid options rejected" #t
          (fails? any-error? (lambda () (make-request (url "/") options)))))
 '(((unknown . #t)) ((method . "GET") (method . "POST"))
   ((method . "GET") (body . "x")) ((signal . #t))
   ((redirect-limit . -1)) ((max-response-bytes . -1))))
(for-each
 (lambda (input)
   (check "invalid URL rejected" #t
          (fails? any-error? (lambda () (make-request input)))))
 '("/relative" "https://user:secret@example.org/" "file:///tmp/x"))

;; Headers preserve occurrences, and input records are copied.
(let* ((h (make-headers '(("Set-Cookie" . "a=1") ("set-cookie" . "b=2") ("X" . ""))))
       (r (make-request (url "/echo") `((headers . ,h)))))
  (check "headers record" #t (headers? h))
  (check "combined cookies" "a=1, b=2" (headers-ref h "SET-COOKIE"))
  (check "separate cookies" '("a=1" "b=2") (headers-values h "set-cookie"))
  (check "empty header is present" #t (headers-contains? h "X"))
  (check "absent header" #f (headers-contains? h "absent"))
  (headers-append! h "X" "new")
  (check "request copied headers" '("") (headers-values (request-headers r) "x"))
  (headers-set! h "X" "replacement")
  (check "set replaces all values" '("replacement") (headers-values h "x"))
  (headers-delete! h "x")
  (check "delete removes field" #f (headers-ref h "x"))
  (check "alist retains both cookies" 2 (length (headers->alist h))))

;; Response metadata, one-shot port operations, null and empty bodies.
(let* ((r (get "/level")) (p (response-body r)) (c (response-clone r)))
  (check "response record" #t (response? r))
  (check "status" 200 (response-status r))
  (check "OK status" #t (response-ok? r))
  (check "status text" "OK" (response-status-text r))
  (check "response URL" (url "/level") (response-url r))
  (check "not redirected" #f (response-redirected? r))
  (check "immutable received headers" #t
         (fails? any-error? (lambda () (headers-set! (response-headers r) "x" "new"))))
  (check "binary input port" #t (and (binary-port? p) (input-port? p)))
  (check "unused before read" #f (response-body-used? r))
  (check "zero read" (bytevector) (read-bytevector 0 p))
  (u8-ready? p)
  (check "readiness is non-consuming" #f (response-body-used? r))
  (check "BOM peek" #xef (peek-u8 p))
  (check "peek marks used" #t (response-body-used? r))
  (check "peek preserves byte" #xef (read-u8 p))
  (check "whole reader rejects used body" #t
         (fails? fetch-error? (lambda () (response-text r))))
  (check "clone is independent" '((level . 4) (tiles . #(1 2))) (response-json c))
  (close-port p))
(let* ((r (get "/empty")) (c (response-clone r)))
  (check "absent response body" #f (response-body r))
  (check "empty bytes" (bytevector) (response-bytevector r))
  (check "absent body stays unused" #f (response-body-used? c)))
(let ((r (get "/missing")))
  (check "HTTP error response" 404 (response-status r))
  (check "HTTP error not OK" #f (response-ok? r))
  (check "HTTP error body" "missing" (response-text r)))

;; Request snapshots, replacement, port ownership and replay.
(let* ((bytes (bytevector 1 2 3))
       (r (make-request (url "/echo") `((method . "POST") (body . ,bytes))))
       (c (request-clone r)))
  (bytevector-u8-set! bytes 0 99)
  (check "replacement body" "replacement"
         (response-text (fetch r '((body . "replacement")))))
  (check "original request unconsumed" #f (request-body-used? r))
  (check "snapshotted bytes" (bytevector 1 2 3) (request-bytevector c))
  (check "send consumes inherited body" (bytevector 1 2 3)
         (response-bytevector (fetch r)))
  (check "request consumed" #t (request-body-used? r))
  (check "cannot resend consumed body" #t (fails? fetch-error? (lambda () (fetch r)))))
(let* ((p (open-input-bytevector (bytevector 4 5 6)))
       (r (make-request (url "/echo") `((method . "PUT") (body . ,p)))))
  (check "upload port peek" 4 (peek-u8 p))
  (check "streamed upload" (bytevector 4 5 6) (response-bytevector (fetch r)))
  (check "upload port remains open" #t (input-port-open? p))
  (close-port p))
(check "JSON duplicate members" '((a . 1) (a . 2))
       (request-json (make-request (url "/echo") '((method . "POST") (body . "{\"a\":1,\"a\":2}")))))
(check "extra JSON value" #t
       (fails? json-error? (lambda () (response-json (get "/extra")))))

;; Redirect policy, method changes, canonical wire target, and credentials.
(let ((r (fetch (url "/loop") '((redirect . manual)))))
  (check "manual response" 302 (response-status r))
  (check "manual Location" "/loop" (header r "location"))
  (close-port (response-body r)))
(check "error policy" #t
       (fails? fetch-error? (lambda () (fetch (url "/loop") '((redirect . error))))))
(check "redirect limit" #t
       (fails? fetch-error? (lambda () (fetch (url "/loop") '((redirect-limit . 0))))))
(let ((r (make-request (url "/loop") '((redirect . manual)))))
  (parameterize ((fetch-redirect-mode 'error))
    (let ((result (fetch (request-clone r))))
      (check "stored options override parameter" 302 (response-status result))
      (close-port (response-body result))))
  (check "call overrides stored options" #t
         (fails? fetch-error? (lambda () (fetch r '((redirect . error)))))))
(for-each
 (lambda (path)
   (let ((r (fetch (url path) '((method . "POST") (body . "old")))))
     (check "redirected" #t (response-redirected? r))
     (check "redirect method rewritten" "GET" (header r "x-method"))
     (check "redirect body removed" "" (response-text r))))
 '("/r/301" "/r/302" "/r/303"))
(let ((r (fetch (url "/r/307") '((method . "POST") (body . "kept")))))
  (check "307 method" "POST" (header r "x-method"))
  (check "307 body replay" "kept" (response-text r)))
(let ((r (get "/url/redirect")))
  (check "redirect preserves empty query and encoded bytes"
         "/target//a%2fb?" (response-text r)))
(check "exact target" "/target/%FF%GG%2f?raw="
       (response-text (get "/target/%FF%GG%2f?raw=#ignored")))
(let* ((r (fetch (url "/cross")
                 '((headers . (("Authorization" . "private") ("Cookie" . "a=b")
                               ("Proxy-Authorization" . "private")))))))
  (check "cross-origin strips credentials" '("" "" "")
         (map (lambda (key) (header r key)) '("x-auth" "x-cookie" "x-proxy-auth")))
  (close-port (response-body r)))
(check "multiple Location rejected" #t
       (fails? fetch-error? (lambda () (get "/two-locations"))))
(check "non-HTTP redirect rejected" #t
       (fails? fetch-error? (lambda () (get "/invalid-location"))))

;; Form snapshots, ordered entries, and precise file bytes.
(let* ((form (make-form-data))
       (file (make-form-file "test.bin" (bytevector 0 255))))
  (check "form type" #t (form-data? form))
  (check "file type" #t (form-file? file))
  (check "file default MIME" "application/octet-stream" (form-file-type file))
  (form-data-append! form "x" "one")
  (form-data-append! form "file" file)
  (form-data-append! form "x" "two")
  (check "ordered repeats" '("one" "two") (form-data-values form "x"))
  (form-data-set! form "x" "new")
  (check "set preserves position" '("x" "file") (map car (form-data->alist form)))
  (let* ((r (make-request (url "/echo") `((method . "POST") (body . ,form))))
         (c (request-clone r)))
    (form-data-delete! form "file")
    (check "delete form field" #f (form-data-ref form "file"))
    (check "form snapshot" #t (form-file? (form-data-ref (request-form-data c) "file")))
    (let* ((received (response-form-data (fetch r)))
           (f (form-data-ref received "file")))
      (check "form text" "new" (form-data-ref received "x"))
      (check "file name" "test.bin" (form-file-name f))
      (check "file bytes" (bytevector 0 255) (form-file-bytevector f)))))

;; URL-encoded parsing combines literal and escaped bytes before UTF-8 decoding.
(let* ((data (bytevector 195 37 65 57 61 37 67 51 169))
       (r (make-request (url "/echo") `((method . "POST")
                  (headers . (("content-type" . "application/x-www-form-urlencoded")))
                  (body . ,data))))
       (expected '(("é" . "é"))))
  (check "form request decodes percent escapes before UTF-8" expected
         (form-data->alist (request-form-data (request-clone r))))
  (check "form response decodes percent escapes before UTF-8" expected
         (form-data->alist (response-form-data (fetch r)))))

;; Compression, interim response handling, and decoded size limits.
(check "interim responses skipped" "final" (response-text (get "/informational")))
(check "upgrade rejected" #t (fails? fetch-error? (lambda () (get "/upgrade"))))
(for-each
 (lambda (path)
   (check "decoded bytes" 3000 (bytevector-length (response-bytevector (get path)))))
 '("/gzip" "/deflate" "/stacked"))
(check "unsupported chain is unchanged" "encoded unchanged"
       (response-text (get "/unsupported-coding")))
(check "truncated coding rejected" #t
       (fails? fetch-error? (lambda () (response-bytevector (get "/truncated-gzip")))))
(parameterize ((fetch-max-response-bytes 3000))
  (check "exact decoded limit" 3000 (bytevector-length (response-bytevector (get "/gzip")))))
(check "explicit decoded limit" #t
       (fails? fetch-error?
               (lambda () (response-bytevector
                            (fetch (url "/gzip") '((max-response-bytes . 2999)))))))

;; Native HTTP/1.1 message framing and normalized received header values.
(check "identical length values" "abc" (response-text (get "/framing/length-list")))
(check "chunk extensions and trailers" "abcde" (response-text (get "/framing/chunk-valid")))
(let ((r (get "/framing/headers-ows")))
  (check "received OWS stripped" '("first" "second")
         (headers-values (response-headers r) "X-Item"))
  (check "obsolete header folding normalized" "one two" (header r "x-folded"))
  (check "cookie occurrences preserved" '("a=1" "b=2")
         (headers-values (response-headers r) "set-cookie"))
  (close-port (response-body r)))
(for-each
 (lambda (path)
   (check "invalid HTTP message framing" #t
          (fails? fetch-error? (lambda () (response-bytevector (get path))))))
 '("/framing/length-negative" "/framing/length-signed" "/framing/length-nondigit"
   "/framing/length-conflict" "/framing/length-transfer" "/framing/transfer-chain"
   "/framing/chunk-bad-size" "/framing/chunk-bad-delimiter"
   "/framing/chunk-short-data" "/framing/chunk-missing-last"
   "/framing/chunk-missing-trailer-end" "/framing/chunk-missing-empty-trailer"))
(check "trailer not merged into response headers" #f
       (let ((r (get "/framing/chunk-valid")))
         (response-bytevector r)
         (header r "x-trailer")))

;; Cancellation without requiring an external concurrency interface.
(let ((s (abort-signal-timeout 0)))
  (check "signal predicate" #t (abort-signal? s))
  (check "zero timeout aborted" #t (abort-signal-aborted? s))
  (check "timeout classification" #t
         (fails? (lambda (e) (and (timeout-error? e) (abort-error? e) (fetch-error? e)))
                 (lambda () (fetch (url "/") `((signal . ,s)))))))
(let* ((a (make-abort-controller))
       (b (make-abort-controller))
       (s (abort-signal-any (list (abort-controller-signal a) (abort-controller-signal b)))))
  (check "controller predicate" #t (abort-controller? a))
  (check "combined initially live" #f (abort-signal-aborted? s))
  (abort! a)
  (abort! a)
  (check "combined aborted" #t (abort-signal-aborted? s))
  (check "other input unaffected" #f (abort-signal-aborted? (abort-controller-signal b)))
  (check "manual cause" #t
         (fails? (lambda (e) (and (abort-error? e) (not (timeout-error? e))))
                 (lambda () (fetch (url "/") `((signal . ,s)))))))
(check "header deadline" #t
       (fails? timeout-error?
               (lambda () (fetch (url "/wait-headers")
                                 `((signal . ,(abort-signal-timeout 1)))))))
(display "Portable Fetch checks passed: ")
(write checks)
(newline)
