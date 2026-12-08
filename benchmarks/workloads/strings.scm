;; Building strings: number->string, string-append, and string-length.
(define (run)
  (let loop ((i 0) (text "") (total 0))
    (if (= i 20000)
        (+ total (string-length text))
        (let ((piece (string-append (number->string i) ",")))
          (loop (+ i 1)
                (if (> (string-length text) 200)
                    piece
                    (string-append text piece))
                (+ total (string-length piece)))))))
