# Scheme Fetch

`(net fetch)` provides synchronous HTTP(S) requests for Scheme. Its
request, redirect, and response semantics use the
[WHATWG Fetch snapshot of 30 November 2026](https://fetch.spec.whatwg.org/commit-snapshots/d6b1dec85d149401525a3b0f16fe1022a8733218/)
as the comparison baseline.

## Send JSON

```scheme
(import (scheme base) (net fetch) (srfi 180))

(define (save-score url score)
  (let ((out (open-output-string)))
    (json-write (list (cons 'score score)) out)
    (let ((r (fetch url
                `((method . "POST")
                  (headers . (("content-type" . "application/json")))
                  (body . ,(get-output-string out))))))
      (if (response-ok? r)
          (response-json r)
          (error "Score upload failed" (response-status r) (response-text r))))))
```

`response-json` is included with `(net fetch)`. This example imports
`(srfi 180)` to write the outgoing JSON.

## Requests and responses

- `(fetch url-or-request [options])` takes an absolute HTTP(S) URL string or a request
  record. It returns a response record as soon as the final headers arrive.
  Requests default to GET. HTTP statuses, including 404 and 500, are available
  through `response-status`. `response-ok?` recognizes statuses 200 through 299.
  Network and TLS failures raise Scheme exceptions. A failure while reading
  the body reaches the consuming procedure.
- Request and response headers use a headers record with case-insensitive
  names and support for repeated fields. Fetched response headers are
  immutable. Request bodies accept UTF-8 strings, bytevectors, form data, or binary
  input ports. GET and HEAD reject a supplied body.
- `(make-request url [options])` accepts the same options association list
  as `fetch`, but constructs a request without sending it. Unknown and
  duplicate options are errors. The request copies headers and snapshots
  bytevectors and form data. A string body gets a default Content-Type of
  `text/plain;charset=UTF-8`. The caller retains ownership of binary upload
  ports. The transport sets Host, Content-Length and Transfer-Encoding.
- Use `request?`, `request-url`, `request-method`, and `request-headers` to
  inspect requests. Responses provide `response?`, `response-url`,
  `response-redirected?`, `response-status-text`, and `response-headers`.
- `make-headers` accepts an optional association list. `headers-ref` returns
  the combined field value or `#f` when absent. `headers-values` returns
  each value separately. `headers-contains?` tests for presence, even when
  the value is empty. `headers->alist` preserves repeated fields.
  Use `headers?`, `headers-set!`, `headers-append!`, and `headers-delete!`
  to inspect the type or edit request headers.
- Follow redirects by default, up to 20 hops. Support a configurable limit,
  error mode, and manual mode returning the actual redirect response. Apply
  Fetch's method rewriting and removal of credentials on cross-origin
  redirects. For a streamed upload, 303 can discard the body and continue
  with GET. Following the other redirect statuses raises a Fetch error.
