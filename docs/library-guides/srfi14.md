# Character sets

Use either `(srfi 14)` or `(scheme charset)`; the two libraries expose the
same bindings. Character sets are useful for parsing, tokenization and
Unicode classification.

```scheme
(import (scheme base) (srfi 14))

(define uri-unreserved
  (char-set-union
    (char-set-intersection char-set:ascii char-set:letter+digit)
    (string->char-set "-._~")))

(char-set-contains? uri-unreserved #\~) ; => #t
(char-set-contains? uri-unreserved #\/) ; => #f

(char-set-size char-set:full) ; => 1112064
```

The representation is an immutable sequence of half-open code-point ranges,
so even the full set and its complement are compact. Operations ending in
`!` are functional linear updates (SRFI 14 permits this): always use the
returned set. Iteration visits characters in increasing code-point order,
but portable clients should not rely on ordering.

Predefined sets use the [2019 Unicode definitions](https://srfi.schemers.org/srfi-14/contrib/unicode-2019/CharsetDefs.html).
General categories and case properties follow Python's Unicode database.
The additional Other_Alphabetic ranges are pinned to the Unicode versions
used by supported CPython releases (15.0, 15.1 and 16.0); they are derived
from Unicode's PropList files, with the Unicode license notice in
`ocotillo/runtime/_srfi14_unicode.py`. On other Unicode database versions,
the nearest available older table (or the oldest table) is used.

Like Guile, Ocotillo treats all representable Unicode scalar values as
characters, including currently unassigned ones. Thus
`ucs-range->char-set` uses the same universe as `integer->char` and
`char-set:full`, rather than omitting unassigned but representable scalars
as suggested by the original SRFI wording. It skips surrogate code points
and values above U+10FFFF by default, or raises when the optional error
argument is true. Private-use characters are supported.
