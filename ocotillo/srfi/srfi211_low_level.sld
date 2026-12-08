;; SRFI-211: Scheme macro libraries. The low-level macro facility of R4RS.
;;
;; TODO: implement the rest of the SRFI. This library has `identifier->symbol`
;; and `construct-identifier` so far. The SRFI also lists `syntax`,
;; `unwrap-syntax`, `identifier?`, `free-identifier=?`, `bound-identifier=?`
;; and `generate-identifier` for it, and has a procedure of one argument as a
;; transformer.
;;
;;   (define-syntax define-getter
;;     (er-macro-transformer
;;       (lambda (form rename compare)
;;         (let* ((name (cadr form))
;;                (text (symbol->string (identifier->symbol name)))
;;                (getter (string->symbol (string-append "get-" text))))
;;           `(,(rename 'define) (,(construct-identifier name getter))
;;             ,(caddr form))))))
;;   (define-getter width 80)
;;   (get-width)  ; => 80
;;
;; `identifier->symbol` returns the symbol an identifier was written as. The
;; identifiers of the form that a transformer's procedure is given aren't
;; symbols, so this is how the procedure reads their names.
;;
;; `(construct-identifier identifier symbol)` returns the identifier that
;; `symbol` would be if it were written where `identifier` was. A name made
;; with it from an identifier of the form belongs to whoever wrote that
;; identifier, also when a template of another macro wrote the keyword.

(define-library (srfi 211 low-level)
  (export identifier->symbol construct-identifier)
  (import (scheme base)
          ocotillo.lang.dot_syntax)
  (begin
    (define (identifier->symbol identifier)
      (ocotillo.lang.expand..identifier_symbol identifier))
    (define (construct-identifier identifier symbol)
      (ocotillo.lang.expand..construct_identifier identifier symbol))))
