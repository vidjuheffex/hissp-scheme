;; SRFI 275: normalize.
(define-library (srfi 275 normalize)
  (export normalize-uri normalize-uri-case normalize-uri-escape normalize-uri-path
          resolve-uri relativize-uri normalize-iri normalize-iri-case normalize-iri-escape
          normalize-iri-path resolve-iri relativize-iri iri->uri uri->iri)
  (import (only (scheme base) define)
          ocotillo.lang.dot_syntax)
  (begin
    (define normalize-uri ocotillo.runtime.srfi275_runtime..uri_normalize)
    (define normalize-uri-case ocotillo.runtime.srfi275_runtime..uri_normalize_case)
    (define normalize-uri-escape ocotillo.runtime.srfi275_runtime..uri_normalize_escape)
    (define normalize-uri-path ocotillo.runtime.srfi275_runtime..uri_normalize_path)
    (define resolve-uri ocotillo.runtime.srfi275_runtime..uri_resolve)
    (define relativize-uri ocotillo.runtime.srfi275_runtime..uri_relativize)
    (define normalize-iri ocotillo.runtime.srfi275_runtime..iri_normalize)
    (define normalize-iri-case ocotillo.runtime.srfi275_runtime..iri_normalize_case)
    (define normalize-iri-escape ocotillo.runtime.srfi275_runtime..iri_normalize_escape)
    (define normalize-iri-path ocotillo.runtime.srfi275_runtime..iri_normalize_path)
    (define resolve-iri ocotillo.runtime.srfi275_runtime..iri_resolve)
    (define relativize-iri ocotillo.runtime.srfi275_runtime..iri_relativize)
    (define iri->uri ocotillo.runtime.srfi275_runtime..iri_to_uri)
    (define uri->iri ocotillo.runtime.srfi275_runtime..uri_to_iri)))
