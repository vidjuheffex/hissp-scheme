# Intermediate format strings

SRFI 48 extends the basic format strings of SRFI 28. Import either
library, or prefix one when you need both bindings.

```scheme
(import (scheme base) (srfi 48))

(format "Hex: ~x, decimal: ~d" 255 255)
;; => "Hex: ff, decimal: 255"

(format "~8,2F" 1/3)
;; => "    0.33"

(format "~a ~?" "Items:" "~a, ~a" '("first" "second"))
;; => "Items: first, second"

(format #t "Hello ~a~%" "world")
```

All directive letters are case-independent. The formatter processes Unicode
text. Width counts Unicode code points rather than terminal columns.
Output can be returned as a fresh mutable string (no port or #f), directed
to the current output port (#t), or directed to an explicit textual output
port. All arguments must be consumed, including nested argument lists.

Fixed-point formatting uses round-to-nearest with ties to even on the
shortest decimal representation of the coerced inexact value. Exponential
notation is used for absolute inexact values at least 1e11 or less than
1e-3 (except zero). Without a precision, exact numbers retain their exact
number->string representation. Nondecimal radices follow the existing
number->string contract (inexact numbers support only decimal).
The pretty-print directive ~y wraps long ordinary lists at datum boundaries
and preserves shared or cyclic objects through shared-structure printing.
Freshline (~&) tracks output from the current format call, including nested
templates, and starts a new line if no text has been emitted yet.

The basic SRFI 28 formatter still recognizes only ~a, ~s, ~%, and ~~.
