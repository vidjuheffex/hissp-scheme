(define-library (net fetch)
  (export fetch make-request request? request-url request-method request-headers
          request-clone request-body request-body-used? request-bytevector
          request-text request-json request-form-data request-signal
          make-abort-controller abort-controller? abort-controller-signal abort!
          abort-signal? abort-signal-aborted? abort-signal-timeout abort-signal-any
          abort-error? timeout-error?
          make-form-data form-data? form-data-append! form-data-set! form-data-delete!
          form-data-ref form-data-values form-data->alist
          make-form-file form-file? form-file-name form-file-type form-file-bytevector
          make-headers headers? headers-ref headers-values headers-contains? headers->alist
          headers-append! headers-set! headers-delete!
          response? response-url response-status response-status-text response-ok?
          response-redirected? response-headers response-body response-body-used?
          response-bytevector response-text response-json response-form-data response-clone fetch-error?
          fetch-redirect-mode fetch-redirect-limit fetch-max-response-bytes)
  (import (scheme base) (only builtins isinstance getattr bytearray)
          (prefix ocotillo.runtime.fetch_abort abort-)
          (prefix ocotillo.runtime.fetch_form form-)
          (prefix ocotillo.runtime.fetch_runtime rt-))
  (begin
    (define fetch-error? rt-fetch-error-q)
    (define fetch-redirect-mode rt-redirect-mode)
    (define fetch-redirect-limit rt-redirect-limit)
    (define fetch-max-response-bytes rt-max-response-bytes)

    (define-record-type <abort-controller>
      (wrap-controller signal) abort-controller? (signal abort-controller-signal))
    (define (make-abort-controller) (wrap-controller (abort-AbortSignal)))
    (define (abort-signal? obj) (isinstance obj abort-AbortSignal))
    (define (checked-signal signal)
      (when (and signal (not (abort-signal? signal))) (error "expected an abort signal"))
      signal)
    (define (abort-error? obj) (isinstance obj abort-AbortError))
    (define (timeout-error? obj) (isinstance obj abort-TimeoutError))
    (define abort-signal-timeout abort-timeout-signal)
    (define abort-signal-any abort-any-signal)
    (define (abort! controller) ((getattr (abort-controller-signal controller) "abort")))
    (define (abort-signal-aborted? signal) (getattr signal "aborted"))

    (define make-form-data form-FormData)
    (define (form-data? obj) (isinstance obj form-FormData))
    (define form-data-append! (getattr form-FormData "append"))
    (define form-data-set! (getattr form-FormData "set"))
    (define form-data-delete! (getattr form-FormData "delete"))
    (define form-data-ref (getattr form-FormData "get"))
    (define form-data-values (getattr form-FormData "values"))
    (define form-data->alist (getattr form-FormData "alist"))
    (define make-form-file form-FormFile)
    (define (form-file? obj) (isinstance obj form-FormFile))
    (define (form-file-name file) (getattr file "name"))
    (define (form-file-type file) (getattr file "content_type"))
    (define (form-file-bytevector file) (bytearray (getattr file "data")))

    (define-record-type <headers>
      (wrap-headers fields mutable) headers?
      (fields header-fields) (mutable mutable-headers?))
    (define (make-headers . init)
      (wrap-headers (apply rt-make-fields init) #t))
    (define (headers-ref headers name)
      (rt-header-ref (header-fields headers) name))
    (define (headers-values headers name)
      (rt-header-values (header-fields headers) name))
    (define (headers-contains? headers name)
      (rt-header-contains (header-fields headers) name))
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

    ;; Validate the complete list before constructing or claiming any body.
    (define option-keys
      '(method headers body signal redirect redirect-limit max-response-bytes))
    (define configuration-keys '(redirect redirect-limit max-response-bytes))
    (define (checked-options args)
      (when (> (length args) 1)
        (error "expected one optional Fetch options association list"))
      (let ((options (if (null? args) '() (car args))))
        (unless (list? options) (error "expected a proper Fetch options list"))
        (let loop ((rest options) (seen '()))
          (unless (null? rest)
            (let ((entry (car rest)))
              (unless (and (pair? entry) (memq (car entry) option-keys))
                (error "unknown or malformed Fetch option" entry))
              (when (memq (car entry) seen)
                (error "duplicate Fetch option" (car entry)))
              (loop (cdr rest) (cons (car entry) seen)))))
        options))
    (define (option options key default)
      (let ((entry (assq key options)))
        (if entry (cdr entry) default)))
    (define (configuration options previous)
      (let loop ((keys configuration-keys))
        (if (null? keys) '()
            (let* ((key (car keys))
                   (entry (or (assq key options) (assq key previous))))
              (if entry
                  (cons (cons key (rt-validate-configuration key (cdr entry)))
                        (loop (cdr keys)))
                  (loop (cdr keys)))))))

    (define-record-type <request>
      (new-request target method headers body signal config) request?
      (target request-target) (method request-method) (headers request-headers)
      (body request-body) (signal request-signal) (config request-config))
    (define (request-url r) (rt-http-url-string (request-target r)))

    (define (build-request target previous options)
      (let* ((method (rt-method-name
                       (option options 'method
                         (if previous (request-method previous) "GET"))))
             (fields (option options 'headers
                       (if previous (request-headers previous) '())))
             (headers (make-headers (if (headers? fields) (headers->alist fields) fields)))
             (signal (checked-signal
                       (option options 'signal (if previous (request-signal previous) #f))))
             (config (configuration options
                       (if previous (request-config previous) '())))
             (body (if (or (not previous) (assq 'body options))
                       (rt-payload method (option options 'body #f) (header-fields headers))
                       (request-body previous))))
        (rt-validate-payload method body (header-fields headers))
        (new-request target method headers body signal config)))
    (define (make-request url . init)
      (build-request (rt-parse-http-url url) #f (checked-options init)))
    (define (request-clone r)
      (new-request (request-target r) (request-method r)
                   (make-headers (headers->alist (request-headers r)))
                   (rt-clone-body (request-body r)) (request-signal r) (request-config r)))
    (define (request-body-used? r) (rt-body-used (request-body r)))
    (define (request-bytevector r) (rt-body-bytevector (request-body r)))
    (define (request-text r) (rt-body-text (request-body r)))
    (define (request-json r) (rt-body-json (request-body r)))
    (define (request-form-data r)
      (rt-body-form (request-body r) (header-fields (request-headers r))))

    (define-record-type <response>
      (new-response url status reason redirected headers body) response?
      (url response-url) (status response-status) (reason response-status-text)
      (redirected response-redirected?) (headers response-headers) (body response-body))
    (define (received url status reason redirected fields body)
      (new-response url status reason redirected (wrap-headers fields #f) body))
    (define (fetch input . init)
      (let* ((options (checked-options init))
             (r (if (request? input)
                    (build-request (request-target input) input options)
                    (build-request (rt-parse-http-url input) #f options)))
             (config (request-config r)))
        (rt-send (request-target r) (request-method r) (header-fields (request-headers r))
                 (request-body r) (request-signal r) received
                 (option config 'redirect (fetch-redirect-mode))
                 (option config 'redirect-limit (fetch-redirect-limit))
                 (option config 'max-response-bytes (fetch-max-response-bytes)))))
    (define (response-clone r)
      (new-response (response-url r) (response-status r) (response-status-text r)
                    (response-redirected? r) (response-headers r) (rt-clone-body (response-body r))))
    (define (response-ok? r) (<= 200 (response-status r) 299))
    (define (response-body-used? r) (rt-body-used (response-body r)))
    (define (response-bytevector r) (rt-body-bytevector (response-body r)))
    (define (response-text r) (rt-body-text (response-body r)))
    (define (response-json r) (rt-body-json (response-body r)))
    (define (response-form-data r)
      (rt-body-form (response-body r) (header-fields (response-headers r))))))
