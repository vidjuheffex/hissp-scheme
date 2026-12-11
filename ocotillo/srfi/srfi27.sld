;;> For repeatable simulations, create an independent source with \code{make-random-source}, seed it with \code{random-source-pseudo-randomize!}, and draw from the procedure returned by \code{random-source-make-integers}. Save and restore the sequence using \code{random-source-state-ref} and \code{random-source-state-set!}.
(define-library (srfi 27)
  (export random-integer random-real default-random-source
          make-random-source random-source? random-source-state-ref
          random-source-state-set! random-source-randomize!
          random-source-pseudo-randomize! random-source-make-integers
          random-source-make-reals)
  (import (scheme base)
          (rename (only ocotillo.runtime.srfi27_runtime
                        RandomSource random-source-q random-source-state-ref
                        random-source-state-set random-source-randomize
                        random-source-pseudo-randomize random-source-make-integers
                        random-source-make-reals)
                  (RandomSource make-random-source)
                  (random-source-q random-source?)
                  (random-source-state-set random-source-state-set!)
                  (random-source-randomize random-source-randomize!)
                  (random-source-pseudo-randomize random-source-pseudo-randomize!)))
  (begin
    (define default-random-source (make-random-source))
    (define random-integer (random-source-make-integers default-random-source))
    (define random-real (random-source-make-reals default-random-source))))
