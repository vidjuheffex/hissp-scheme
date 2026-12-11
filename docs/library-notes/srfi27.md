# SRFI 27

`(srfi 27)` supplies random integers, reals and independent random sources.
For a repeatable game or simulation, make a source with `make-random-source`,
seed it with `random-source-pseudo-randomize!`, and draw from the procedure
returned by `random-source-make-integers`. Save and restore the sequence with
`random-source-state-ref` and `random-source-state-set!`.
