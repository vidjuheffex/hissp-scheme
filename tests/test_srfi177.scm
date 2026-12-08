(import (scheme base)
        (srfi 64))
(import (srfi 177) (scheme eval))
(import (only json dumps))
(import (only builtins dict))
(import (rename (only json dumps) (dumps json-dumps)))

(test-begin "srfi-177")
(define payload
  (call/kw dict (name "terrain"
                 height 120
                 active #t)))

(test-equal "call/kw dict"
            (call/kw dict (active #t height 120 name "terrain"))
            payload)

(test-equal "python import + call/kw"
            "{\n  \"active\": true,\n  \"height\": 120,\n  \"name\": \"terrain\"\n}"
            (call/kw dumps payload (indent 2 sort-keys #t)))

(test-equal "nested import-set rename"
            "{\"name\": \"terrain\", \"height\": 120, \"active\": true}"
            (json-dumps payload))

(define json-options
  (call/kw dict (sort-keys #t)))

(test-equal "python import + dynamic kwargs"
            "{\"active\": true, \"height\": 120, \"name\": \"terrain\"}"
            (call/kw dumps payload (** json-options)))

(define/kw (describe terrain (color size))
  (vector terrain color size))

(test-equal "define/kw defaults" (vector "terrain" #f #f) (describe "terrain"))
(test-equal "define/kw call/kw"
            (vector "terrain" "azure" 18)
            (call/kw describe "terrain" (size 18 color "azure")))

(define/kw (measure (wave-height)) wave-height)
(test-equal "define/kw hyphenated keyword" 42
            (call/kw measure (wave-height 42)))

(define heights
  (lambda/kw ((wave-height wave_height)) (vector wave-height wave_height)))
(test-equal "lambda/kw keeps hyphen and underscore distinct" (vector 42 7)
            (call/kw heights (wave_height 7 wave-height 42)))
(test-equal "omitted hyphenated keyword" (vector #f 7)
            (call/kw heights (wave_height 7)))

(define scale-by
  (lambda/kw (x (factor))
    (if factor
      (* x factor)
      x)))

(test-equal "lambda/kw default" 8 (scale-by 8))
(test-equal "lambda/kw keyword" 24 (call/kw scale-by 8 (factor 3)))
(test-end "srfi-177")

;; A keyword name in a template is the name as written, like quoted data.
(define-syntax named-entry
  (syntax-rules () ((_ value) (call/kw dict (name value)))))
(define-syntax entry-through
  (syntax-rules () ((_ call value) (call dict (name value wave-height 2)))))
(define-syntax define-painter
  (syntax-rules ()
    ((_ painter) (define/kw (painter shape (color)) (vector shape color)))))
(define-painter template-paint)
(define-syntax scaler
  (syntax-rules ()
    ((_) (lambda/kw (x (factor wave-height)) (vector x factor wave-height)))))
(define-syntax keyword-reader
  (syntax-rules () ((_ body) (lambda/kw ((color)) (list color body)))))

(test-group "srfi-177 in syntax-rules templates"
  (test-equal "call/kw keeps a template's keyword names"
              (call/kw dict (name 1)) (named-entry 1))
  (test-equal "a template's keyword names reach call/kw through a pattern variable"
              (call/kw dict (name 1 wave-height 2)) (entry-through call/kw 1))
  (test-equal "define/kw takes a template's keywords as written"
              (vector 'wall 'red) (call/kw template-paint 'wall (color 'red)))
  (test-equal "define/kw template keyword default"
              (vector 'wall #f) (template-paint 'wall))
  (test-equal "lambda/kw takes a template's keywords as written"
              (vector 8 3 42) (call/kw (scaler) 8 (wave-height 42 factor 3)))
  (test-equal "lambda/kw template keyword defaults"
              (vector 8 #f #f) ((scaler) 8))
  (test-equal "a template's keyword and the caller's expression"
              '(red (red caller))
              (call/kw (keyword-reader (list 'red 'caller)) (color 'red))))

(test-group "srfi-177 names like syntax and like Python's words"
  (test-equal "keywords of a lambda/kw" '(1 2 3 4 5)
              (call/kw (lambda/kw (x (else if class None)) (list x else if class None))
                       1 (else 2 if 3 class 4 None 5)))
  (test-equal "keywords of a lambda/kw default" '(1 #f #f)
              ((lambda/kw (x (else raise)) (list x else raise)) 1))
  (test-equal "keywords reach a Python procedure as written"
              "{\"class\": 3, \"else\": 2, \"if\": 1}"
              (call/kw dumps (call/kw dict (if 1 else 2 class 3)) (sort-keys #t)))
  (test-equal "define/kw takes a name from the syntax" '((1 2) (3 4))
              (let ((env (environment '(scheme base) '(srfi 177))))
                (eval '(define/kw (when x (y)) (list x y)) env)
                (eval '(define/kw (if x (y)) (list x y)) env)
                (eval '(list (call/kw when 1 (y 2)) (call/kw if 3 (y 4))) env))))

(test-group "srfi-177 define/kw in a body"
  (define (paint) 'outer)
  (define (inner)
    (define/kw (paint shape (color)) (list shape color))
    (call/kw paint 'wall (color 'red)))
  (test-equal "it defines a variable of the body" '((wall red) outer)
              (list (inner) (paint)))
  (test-assert "and no global"
               (let ((env (environment '(scheme base) '(srfi 177))))
                 (eval '(define (run) (define/kw (local-painter (color)) color) (local-painter))
                       env)
                 (eval '(run) env)
                 (guard (e (#t #t)) (eval 'local-painter env) #f)))
  (test-equal "it can use the definitions after it" '(1 2)
              (let ()
                (define/kw (first (extra)) (list (second) extra))
                (define (second) 1)
                (call/kw first (extra 2))))
  (test-equal "named like a form" '(1 2)
              (let ()
                (define/kw (let x (y)) (list x y))
                (call/kw let 1 (y 2)))))

(test-group "srfi-177 procedure bodies"
  (test-equal "a body's definitions are its own" '((1 3 2) unbound)
              (let ((env (environment '(scheme base) '(srfi 177))))
                (eval '(define/kw (top x (k))
                         (define inner 2)
                         (define (all) (list x k inner))
                         (all))
                      env)
                (list (eval '(call/kw top 1 (k 3)) env)
                      (guard (e (#t 'unbound)) (eval 'inner env)))))
  (test-equal "a lambda/kw body's definitions" '(1 2)
              ((lambda/kw (x (k)) (define y 2) (list x y)) 1))
  (test-equal "a parameter and a keyword named like a form" '((1 2) (3))
              (call/kw (lambda/kw (when (begin)) (list (when 1 2) (begin 3)))
                       list (begin list)))
  (test-equal "a parameter named like syntax or one of Python's words" '(1 2 3 4)
              (call/kw (lambda/kw (if else class (k)) (list if else class k)) 1 2 3 (k 4)))
  (test-equal "a parameter named like a form, without keywords" '(1 2)
              ((lambda/kw (let) (let 1 2)) list)))