- This server-side profile excludes browser CORS enforcement, service
  workers, browser caching, and an automatic cookie store. Manual redirect
  handling and configurable transport limits follow server-side precedents.
  [node-fetch API](https://github.com/node-fetch/node-fetch#api) ·
  [node-fetch differences](https://github.com/node-fetch/node-fetch/blob/main/docs/v3-LIMITS.md) ·
  [Undici compliance](https://github.com/nodejs/undici#specification-compliance)
- In a browser, under Pyodide, urllib3 sends the request through the page.
  The browser enforces CORS, sends its own Accept-Encoding, and follows
  redirects before the response is seen, so the redirect limit, error mode
  and manual mode have no effect there. On the page's main thread the
  request blocks until the whole body has arrived. Live cancellation and
  nonzero timed signals are not supported by this browser adapter.

## Request options

Both constructors take a proper association list with symbol keys.

| Option | Value | Default |
| --- | --- | --- |
| `method` | HTTP method string | `"GET"` |
| `headers` | Headers record or alist | Empty headers |
| `body` | String, bytevector, form data, binary input port, or `#f` | `#f` |
| `signal` | Abort signal or `#f` | `#f` |
| `redirect` | `'follow`, `'manual`, `'error` | `(fetch-redirect-mode)` |
| `redirect-limit` | Nonnegative exact integer | `(fetch-redirect-limit)` |
| `max-response-bytes` | Nonnegative exact integer or `#f` | `(fetch-max-response-bytes)` |

Per-call options override stored request options, which override dynamic
parameter defaults at fetch time. Headers and bodies are replaced rather
than merged. An inherited body retains its one-shot state; replacing it
does not consume the original. The original request's metadata is unchanged.

## URL syntax and origins

Fetch follows the [WHATWG URL Standard, December 8, 2026 revision](https://github.com/whatwg/url/blob/a08ef586d5425254f5555838ab91ef80445b5843/url.bs)
for parsing, serialization, international hostnames, origins and relative
redirect references. It uses the pure-Python `pywhatwgurl` parser.

Initial requests require a URL parseable without a base, with an HTTP or
HTTPS scheme and no nonempty username or password. A validation error
that WHATWG treats as recoverable is not a parse failure. Legacy IPv4
spellings are canonicalized, spaces in paths are escaped, and already
escaped octets need not represent UTF-8. Encoded dot segments participate
in path normalization. IDNA hostnames are converted according to WHATWG URL.
Default ports are omitted; port zero is preserved in metadata but fails
when attempting a network request.

`request-url` includes the serialized fragment. The request target and
`response-url` exclude it. An empty path is serialized as `/`; an
explicit empty query remains distinguishable from an absent query.
Redirects inherit fragments as specified by Fetch. Origins compare
the canonical scheme, host and effective port. Cross-origin redirects
remove Authorization, Cookie and Proxy-Authorization.

The immutable parsed HTTP target is the single source for URL metadata,
origin checks, and connection selection. Pooled connections are used only
when urllib3's encoding step leaves the serialized request target unchanged;
otherwise a direct connection avoids its additional normalization.
Browser networking remains subject to the page's restrictions described above.

## Consuming a body

`request-body` and `response-body` expose a binary port or `#f`. Sending
a request with a body claims it for that send. To repeat a POST, clone it
before the first send. A request with an absent body can be reused.
`request-body-used?`, `request-bytevector`, `request-text`, `request-json`,
and `request-form-data` work like their response counterparts.

Direct port reads and the bytevector, text, and JSON consumers share the
same one-shot body. A whole-body consumer raises if reading has already
started. Reading to EOF releases the connection. Closing a partially read
port discards the remaining response and releases its transport resources.
Whole-body helpers perform that cleanup on errors as well.

Use `response-body-used?` to check consumption, `response-bytevector` to
download bytes, and `response-text` to decode UTF-8. A null body produces
an empty bytevector or string. A JSON parse error satisfies SRFI 180's
`json-error?`. Network, redirect-policy, decoded-size, and consumed-body
failures satisfy `fetch-error?`.

`response-json` is available with the single `(net fetch)` import. It consumes
the complete decoded body, applies Fetch UTF-8 decoding (including initial BOM
handling), and returns the SRFI 180 representation. Empty input, a second
top-level value, or trailing non-whitespace raises a JSON error. Content-Type
does not gate parsing. Standalone `json-read` deliberately leaves subsequent
input on its port. To send JSON, serialize a Scheme value with `json-write`
and set the request Content-Type to `application/json`.

## Cloning and cancellation

`(request-clone r)` and `(response-clone r)` preserve metadata and give each
copy an independently readable body. Request headers are copied. Stream
cloning is lazy, so cloning a response returns before the server finishes
sending it. A slower reader buffers the bytes its sibling has read. Close
an unused branch to release its buffer. Cloning a used or closed body raises
a Fetch error. [Fetch body cloning](https://fetch.spec.whatwg.org/#concept-body-clone)

```scheme
(import (scheme base) (net fetch) (concurrency futures))

(define controller (make-abort-controller))
(define download
  (future
    (response-text (fetch level-url `((signal . ,(abort-controller-signal controller)))))))

;; When the player leaves the loading screen:
(abort! controller)
(guard (e ((abort-error? e) 'cancelled)) (touch download))
```

A signal can govern several requests, their redirects, and their cloned
responses. `abort!` is idempotent and wakes blocked HTTP readers, including
ones waiting for response headers. Aborting during DNS or TLS setup releases
the caller while the connector finishes and closes. Signalled requests use
a dedicated connection; neither signalled nor ordinary native requests
impose a separate fixed connection deadline. Caller-owned upload ports govern
their own blocking reads. An abort error also satisfies `fetch-error?`. Use `abort-controller?`, `abort-signal?`, and
`abort-signal-aborted?` to inspect these objects. `request-signal` returns
the attached signal or `#f`. An explicit signal passed to `fetch` applies
to that call.

`(abort-signal-timeout seconds)` creates a deadline using monotonic elapsed
time. Fractional nonnegative seconds are allowed, and zero returns an
already-aborted signal. The deadline begins at signal creation, covers
redirects and body consumption, and raises a condition satisfying
`timeout-error?`, `abort-error?` and `fetch-error?`.

```scheme
(define controller (make-abort-controller))
(define signal
  (abort-signal-any
    (list (abort-controller-signal controller)
          (abort-signal-timeout 5))))

(guard (e ((timeout-error? e) 'timed-out)
          ((abort-error? e) 'cancelled))
  (response-json (fetch url `((signal . ,signal)))))
```

`abort-signal-any` combines a proper list of signals. The first abort
determines the cause; if several are already aborted, the first in list
order wins. Cancelling one does not cancel the other inputs. An empty
list produces a signal that never aborts.

## Form data

```scheme
(define form (make-form-data))
(form-data-append! form "level" "four")
(form-data-append! form "asset" (make-form-file "tiles.bin" tile-bytes))
(define uploaded (fetch upload-url `((method . "POST") (body . ,form))))
```

Pass a form as the request body to generate a multipart Content-Type with
its matching boundary. Do not supply a Content-Type header with a form-data
body or change the generated header before sending the request.
`form-data-append!` preserves duplicate names.
`form-data-set!` replaces all entries for a name at its first position,
and `form-data-delete!` removes them. `form-data-ref` returns the first
value or `#f`. `form-data-values` returns all values for a name and
`form-data->alist` returns all entries in order.

`(make-form-file filename bytevector [media-type])` snapshots the bytes.
Its media type defaults to `application/octet-stream`; a supplied media type
must have valid HTTP syntax and printable ASCII characters. Read files with
`form-file-name`, `form-file-type`, and `form-file-bytevector`. Use
`form-file?` and `form-data?` to distinguish these values.

`response-form-data` and `request-form-data` consume the body and use its
Content-Type to parse multipart or URL-encoded forms. Text fields decode
as UTF-8. URL-encoded forms split the original bytes into fields, replace
plus signs with spaces, and percent-decode names and values before UTF-8
decoding with replacement (without stripping a BOM), as required by WHATWG
URL. File fields preserve their bytes. Generated boundaries are checked against
the parts. As with HTML multipart encoding, literal percent sequences
`%22`, `%0D` and `%0A` in names and filenames are ambiguous with
escaped quotes and line endings. The decoder interprets these as escapes;
use manually encoded bytes when exact handling of such names is needed.

## Transport and concurrency

The adapter uses urllib3 with TLS certificate verification, streaming
gzip/deflate decoding, and explicit handling of redirects and connection
cleanup. Connections are selected from immutable WHATWG HTTP targets,
without silently rewriting their origin-form request target. Three Scheme
parameters apply to each new fetch:

| Parameter | Default | Values |
| --- | --- | --- |
| `fetch-redirect-mode` | `'follow` | `'follow`, `'manual`, `'error` |
| `fetch-redirect-limit` | `20` | Nonnegative integer |
| `fetch-max-response-bytes` | `#f` | Nonnegative integer, or `#f` for unlimited |

The response captures the byte limit at fetch time. Both direct port reads
and whole-body helpers count bytes after decompression. Native transport
decodes gzip (including concatenated members) and zlib-wrapped deflate,
including supported coding chains; an unsupported chain remains encoded.
Malformed or incomplete compressed streams raise a Fetch error. Received
Content-Length and Content-Encoding headers are not rewritten. Interim
HTTP statuses are skipped, and protocol upgrades are unsupported.

Native HTTP/1.1 validates message framing before exposing the response.
Identical Content-Length values are accepted (including a combined list);
invalid or conflicting lengths, simultaneous Content-Length and
Transfer-Encoding, and unsupported transfer codings for a response body
raise a Fetch error. Chunked bodies require valid chunk sizes, extensions,
CRLF delimiters and a complete trailer section. Trailers are discarded,
not merged into response headers. Received header values have surrounding
spaces and tabs removed, and obsolete folded lines are unfolded.

```scheme
(define (download-asset url max-bytes)
  (parameterize ((fetch-max-response-bytes max-bytes))
    (response-bytevector (fetch url))))
```

The Scheme integration suite uses loopback HTTP servers to exercise these
behaviors, including credential removal when the origin changes.
[urllib3 streaming](https://urllib3.readthedocs.io/en/stable/advanced-usage.html#streaming-and-i-o) ·
[Fetch conformance tests](https://github.com/web-platform-tests/wpt/tree/master/fetch)

The call and subsequent port reads are synchronous. With `(concurrency futures)`,
`(async (response-json (fetch url)))` runs both on a new SRFI 18 thread.
Use `await` to retrieve the result; polling with `future-ready?` is optional
and useful in frame callbacks or GUI event loops.

```scheme
(import (scheme base) (net fetch) (concurrency futures))

(define job (future (response-json (fetch url))))
(define data (await job))

;; Optionally limit how long to wait for a result:
(define loading (future (response-json (fetch url))))
(define status (await loading 0.1 'pending))

;; Defer the request until its result is needed:
(define deferred (future (response-json (fetch url)) 'lazy))
(define deferred-data (await deferred))
```

A timeout returns the supplied fallback (default `#f`) without cancelling
an HTTP request. A later wait can still retrieve the result. The timeout
can be a relative number of seconds, an absolute SRFI 18 time object, or
`#f` to wait indefinitely. Use an abort controller to cancel the request.

Futures are eager by default. A lazy future does not initiate the request until
`await`, `touch`, or `await-all` demands it. Both scheduling policies inherit
parameter bindings at creation time, so per-request settings can surround the
creation of the future.

```scheme
(import (scheme base) (net fetch) (concurrency futures))

(define (fetch-three url-a url-b url-c)
  (await-all (list (async (fetch url-a))
                   (async (fetch url-b))
                   (async (fetch url-c)))))
```

The result is a list of responses in URL order. At this point each request
has its response headers. To read the bodies concurrently too, put the body
reader inside each `async`. If a task fails, `await-all` raises its error
when it reaches that task. The other tasks continue running. If the list
contains lazy futures, `await-all` starts all of them before waiting for the
results in order.
