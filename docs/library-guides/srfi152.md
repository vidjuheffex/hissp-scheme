# Strings

SRFI 152 extends ordinary Scheme strings with bounded searches, splitting,
joining, folds, padding, and more. It uses Unicode character indexes, not byte
offsets. Results are newly allocated mutable strings.

```scheme
(import (scheme base)
        (only (srfi 152) string-split string-join string-contains))

(string-split "a/λ/😀" "/") ; => ("a" "λ" "😀")
(string-join '("a" "λ") "/") ; => "a/λ"
(string-contains "aλ😀" "😀") ; => 2
```

The SRFI extends the comparisons to zero and one argument, and extends
`string-map` to allow callbacks that return strings as well as characters.
Import those names with a prefix or exclude the corresponding R7RS-small
bindings when importing SRFI 152 unprefixed:

```scheme
(import (scheme base) (prefix (srfi 152) s:))
(s:string-map (lambda (c) (string c c)) "ab") ; => "aabb"
```

The existing `(scheme base)` and `(scheme char)` procedures are unchanged.
The reference library's export inventory is followed: it re-exports
`string-append` but does not duplicate the other unmodified base operations.

SRFI 135 immutable texts use the same underlying algorithms with a different
input and result policy. The string library does not accept immutable texts.
