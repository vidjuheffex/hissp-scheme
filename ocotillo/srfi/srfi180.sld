;;> JSON objects become association lists with symbol keys, arrays become vectors, and JSON null is the symbol \code{null}. Object keys in the event stream are strings. Both the event stream and association lists preserve repeated keys in order. Integers are exact; fractional and exponent literals use finite Python floats.
;;>
;;> \code{json-read} consumes one value from a textual port or character generator. \code{json-generator} and \code{json-fold} support incremental processing. \code{json-write} validates the whole value before writing to a textual port or character/string accumulator; use \code{json-accumulator} to stream events. The input parameters \code{json-number-of-character-limit} and \code{json-nesting-depth-limit} default to \code{+inf.0}.
;;>
;;> \code{json-lines-read} reads one JSON value per line. \code{json-sequence-read} handles RS-delimited RFC 7464 records and resumes at the next RS after malformed input.
;;>
;;> \codeblock|{
;;> (import (scheme base) (srfi 180))
;;> (define input (open-input-string "{\"level\":4} [true,null]"))
;;> (cdr (assq 'level (json-read input)))  ; => 4
;;> (json-read input)                     ; => #(#t null)
;;> }|
(define-library (srfi 180)
  (export json-null? json-error? json-error-reason
          json-number-of-character-limit json-nesting-depth-limit
          json-generator json-fold json-read json-lines-read json-sequence-read
          json-accumulator json-write)
  (import (scheme base)
          (rename (only ocotillo.runtime.srfi180_runtime json-null-q json-error-q)
                  (json-null-q json-null?) (json-error-q json-error?))
          (only ocotillo.runtime.srfi180_runtime
                json-error-reason json-number-of-character-limit json-nesting-depth-limit
                json-generator json-fold json-read json-lines-read json-sequence-read
                json-accumulator json-write)))
