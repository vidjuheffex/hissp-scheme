# SRFI 180

`(srfi 180)` reads and writes JSON. Objects become association lists with
symbol keys, arrays become vectors, and JSON null is the symbol `null`.
`json-read` consumes one value from a textual port or character generator.
`json-generator` and `json-fold` can process large arrays incrementally.
Object keys in the event stream are strings. Both the event stream and the
association list preserve the order of repeated keys.

```scheme
(import (scheme base) (srfi 180))
(define input (open-input-string "{\"level\":4} [true,null]"))
(cdr (assq 'level (json-read input)))  ; => 4
(json-read input)                     ; => #(#t null)
```

`json-write` validates the whole value before writing to a textual port or
character/string accumulator. Use `json-accumulator` to write a stream of
events. The input parameters `json-number-of-character-limit` and
`json-nesting-depth-limit` default to `+inf.0`.
Integers are exact. Fractional and exponent literals use finite Python floats.
`json-lines-read` reads one JSON value per line. `json-sequence-read` reads
RS-delimited RFC 7464 records and resumes at the next RS after malformed input.
