# (scheme box)

`(scheme box)` provides SRFI 111's `box`, `box?`, `unbox`, and `set-box!`.
Boxes are fresh mutable single-value records with distinct identity; mutation is
visible through aliases. SRFI 111 does not require `#&` reader syntax, which
this library does not add.
