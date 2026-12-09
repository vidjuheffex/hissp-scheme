;; SRFI-211: Scheme macro libraries. The low-level macro facility of R4RS.
;;
;;   (define-syntax singleton
;;     (lambda (form)
;;       (list #'list (cadr (unwrap-syntax form)))))
;;   (let ((list #f)) (singleton 42))  ; => (42)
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
  (export syntax unwrap-syntax identifier? free-identifier=? bound-identifier=?
          identifier->symbol generate-identifier construct-identifier)
  (import (only ocotillo.lang.core syntax)
          (rename (only ocotillo.lang.expand unwrap-syntax syntax-identifier-q
                        free-identifier-eq bound-identifier-eq identifier-symbol
                        generate-identifier construct-identifier)
                  (syntax-identifier-q identifier?)
                  (free-identifier-eq free-identifier=?)
                  (bound-identifier-eq bound-identifier=?)
                  (identifier-symbol identifier->symbol))))
