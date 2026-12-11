;;> The SRFI 111 box interface uses fresh mutable single-value records with distinct identity. Mutations are visible through aliases. SRFI 111 does not require \code{#&} reader syntax, which this library does not add.
(define-library (scheme box)
  (export box box? unbox set-box!)
  (import (scheme base))
  (begin
    (define-record-type <box>
      (make-box value)
      box?
      (value unbox set-box!))
    (define box make-box)))
