;; R7RS-large `(scheme box)`, adopting SRFI 111's four operations.
;; Boxes are distinct mutable records; SRFI 111 does not require #& syntax.
(define-library (scheme box)
  (export box box? unbox set-box!)
  (import (scheme base))
  (begin
    (define-record-type <box>
      (make-box value)
      box?
      (value unbox set-box!))
    (define box make-box)))
