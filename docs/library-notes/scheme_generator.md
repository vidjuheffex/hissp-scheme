# (scheme generator)

`(scheme generator)` forwards the canonical `(srfi 158)` exports exactly,
including its generator, accumulator, and coroutine facilities. Existing SRFI
158 coroutine behavior uses threads/stack switching rather than general
re-entering continuations.
