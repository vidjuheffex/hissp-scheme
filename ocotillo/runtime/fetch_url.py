"""Immutable HTTP targets parsed and serialized according to WHATWG URL."""

from __future__ import annotations

from dataclasses import dataclass, replace

from pywhatwgurl import URL

from ocotillo.runtime.text import string_text

_DEFAULT_PORT = {"http": 80, "https": 443}


@dataclass(frozen=True, slots=True)
class HttpURL:
    scheme: str
    host: str
    port: int
    url: str
    request_target: str

    @property
    def connection_host(self):
        return self.host.strip("[]")

    @property
    def origin(self):
        return self.scheme, self.host, self.port

    @property
    def response_url(self):
        return self.url.partition("#")[0]


def _scalar_string(value, who):
    text = string_text(value, who)
    # Scheme strings contain scalar values, not Unicode surrogate code points.
    text.encode("utf-8")
    return text


def _http_target(parsed):
    scheme = parsed.protocol[:-1]
    if scheme not in _DEFAULT_PORT or not parsed.hostname:
        raise ValueError("expected an HTTP(S) URL")
    if parsed.username or parsed.password:
        raise ValueError("HTTP URLs cannot contain embedded credentials")
    port = int(parsed.port) if parsed.port else _DEFAULT_PORT[scheme]
    href = parsed.href
    # The search/hash getters conflate absent and empty components.
    # Slice the serializer's output using the already parsed authority.
    target = href.partition("#")[0][len(parsed.protocol + "//" + parsed.host):]
    return HttpURL(scheme, parsed.hostname, port, href, target)


def parse_http_url(value):
    """Parse an initial URL without an implicit base URL."""
    return _http_target(URL(_scalar_string(value, "fetch URL")))


def resolve_http_url(base, location):
    """Resolve Location with WHATWG URL and Fetch's fragment inheritance."""
    target = _http_target(URL(_scalar_string(location, "redirect Location"), base.url))
    if "#" not in target.url and "#" in base.url:
        target = replace(target, url=target.url + "#" + base.url.partition("#")[2])
    return target


def http_url_string(target):
    return target.url
