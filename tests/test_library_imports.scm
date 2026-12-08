(import (scheme base)
        (only (scheme python) dot-syntax)
        (srfi 64))
(import (only math sqrt sin))
(import (only builtins getattr __import__ slice object len))
(import (rename (only builtins __build_class__) (__build_class__ build-class)))
(import (only os _exit))
(import (except (only math cos tan) cos))
(import (rename (only math floor) (floor math-floor)))
(import (prefix (only math ceil) math-))
(import (rename (only json dumps) (dumps json-dumps)))
(import (rename (only (scheme base) quote) (quote literal)))
(import (prefix (only (scheme base) quote) base-))
(import (rename (only (scheme base) lambda) (lambda import-lambda)))
(import (only (rename (prefix (only (scheme base) cons car when) base-)
                      (base-cons make-pair))
              make-pair base-car base-when))
(import (rename (only (scheme base) else => _ ... syntax-rules)
                (else otherwise) (=> then-call) (_ any) (... etc) (syntax-rules rules)))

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

  (test-equal "renamed and prefixed quote preserve datum structure"
              '(a (quasiquote (unquote x)) (quote x))
              (literal (a `,x 'x)))
  (test-equal "quoted data survives lexical renaming"
              'x
              (let ((x 10)) (base-quote x)))
  (test-equal "local quote shadows both spellings"
              '(11 11)
              (let ((quote (lambda (x) (+ x 1))) (x 10))
                (list 'x (quote x))))
  (test-equal "inner quote binding evaluates an outer variable"
              '(42)
              (let ((x 42)) (let ((quote list)) 'x)))
  (test-equal "renamed quote in a macro keeps its definition-site binding"
              'x
              (let-syntax ((emit (syntax-rules () ((_ arg) (literal arg)))))
                (let ((literal +) (x 10)) (emit x))))

  (test-equal "renamed else and => are cond's"
              '(two none)
              (map (lambda (key)
                     (cond ((assv key '((1 . one) (2 . two))) then-call cdr)
                           (otherwise 'none)))
                   '(2 3)))
  (test-equal "renamed else is case's, and a label spelled like it is a symbol"
              '(label default)
              (map (lambda (key) (case key ((otherwise) 'label) (otherwise 'default)))
                   '(otherwise other)))
  (test-equal "renamed _ and ... are syntax-rules'"
              '(2 3)
              (let-syntax ((tail (rules () ((any first rest etc) (list rest etc)))))
                (tail 1 2 3)))
  (test-equal "a renamed keyword in quoted data is the symbol written"
              '("otherwise" (etc 1))
              (list (symbol->string 'otherwise) `(etc ,(cond (otherwise 1)))))
  (test-equal "a local variable shadows a renamed keyword"
              'not-local
              (let ((otherwise #f)) (cond (otherwise 'local) (else 'not-local))))

  (test-equal "rename an exported lambda keyword"
              42
              ((import-lambda (x) x) 42))
  (test-equal "a renamed lambda's parameter shadows an outer variable"
              '(2 1)
              (let ((x 1)) (list ((import-lambda (x) x) 2) x)))
  (test-equal "a renamed lambda's parameter can be assigned"
              '(3 1)
              (let ((x 1)) (list ((import-lambda (x) (set! x 3) x) 2) x)))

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
