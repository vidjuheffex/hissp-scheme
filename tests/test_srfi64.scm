(import (scheme base)
        (srfi 64))

(test-group "srfi-64"
  (define (raise-value-error)
    (raise (ValueError "expected failure")))
  (define kept 'outer)
  (define (grouped-in-a-body)
    (test-group "in a procedure"
      (define value 1)
      (define-syntax twice
        (syntax-rules () ((_ form) (list form form))))
      (test-equal "its definitions" '(1 1) (twice value)))
    'done)

  (test-approximate "test-approximate" 3.14 3.14159 0.01)
  (test-error "test-error" ValueError (raise-value-error))
  (test-group "nested group"
    (test-equal "test-group body" 3 (+ 1 2)))

  ;; A group's body is a procedure's, as SRFI 64 gives it.
  (test-group "a group's definitions are its own"
    (define kept 'inner)
    (test-equal "inside the group" 'inner kept))
  (test-equal "after the group" 'outer kept)
  (test-equal "a group in a body" 'done (grouped-in-a-body))
  (test-equal "the value of a group's last form"
    3
    (test-group "a group with a value" (+ 1 2)))
  (test-group "an empty group")
  ;; The summary is printed when the outermost group ends, so this suite
  ;; reports nothing unless the group left here ended.
  (test-equal "a group its body escapes from ends"
    'escaped
    (call-with-current-continuation
      (lambda (escape)
        (test-group "escaped from" (escape 'escaped))))))
