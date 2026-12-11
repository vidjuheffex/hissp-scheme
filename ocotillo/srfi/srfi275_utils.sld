;; SRFI 275: utils.
(define-library (srfi 275 utils)
  (export encode-string decode-string user-settable? host-settable? port-settable?
          path-settable?)
  (import (only (scheme base) define)
          ocotillo.lang.dot_syntax)
  (begin
    (define encode-string ocotillo.runtime.srfi275_components..encode_string)
    (define decode-string ocotillo.runtime.srfi275_components..decode_string)
    (define user-settable? ocotillo.runtime.srfi275_runtime..user_settable_q)
    (define host-settable? ocotillo.runtime.srfi275_runtime..host_settable_q)
    (define port-settable? ocotillo.runtime.srfi275_runtime..port_settable_q)
    (define path-settable? ocotillo.runtime.srfi275_runtime..path_settable_q)))
