# URIs, IRIs and paths

[SRFI 275](https://srfi.schemers.org/srfi-275/) defines structured RFC 3986
URIs, RFC 3987 internationalized resource identifiers (IRIs), and basic
paths. All five public libraries are available:

```scheme
(import (scheme base)
        (srfi 275 uri)
        (srfi 275 iri)
        (srfi 275 path)
        (srfi 275 normalize)
        (srfi 275 utils))
(define base (string->uri "https://example.org/a/b?q"))
(uri->string (resolve-uri base (string->uri "../c")))
;; => "https://example.org/c"
(path-segments (uri-path base))
;; => ("a" "b")
(uri->string (iri->uri (string->iri "https://example.org/café")))
;; => "https://example.org/caf%C3%A9"
```

Identifiers and paths are immutable, distinct Scheme values. Getters return
fresh strings, persistent updates return new values, and escaped separators
remain distinct from literal delimiters. Absent components are #f; present
empty query/fragment components are empty strings. URI and IRI predicates
are disjoint. The public exports follow the specification appendix, not the
Chez-specific raw record constructors in the reference implementation.

Parsing is strict RFC syntax, not WHATWG URL parsing or a filesystem-path
parser. Invalid UTF-8 percent sequences are errors; component updates escape
characters disallowed in that component. IP literals retain their brackets.
The character repertoire uses SRFI 14 Unicode scalar intervals, including
the RFC 3987 ucschar and iprivate ranges. URI-to-IRI conversion normalizes;
relative-reference paths are not dot-normalized until resolution. The
Scheme error objects provide messages and irritants rather than R6RS
compound conditions. Port parsers preserve their stop delimiter using
peek-char, with positions counted in characters from the start of the call.

This is not an HTTP transport or a network-origin policy. The bundled
[Fetch library](../fetch.md) builds a restricted HTTP URL profile on these
same parsing, component and resolution operations, with transport-specific
hostname, port, userinfo and scheme checks.
