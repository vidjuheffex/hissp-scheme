(define-library (srfi 192)
  (export port-has-port-position? port-position
          port-has-set-port-position!? set-port-position!
          make-i/o-invalid-position-error i/o-invalid-position-error?)
  (import ocotillo.lang.dot_syntax)
  (import (scheme base))
  (begin
    (define port-has-port-position? ocotillo.runtime.ports..has_port_position)
    (define port-position ocotillo.runtime.ports..port_position)
    (define port-has-set-port-position!? ocotillo.runtime.ports..has_set_port_position)
    (define set-port-position! ocotillo.runtime.ports..set_port_position)
    (define make-i/o-invalid-position-error ocotillo.runtime.ports..InvalidPositionError)
    (define i/o-invalid-position-error? ocotillo.runtime.ports..invalid_position_error_q)))
