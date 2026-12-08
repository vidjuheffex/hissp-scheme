;; R7RS `(scheme inexact)` library.

(define-library (scheme inexact)
  (export exp log sin cos tan asin acos atan sqrt finite? infinite? nan?)
  (import ocotillo.lang.dot_syntax)
  (import (scheme base))
  (begin
    (define exp ocotillo.runtime.base_runtime..exp)
    (define log ocotillo.runtime.base_runtime..log)
    (define sin ocotillo.runtime.base_runtime..sin)
    (define cos ocotillo.runtime.base_runtime..cos)
    (define tan ocotillo.runtime.base_runtime..tan)
    (define asin ocotillo.runtime.base_runtime..asin)
    (define acos ocotillo.runtime.base_runtime..acos)
    (define atan ocotillo.runtime.base_runtime..atan)
    (define sqrt ocotillo.runtime.base_runtime..sqrt)
    (define finite? ocotillo.runtime.base_runtime..finite_q)
    (define infinite? ocotillo.runtime.base_runtime..infinite_q)
    (define nan? ocotillo.runtime.base_runtime..nan_q)))
