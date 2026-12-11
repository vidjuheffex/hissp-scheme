;; SRFI 275: uri.
(define-library (srfi 275 uri)
  (export uri? non-relative-uri? relative-uri? rfc3986-absolute-uri? uri=? empty-uri
          string->uri string->non-relative-uri string->rfc3986-absolute-uri get-uri
          get-non-relative-uri get-rfc3986-absolute-uri uri->string uri-scheme
          update-uri-scheme uri-user update-uri-user uri-host update-uri-host uri-port
          update-uri-port uri-path update-uri-path uri-query update-uri-query uri-fragment
          update-uri-fragment uri-authority update-uri-authority uri-username+password
          uri-path-segment-ref uri-path-segment-update char-set:uri char-set:uri-unreserved
          char-set:uri-userinfo char-set:uri-reg-name char-set:uri-segment
          char-set:uri-query char-set:uri-fragment char-set:gen-delims char-set:sub-delims
          char-set:reserved char-set:scheme)
  (import (only (scheme base) define)
          ocotillo.lang.dot_syntax)
  (begin
    (define uri? ocotillo.runtime.srfi275_runtime..uri_predicate)
    (define non-relative-uri? ocotillo.runtime.srfi275_runtime..uri_nonrelative)
    (define relative-uri? ocotillo.runtime.srfi275_runtime..uri_relative)
    (define rfc3986-absolute-uri? ocotillo.runtime.srfi275_runtime..uri_absolute)
    (define uri=? ocotillo.runtime.srfi275_runtime..uri_equal)
    (define empty-uri ocotillo.runtime.srfi275_runtime..uri_empty)
    (define string->uri ocotillo.runtime.srfi275_runtime..uri_parse)
    (define string->non-relative-uri ocotillo.runtime.srfi275_runtime..uri_parse_nonrelative)
    (define string->rfc3986-absolute-uri ocotillo.runtime.srfi275_runtime..uri_parse_absolute)
    (define get-uri ocotillo.runtime.srfi275_runtime..uri_get)
    (define get-non-relative-uri ocotillo.runtime.srfi275_runtime..uri_get_nonrelative)
    (define get-rfc3986-absolute-uri ocotillo.runtime.srfi275_runtime..uri_get_absolute)
    (define uri->string ocotillo.runtime.srfi275_runtime..uri_to_string)
    (define uri-scheme ocotillo.runtime.srfi275_runtime..uri_scheme)
    (define update-uri-scheme ocotillo.runtime.srfi275_runtime..uri_update_scheme)
    (define uri-user ocotillo.runtime.srfi275_runtime..uri_user)
    (define update-uri-user ocotillo.runtime.srfi275_runtime..uri_update_user)
    (define uri-host ocotillo.runtime.srfi275_runtime..uri_host)
    (define update-uri-host ocotillo.runtime.srfi275_runtime..uri_update_host)
    (define uri-port ocotillo.runtime.srfi275_runtime..uri_port)
    (define update-uri-port ocotillo.runtime.srfi275_runtime..uri_update_port)
    (define uri-path ocotillo.runtime.srfi275_runtime..uri_path)
    (define update-uri-path ocotillo.runtime.srfi275_runtime..uri_update_path)
    (define uri-query ocotillo.runtime.srfi275_runtime..uri_query)
    (define update-uri-query ocotillo.runtime.srfi275_runtime..uri_update_query)
    (define uri-fragment ocotillo.runtime.srfi275_runtime..uri_fragment)
    (define update-uri-fragment ocotillo.runtime.srfi275_runtime..uri_update_fragment)
    (define uri-authority ocotillo.runtime.srfi275_runtime..uri_authority)
    (define update-uri-authority ocotillo.runtime.srfi275_runtime..uri_update_authority)
    (define uri-username+password ocotillo.runtime.srfi275_runtime..uri_username_password)
    (define uri-path-segment-ref ocotillo.runtime.srfi275_runtime..uri_segment_ref)
    (define uri-path-segment-update ocotillo.runtime.srfi275_runtime..uri_segment_update)
    (define char-set:uri ocotillo.runtime.srfi275_components..URI)
    (define char-set:uri-unreserved ocotillo.runtime.srfi275_components..URI_UNRESERVED)
    (define char-set:uri-userinfo ocotillo.runtime.srfi275_components..URI_USERINFO)
    (define char-set:uri-reg-name ocotillo.runtime.srfi275_components..URI_REG_NAME)
    (define char-set:uri-segment ocotillo.runtime.srfi275_components..URI_SEGMENT)
    (define char-set:uri-query ocotillo.runtime.srfi275_components..URI_QUERY)
    (define char-set:uri-fragment ocotillo.runtime.srfi275_components..URI_FRAGMENT)
    (define char-set:gen-delims ocotillo.runtime.srfi275_components..GEN_DELIMS)
    (define char-set:sub-delims ocotillo.runtime.srfi275_components..SUB_DELIMS)
    (define char-set:reserved ocotillo.runtime.srfi275_components..RESERVED)
    (define char-set:scheme ocotillo.runtime.srfi275_components..SCHEME)))
