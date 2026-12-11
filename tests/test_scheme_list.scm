(import (scheme base)
        (scheme eval)
        (scheme list)
        (srfi 64))

(test-group "scheme list facade"
  (test-equal "R7RS list facade exposes SRFI-1-only operations"
              '(1 2)
              (take '(1 2 3) 2))
  (test-assert "base and facade cons share procedure identity"
               (eq? cons (eval 'cons (environment '(only (scheme list) cons)))))
  (test-assert "base and facade set-car! binding identity is preserved"
               (eq? set-car! (eval 'set-car! (environment '(only (scheme list) set-car!)))))
  (test-assert "base and facade set-cdr! binding identity is preserved"
               (eq? set-cdr! (eval 'set-cdr! (environment '(only (scheme list) set-cdr!)))))
  (let ((pair (cons 'before 'tail)))
    ((eval 'set-car! (environment '(only (scheme list) set-car!))) pair 'after)
    (test-equal "facade car mutation is visible through base pair" '(after . tail) pair)
    ((eval 'set-cdr! (environment '(only (scheme list) set-cdr!))) pair 'new-tail)
    (test-equal "facade cdr mutation is visible through base pair" '(after . new-tail) pair))

  (test-equal "only import modifier" '(2 3)
              ((eval 'drop (environment '(only (scheme list) drop))) '(1 2 3) 1))
  (test-equal "prefix import modifier" '(1 2)
              ((eval 'list-take
                    (environment '(prefix (only (scheme list) take) list-)))
               '(1 2 3) 2))
  (test-equal "rename import modifier" '(2 3)
              ((eval 'tail
                    (environment '(rename (only (scheme list) drop) (drop tail))))
               '(1 2 3) 1))
  (test-equal "except import modifier retains other list names" '(1 2)
              ((eval 'take (environment '(except (scheme list) drop)))
               '(1 2 3) 2))
  (test-error "except removes selected name" #t
              (eval 'drop (environment '(except (scheme list) drop))))
  (test-error "facade does not leak unrelated base exports" #t
              (eval 'make-vector (environment '(scheme list)))))
