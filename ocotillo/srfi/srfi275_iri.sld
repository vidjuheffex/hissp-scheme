;; SRFI 275: iri.
(define-library (srfi 275 iri)
  (export iri? non-relative-iri? relative-iri? rfc3987-absolute-iri? iri=? empty-iri
          string->iri string->non-relative-iri string->rfc3987-absolute-iri get-iri
          get-non-relative-iri get-rfc3987-absolute-iri iri->string iri-scheme
          update-iri-scheme iri-user update-iri-user iri-host update-iri-host iri-port
          update-iri-port iri-path update-iri-path iri-query update-iri-query iri-fragment
          update-iri-fragment iri-authority update-iri-authority iri-username+password
          iri-path-segment-ref iri-path-segment-update char-set:iri char-set:iri-unreserved
          char-set:iri-userinfo char-set:iri-reg-name char-set:iri-segment
          char-set:iri-query char-set:iri-fragment char-set:ucschar char-set:iri-private
          char-set:gen-delims char-set:sub-delims char-set:reserved char-set:scheme)
  (import (only (scheme base) define)
          ocotillo.lang.dot_syntax
          (only (srfi 275 uri) char-set:gen-delims char-set:sub-delims char-set:reserved char-set:scheme))
  (begin
    (define iri? ocotillo.runtime.srfi275_runtime..iri_predicate)
    (define non-relative-iri? ocotillo.runtime.srfi275_runtime..iri_nonrelative)
    (define relative-iri? ocotillo.runtime.srfi275_runtime..iri_relative)
    (define rfc3987-absolute-iri? ocotillo.runtime.srfi275_runtime..iri_absolute)
    (define iri=? ocotillo.runtime.srfi275_runtime..iri_equal)
    (define empty-iri ocotillo.runtime.srfi275_runtime..iri_empty)
    (define string->iri ocotillo.runtime.srfi275_runtime..iri_parse)
    (define string->non-relative-iri ocotillo.runtime.srfi275_runtime..iri_parse_nonrelative)
    (define string->rfc3987-absolute-iri ocotillo.runtime.srfi275_runtime..iri_parse_absolute)
    (define get-iri ocotillo.runtime.srfi275_runtime..iri_get)
    (define get-non-relative-iri ocotillo.runtime.srfi275_runtime..iri_get_nonrelative)
    (define get-rfc3987-absolute-iri ocotillo.runtime.srfi275_runtime..iri_get_absolute)
    (define iri->string ocotillo.runtime.srfi275_runtime..iri_to_string)
    (define iri-scheme ocotillo.runtime.srfi275_runtime..iri_scheme)
    (define update-iri-scheme ocotillo.runtime.srfi275_runtime..iri_update_scheme)
    (define iri-user ocotillo.runtime.srfi275_runtime..iri_user)
    (define update-iri-user ocotillo.runtime.srfi275_runtime..iri_update_user)
    (define iri-host ocotillo.runtime.srfi275_runtime..iri_host)
    (define update-iri-host ocotillo.runtime.srfi275_runtime..iri_update_host)
    (define iri-port ocotillo.runtime.srfi275_runtime..iri_port)
    (define update-iri-port ocotillo.runtime.srfi275_runtime..iri_update_port)
    (define iri-path ocotillo.runtime.srfi275_runtime..iri_path)
    (define update-iri-path ocotillo.runtime.srfi275_runtime..iri_update_path)
    (define iri-query ocotillo.runtime.srfi275_runtime..iri_query)
    (define update-iri-query ocotillo.runtime.srfi275_runtime..iri_update_query)
    (define iri-fragment ocotillo.runtime.srfi275_runtime..iri_fragment)
    (define update-iri-fragment ocotillo.runtime.srfi275_runtime..iri_update_fragment)
    (define iri-authority ocotillo.runtime.srfi275_runtime..iri_authority)
    (define update-iri-authority ocotillo.runtime.srfi275_runtime..iri_update_authority)
    (define iri-username+password ocotillo.runtime.srfi275_runtime..iri_username_password)
    (define iri-path-segment-ref ocotillo.runtime.srfi275_runtime..iri_segment_ref)
    (define iri-path-segment-update ocotillo.runtime.srfi275_runtime..iri_segment_update)
    (define char-set:iri ocotillo.runtime.srfi275_components..IRI)
    (define char-set:iri-unreserved ocotillo.runtime.srfi275_components..IRI_UNRESERVED)
    (define char-set:iri-userinfo ocotillo.runtime.srfi275_components..IRI_USERINFO)
    (define char-set:iri-reg-name ocotillo.runtime.srfi275_components..IRI_REG_NAME)
    (define char-set:iri-segment ocotillo.runtime.srfi275_components..IRI_SEGMENT)
    (define char-set:iri-query ocotillo.runtime.srfi275_components..IRI_QUERY)
    (define char-set:iri-fragment ocotillo.runtime.srfi275_components..IRI_FRAGMENT)
    (define char-set:ucschar ocotillo.runtime.srfi275_components..UCSCHAR)
    (define char-set:iri-private ocotillo.runtime.srfi275_components..IRI_PRIVATE)))
