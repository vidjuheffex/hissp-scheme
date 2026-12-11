# Immutable texts

SRFI 135 defines an immutable type distinct from Scheme strings. Use
`(srfi 135)`, `(srfi 135 texts)`, or the R7RS-large `(scheme text)`
library; their bindings are identical.

```scheme
(import (scheme base) (scheme text))

(define txt (string->text "aλ😀"))
(text? txt)              ; => #t
(string? txt)            ; => #f
(text-length txt)        ; => 3
(text-ref txt 2)         ; => #\x1f600
(textual=? txt "aλ😀")   ; => #t
(textual->string txt)    ; => "aλ😀"
```

`textual-*` operations accept strings and texts; constructors and text-valued
operations return immutable texts. Conversion to and from mutable Scheme
strings, lists, vectors, and bytevectors does not expose mutable backing
storage. Internally, native Python Unicode strings provide constant-time
text length and indexing. Whole-text `subtext` returns its input; proper
subtexts use native slices instead of retaining potentially large backing
strings. `textual-copy` returns a distinct text.

UTF-8 and UTF-16 conversions validate encoding and ranges. `textual->utf16`
uses big-endian UTF-16 with a BOM; `utf16->text` recognizes either BOM and
defaults to big-endian without one. Explicit-endian conversions preserve an
input BOM as a character. UTF-16 byte offsets must be even.

Case conversions use Unicode full, locale-independent mappings.
Title-casing uses default Unicode word breaks (UAX #29) rather than Python's
different `str.title()` word segmentation. The property tables are pinned to
the Unicode versions of supported CPython releases (15.0, 15.1, and 16.0).
Their Unicode license and source hashes are preserved in
`ocotillo/runtime/_word_break_data.py`.

`equal?` compares two texts by their contents but does not equate a text
with a string. `display` emits the characters directly; `write` produces
an opaque text representation. The optional recommended guillemet-delimited
literal syntax is not implemented; use `string->text` for portable literals.
