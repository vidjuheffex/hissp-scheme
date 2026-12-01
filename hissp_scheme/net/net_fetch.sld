(define-library (net fetch)
  (export fetch make-request request? request-url request-method request-headers
          make-headers headers? headers-ref headers-values headers->alist
          headers-append! headers-set! headers-delete!
          response? response-url response-status response-status-text response-ok?
          response-redirected? response-headers response-body response-body-used?
          response-bytevector response-text response-json fetch-error?
          fetch-redirect-mode fetch-redirect-limit fetch-max-response-bytes)
  (import (scheme base) (prefix hissp_scheme.runtime.fetch_runtime rt-))
  (begin
    (define fetch-error? rt-fetch-error-q)
    (define fetch-redirect-mode rt-redirect-mode)
    (define fetch-redirect-limit rt-redirect-limit)
    (define fetch-max-response-bytes rt-max-response-bytes)

    (define-record-type <headers>
      (wrap-headers fields mutable) headers?
      (fields header-fields) (mutable mutable-headers?))
    (define (make-headers . init)
      (wrap-headers (apply rt-make-fields init) #t))
    (define (headers-ref headers name)
      (rt-header-ref (header-fields headers) name))
    (define (headers-values headers name)
      (rt-header-values (header-fields headers) name))
    (define (headers->alist headers)
      (rt-header-alist (header-fields headers)))
    (define (editable-fields headers)
      (unless (mutable-headers? headers) (error "fetched response headers are immutable"))
      (header-fields headers))
    (define (headers-append! headers name value)
      (rt-header-append (editable-fields headers) name value))
    (define (headers-set! headers name value)
      (rt-header-set (editable-fields headers) name value))
    (define (headers-delete! headers name)
      (rt-header-delete (editable-fields headers) name))

    (define-record-type <request>
      (new-request url method headers payload) request?
      (url request-url) (method request-method) (headers request-headers)
      (payload request-payload))
    (define (make-request url . init)
      (let ((n (length init)))
        (when (> n 3) (error "make-request takes URL, optional method, headers, and body"))
        (let* ((method (rt-method-name (if (= n 0) "GET" (car init))))
               (fields (if (< n 2) '() (cadr init)))
               (headers (make-headers (if (headers? fields) (headers->alist fields) fields)))
               (body (if (< n 3) #f (list-ref init 2))))
          (when (and (string? body) (not (headers-ref headers "content-type")))
            (headers-set! headers "content-type" "text/plain;charset=UTF-8"))
          (new-request (rt-http-url url) method headers (rt-payload method body)))))

    (define-record-type <response>
      (new-response url status reason redirected headers body) response?
      (url response-url) (status response-status) (reason response-status-text)
      (redirected response-redirected?) (headers response-headers) (body response-body))
    (define (received url status reason redirected fields body)
      (new-response url status reason redirected (wrap-headers fields #f) body))
    (define (fetch input)
      (let ((r (if (request? input) input (make-request input))))
        (rt-send (request-url r) (request-method r) (header-fields (request-headers r))
                 (request-payload r) received)))
    (define (response-ok? r) (<= 200 (response-status r) 299))
    (define (response-body-used? r) (rt-body-used (response-body r)))
    (define (response-bytevector r) (rt-body-bytevector (response-body r)))
    (define (response-text r) (rt-body-text (response-body r)))
    (define (response-json r) (rt-body-json (response-body r)))))
