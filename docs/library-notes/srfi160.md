# SRFI 160

SRFI 160 provides packed numeric vectors. Import `(srfi 160 base)` for basic
operations across the twelve vector types, or import a type-specific library
such as `(srfi 160 s16)` for mapping, folding and slicing. The tags are `s8`,
`u8`, `s16`, `u16`, `s32`, `u32`, `s64`, `u64`, `f32`, `f64`, `c64` and
`c128`. The adopted R7RS-large facades are `(scheme vector base)` and the
corresponding `(scheme vector TAG)` library for each tag; each is a thin
re-export of its matching SRFI-160 library. The separate `(scheme vector)`
facade provides ordinary vectors through SRFI 133, not a numeric aggregate. A `u8vector` is
a Scheme bytevector, including through `(scheme vector u8)`. Numeric vector
literals work in source, the REPL and `read`.

```scheme
(import (scheme base) (srfi 160 s16))
(s16vector->list (s16vector-map (lambda (x) (* 2 x)) #s16(-3 0 7)))
;; => (-6 0 14)
```
