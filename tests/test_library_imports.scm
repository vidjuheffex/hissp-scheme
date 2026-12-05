(import (scheme base)
        (srfi 64))
(import (only math sqrt sin))
(import (only builtins getattr __import__ slice object len))
(import (rename (only builtins __build_class__) (__build_class__ build-class)))
(import (only os _exit))
(import (except (only math cos tan) cos))
(import (rename (only math floor) (floor math-floor)))
(import (prefix (only math ceil) math-))
(import (rename (only json dumps) (dumps json-dumps)))
(import (rename (only (scheme base) lambda) (lambda import-lambda)))
(import (only (rename (prefix (only (scheme base) cons car when) base-)
                      (base-cons make-pair))
              make-pair base-car base-when))

(define-library (scheme test-include-library)
  (export included-library-value included-library-add-one)
  (import (scheme base))
  (include "include_value.scm"))

(define-library (scheme test-local-syntax)
  (export twice-result four-times-result)
  (import (scheme base))
  (begin
    (define-syntax twice
      (syntax-rules () ((_ x) (+ x x))))
    (define-syntax four-times
      (syntax-rules () ((_ x) (twice (twice x)))))
    (define twice-result (twice 21))
    (define four-times-result (four-times 10))))

(test-group "library/import"
  (test-equal "use syntax defined earlier in a library" 42 twice-result)
  (test-equal "compose library-local macros" 40 four-times-result)

  (test-equal "define-library include value"
              41
              included-library-value)

  (test-equal "define-library include function"
              42
              (included-library-add-one 41))

  (test-equal "nested import-set rename"
              "{\"x\": 1}"
              (json-dumps (builtins..dict (vector (vector "x" 1)))))

  (test-equal "rename preserves the other value and syntax exports"
              'first
              (base-when #t (base-car (make-pair 'first 'rest))))

  (test-equal "rename an exported lambda keyword"
              42
              ((import-lambda (x) x) 42))

  (test-equal "only import-set"
              4.0
              (sqrt 16))

  (test-assert "only binds __import__ in the importing module"
               (eq? (operator..getitem (builtins..globals) "__import__")
                    builtins..__import__))
  (test-assert "use explicitly imported Python attributes"
               (eq? (getattr (__import__ "os") "_exit") _exit))
  (test-assert "rename an explicitly imported dunder"
               (eq? build-class builtins..__build_class__))

  (test-equal "except import-set keeps remaining names"
              0.0
              (sin 0))
  (test-equal "except import-set removes excluded names"
              0.0
              (tan 0))
  (test-error "except import-set excluded binding absent"
              NameError
              (cos 0))

  (test-equal "rename import-set"
              3
              (math-floor 3.9))

  (test-equal "prefix import-set"
              4
              (math-ceil 3.1)))
