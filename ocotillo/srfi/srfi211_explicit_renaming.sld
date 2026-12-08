;; SRFI-211: Scheme macro libraries. Explicit-renaming macros.
;;
;;   (define-syntax swap!
;;     (er-macro-transformer
;;       (lambda (form rename compare)
;;         (let ((a (cadr form)) (b (caddr form)))
;;           `(,(rename 'let) ((,(rename 'tmp) ,a))
;;             (,(rename 'set!) ,a ,b)
;;             (,(rename 'set!) ,b ,(rename 'tmp)))))))
;;
;; `er-macro-transformer` is a procedure, and the transformer of a syntax
;; definition is an expression whose value it returned. The expression is
;; evaluated while the program is compiled.
;;
;; The identifiers of the form the procedure is given aren't symbols, so
;; `symbol?` is false of them and `eq?` to a quoted symbol is too. `compare`
;; tells what one means, and `identifier->symbol` of (srfi 211 low-level)
;; what it was written as.
;;
;; `rename` gives the symbols of a datum the meaning they have where the
;; macro was defined, and leaves the form's identifiers as they are. A symbol
;; the procedure returns as it is means what it does where the macro's
;; keyword was written, and `compare` reads a symbol that way too.
;;
;; `identifier?` is the SRFI's `preidentifier?`: true of a symbol and of an
;; identifier of a form.

(define-library (srfi 211 explicit-renaming)
  (export er-macro-transformer identifier?)
  (import (scheme base)
          (only ocotillo.lang.core er-macro-transformer)
          ocotillo.lang.dot_syntax)
  (begin
    (define (identifier? object)
      (ocotillo.lang.syntax..identifier_q object))))
