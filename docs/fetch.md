# Scheme Fetch

This is the design for the milestone following SRFI 180. For the HTTP(S)
operations it exposes, `(net fetch)` follows the WHATWG algorithms with the
Scheme mappings and server-side differences below. The comparison baseline
is the [Fetch snapshot of 30 November 2026](https://fetch.spec.whatwg.org/commit-snapshots/d6b1dec85d149401525a3b0f16fe1022a8733218/).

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
- Follow redirects by default, up to 20 hops. Support a configurable limit,
  error mode, and manual mode returning the actual redirect response. Apply
  Fetch's method rewriting and removal of credentials on cross-origin
  redirects. A redirect requiring replay of a consumed upload port raises
  an error.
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

`response-json` is available with the single `(net fetch)` import. It consumes
the complete decoded body, applies Fetch UTF-8 decoding (including initial BOM
handling), and returns the SRFI 180 representation. Empty input, a second
top-level value, or trailing non-whitespace raises a JSON error. Content-Type
does not gate parsing. Standalone `json-read` deliberately leaves subsequent
input on its port. To send JSON, serialize a Scheme value with `json-write`
and set the request Content-Type to `application/json`.

## Transport and concurrency

Use urllib3 with response preloading and automatic redirects disabled. The
adapter owns redirect decisions, streaming decompression, the configured
maximum decoded byte count, and cleanup on EOF, close, or failure. Apply the
same byte limit to port reads and whole-body helpers. Test these behaviors
against a local HTTP server, using relevant Fetch conformance cases for
headers, redirect methods, and body consumption.
[urllib3 streaming](https://urllib3.readthedocs.io/en/stable/advanced-usage.html#streaming-and-i-o) ·
[Fetch conformance tests](https://github.com/web-platform-tests/wpt/tree/master/fetch)

The call and subsequent port reads are synchronous. A game can run both
`fetch` and `response-json` on an existing SRFI 18 worker and retrieve the
result when ready. A future `(concurrency futures)` library can schedule
ordinary thunks independently. This design works with hissp-scheme's
same-thread, escape-only continuations.
