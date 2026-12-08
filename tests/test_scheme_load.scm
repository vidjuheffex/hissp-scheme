(import (scheme base) (only (scheme python) dot-syntax) (scheme file) (scheme load) (scheme repl) (srfi 64)
        (only pathlib Path) (only tempfile TemporaryDirectory))

(define load-temp-root (TemporaryDirectory))
(define (load-path name)
  (str (.joinpath (Path load-temp-root.name) name)))
(define (write-load-source name source)
  (call-with-output-file (load-path name) (lambda (out) (write-string source out))))

(define load-count 0)
(define-syntax load-step
  (syntax-rules () ((_ x) (set! load-count (+ load-count x)))))

(write-load-source "piece.scm" "(define load-input (read-line))")
(write-load-source "level.scm"
  "(include \"piece.scm\")
   (define-syntax load-twice (syntax-rules () ((_ n) (+ n n))))
   (load-step (load-twice 2))
   (write-string load-input)")

(define load-output (open-output-string))
(parameterize ((current-input-port (open-input-string "forest\n"))
               (current-output-port load-output))
  (apply load (list (load-path "level.scm"))))

(test-group "scheme load"
  (test-equal "load uses the current input and output ports" "forest"
              (get-output-string load-output))
  (test-equal "load sees caller macros and mutates top-level bindings" 4 load-count)
  (test-equal "loaded definitions and syntax remain available" '("forest" 6)
              (list load-input (load-twice 3)))

  (write-load-source "increment" "(load-step 1)")
  (load (load-path "increment") (interaction-environment))
  (load (load-path "increment"))
  (test-equal "explicit environment and repeated loads" 6 load-count)

  (test-assert "missing source signals a file error"
               (guard (e (#t (file-error? e))) (load (load-path "missing")) #f))
  (test-error "symbol filename" TypeError (load 'filename))
  (test-error "invalid environment" TypeError (load (load-path "increment") #f))

  (write-load-source "broken.scm" "(load-step 1)\n(\n")
  (test-assert "malformed source signals a read error"
               (guard (e (#t (read-error? e))) (load (load-path "broken.scm")) #f))
  (test-equal "forms before a read error take effect" 7 load-count)

  (write-load-source "fail.scm" "(raise 'stopped)\n(load-step 10)")
  (test-equal "loaded errors reach the caller" 'stopped
              (guard (e (#t e)) (load (load-path "fail.scm"))))
  (test-equal "evaluation stops at the first error" 7 load-count)

  (.mkdir (Path (load-path "subdir")))
  (write-load-source "subdir/nested.scm" "(load-step 1)")
  (write-load-source "after.scm" "(load-step 2)")
  (write-load-source "outer.scm"
    "(load (load-path \"subdir/nested.scm\")) (include \"after.scm\")")
  (load (load-path "outer.scm"))
  (test-equal "include resolves against its containing file after a nested load"
              10 load-count))

(.cleanup load-temp-root)
