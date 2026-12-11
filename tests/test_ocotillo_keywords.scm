(import (scheme base)
        (srfi 64)
        (srfi 177)
        (ocotillo keywords)
        (scheme eval))

(test-begin "ocotillo keywords")
(define/kw (keyword-window title (width height wave-height wave_height **))
  (list title width height wave-height wave_height **))

(test-assert "apply/kw is a first-class procedure" (procedure? apply/kw))
(test-equal "empty keyword association list" '(window #f #f #f #f #f)
            (apply/kw keyword-window 'window '()))
(test-equal "dynamic keywords and leading arguments" '(window 800 600 3 4 5)
            (let ((key (string->symbol "height")))
              (apply/kw keyword-window 'window
                        (list (cons key 600) '(width . 800)
                              '(wave-height . 3) '(wave_height . 4) '(** . 5)))))
(test-equal "ordinary apply of apply/kw" '(window 800 #f #f #f #f)
            (apply apply/kw (list keyword-window 'window '((width . 800)))))
(test-equal "list-valued keyword" '(1 2)
            (apply/kw (lambda/kw ((value)) value) '((value 1 2))))
(test-equal "zero positional arguments and multiple values" '(1 2)
            (call-with-values
              (lambda () (apply/kw (lambda/kw ((a b)) (values a b)) '((a . 1) (b . 2))))
              list))
(test-error "missing association list" #t (apply/kw keyword-window))
(test-error "invalid entry" #t (apply/kw keyword-window 'window '(width)))
(test-error "non-symbol alist key" #t
            (apply/kw keyword-window 'window '(("width" . 1))))
(test-error "improper alist" #t
            (apply/kw keyword-window 'window '((width . 1) . tail)))
(test-error "circular alist" #t
            (let ((cycle (list '(width . 1))))
              (set-cdr! cycle cycle)
              (apply/kw keyword-window 'window cycle)))
(test-error "duplicate keyword" #t
            (apply/kw keyword-window 'window '((width . 1) (width . 2))))
(test-error "unknown keyword" #t
            (apply/kw keyword-window 'window '((unknown . 1))))
(test-error "incorrect positional arity" #t (apply/kw keyword-window '()))
(test-equal "SRFI and extension imports share syntax" 42
            (eval '(call/kw (lambda/kw ((x)) x) (x 42))
                  (environment '(scheme base) '(srfi 177) '(ocotillo keywords))))
(test-end "ocotillo keywords")
