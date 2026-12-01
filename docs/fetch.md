# Scheme Fetch

`(net fetch)` is the synchronous HTTP(S) MVP shipped with hissp-scheme. Its
request, redirect, and response semantics use the
[WHATWG Fetch snapshot of 30 November 2026](https://fetch.spec.whatwg.org/commit-snapshots/d6b1dec85d149401525a3b0f16fe1022a8733218/)
as the comparison baseline. Cancellation, cloning, and multipart form data
are follow-up work.

## Send JSON

```scheme
(import (scheme base) (net fetch) (srfi 180))

(define (save-score url score)
  (let ((out (open-output-string)))
    (json-write (list (cons 'score score)) out)
    (let ((r (fetch (make-request url "POST"
                     '(("content-type" . "application/json"))
                     (get-output-string out)))))
      (if (response-ok? r)
          (response-json r)
          (error "Score upload failed" (response-status r) (response-text r))))))
```

`response-json` is included with `(net fetch)`. This example imports
`(srfi 180)` to write the outgoing JSON.

## Requests and responses

- `(fetch url-or-request)` takes an absolute HTTP(S) URL string or a request
  record. It returns a response record as soon as the final headers arrive.
  Requests default to GET. HTTP statuses, including 404 and 500, are available
  through `response-status`. `response-ok?` recognizes statuses 200 through 299.
  Network and TLS failures raise Scheme exceptions. A failure while reading
  the body reaches the consuming procedure.
- Request and response headers use a headers record with case-insensitive
  names and support for repeated fields. Fetched response headers are
  immutable. Request bodies accept UTF-8 strings, bytevectors, or binary
  input ports. GET and HEAD reject a supplied body.
- `(make-request url [method [headers [body]]])` accepts a method string, a
  headers record or a list of dotted string pairs, and an optional body
  (`#f` means absent). It copies the headers and bytevector data. A string
  body gets a default Content-Type of `text/plain;charset=UTF-8`. A binary
  upload port is single-use and the caller owns its lifetime. The transport
  sets Host, Content-Length and Transfer-Encoding.
- Use `request?`, `request-url`, `request-method`, and `request-headers` to
  inspect requests. Responses provide `response?`, `response-url`,
  `response-redirected?`, `response-status-text`, and `response-headers`.
- `make-headers` accepts an optional association list. `headers-ref` returns
  the combined field value or `#f` when absent. `headers-values` returns
  each value separately. `headers->alist` preserves repeated fields.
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

## Consuming a body

`response-body` exposes a binary input port, or `#f` for a null body.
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

## Transport and concurrency

The adapter uses urllib3 with TLS certificate verification, streaming
gzip/deflate decoding, and explicit handling of redirects and connection
cleanup. Three Scheme parameters apply to each new fetch:

| Parameter | Default | Values |
| --- | --- | --- |
| `fetch-redirect-mode` | `'follow` | `'follow`, `'manual`, `'error` |
| `fetch-redirect-limit` | `20` | Nonnegative integer |
| `fetch-max-response-bytes` | `#f` | Nonnegative integer, or `#f` for unlimited |

The response captures the byte limit at fetch time. Both direct port reads
and whole-body helpers count bytes after decompression.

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
Use `future-ready?` to poll from a frame callback and `await` to retrieve the
result. Put per-request `parameterize` bindings inside the future because
parameter bindings are local to the thread.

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
when it reaches that task. The other tasks continue running. The README shows
a level loader that also checks the HTTP status. [Game example](../README.md#current-project--server-side-fetch)
