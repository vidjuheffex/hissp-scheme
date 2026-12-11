;;> A low-level transformer takes a syntax object and returns syntax to expand in its place. \code{unwrap-syntax} exposes pairs, vectors and literals while preserving identifiers inside them. \code{(syntax template)}, abbreviated \code{#'template}, gives identifiers the bindings visible where the template was written.
;;>
;;> \code{free-identifier=?} recognizes bindings, including renamed imports; \code{bound-identifier=?} checks whether a binder would capture a reference. \code{generate-identifier} returns a fresh identifier on every call, even for the same spelling. \code{identifier?} recognizes syntax identifiers, unlike the explicit-renaming predicate, which accepts symbols too. \code{identifier->symbol} returns the symbol an identifier was written as. \code{construct-identifier} gives a symbol the meaning it would have if written where the supplied identifier was written. For compatibility, both accept an ordinary symbol as their first argument, but portable macros pass syntax identifiers.
;;>
;;> The five bundled SRFI 211 libraries are listed on this reference page. The \code{syntax-case}, \code{with-ellipsis}, \code{syntactic-closures}, \code{implicit-renaming}, \code{define-macro}, and \code{presyntax} libraries and the aggregate \code{(srfi 211)} are absent. There is no \code{srfi-211} feature.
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
