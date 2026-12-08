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
