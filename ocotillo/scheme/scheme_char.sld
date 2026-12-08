;; R7RS `(scheme char)` library.

(define-library (scheme char)
  (export char-alphabetic?
          char-numeric?
          char-whitespace?
          char-upper-case?
          char-lower-case?
          digit-value
          char-upcase
          char-downcase
          char-foldcase
          string-upcase
          string-downcase
          string-foldcase
          char-ci=?
          char-ci<?
          char-ci>?
          char-ci<=?
          char-ci>=?
          string-ci=?
          string-ci<?
          string-ci>?
          string-ci<=?
          string-ci>=?)
  (import ocotillo.lang.dot_syntax)
  (import (scheme base))
  (begin
    (define char-alphabetic? ocotillo.runtime.string_runtime..char_alphabetic_q)
    (define char-numeric? ocotillo.runtime.string_runtime..char_numeric_q)
    (define char-whitespace? ocotillo.runtime.string_runtime..char_whitespace_q)
    (define char-upper-case? ocotillo.runtime.string_runtime..char_upper_case_q)
    (define char-lower-case? ocotillo.runtime.string_runtime..char_lower_case_q)
    (define digit-value ocotillo.runtime.string_runtime..digit_value)
    (define char-upcase ocotillo.runtime.string_runtime..char_upcase)
    (define char-downcase ocotillo.runtime.string_runtime..char_downcase)
    (define char-foldcase ocotillo.runtime.string_runtime..char_foldcase)
    (define string-upcase ocotillo.runtime.string_runtime..string_upcase)
    (define string-downcase ocotillo.runtime.string_runtime..string_downcase)
    (define string-foldcase ocotillo.runtime.string_runtime..string_foldcase)
    (define char-ci=? ocotillo.runtime.string_runtime..char_ci_eq_q)
    (define char-ci<? ocotillo.runtime.string_runtime..char_ci_lt_q)
    (define char-ci>? ocotillo.runtime.string_runtime..char_ci_gt_q)
    (define char-ci<=? ocotillo.runtime.string_runtime..char_ci_le_q)
    (define char-ci>=? ocotillo.runtime.string_runtime..char_ci_ge_q)
    (define string-ci=? ocotillo.runtime.string_runtime..string_ci_eq_q)
    (define string-ci<? ocotillo.runtime.string_runtime..string_ci_lt_q)
    (define string-ci>? ocotillo.runtime.string_runtime..string_ci_gt_q)
    (define string-ci<=? ocotillo.runtime.string_runtime..string_ci_le_q)
    (define string-ci>=? ocotillo.runtime.string_runtime..string_ci_ge_q)))
