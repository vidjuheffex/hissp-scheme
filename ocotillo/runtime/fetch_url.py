"""HTTP's restricted URL profile over the SRFI 275 URI/IRI runtime.

One immutable target is used for metadata, origin checks, connection
selection and the HTTP request-target. The transport never interprets an
untrusted Location header or reparses an absolute URL.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from ipaddress import IPv4Address, IPv6Address
import re
from unicodedata import normalize

from ocotillo.runtime.control_runtime import SchemeError
from ocotillo.runtime.srfi275_components import decode_string
from ocotillo.runtime.srfi275_path import serialize_path
from ocotillo.runtime.srfi275_runtime import (
    IRI_API, URI_API, Identifier, serialize_identifier,
)
from ocotillo.runtime.text import string_text

_DEFAULT_PORT = {"http": 80, "https": 443}
_DNS_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_NUMERIC_LABEL = re.compile(r"(?:[0-9]+|0x[0-9a-f]*)")


@dataclass(frozen=True, slots=True)
class HttpURL:
    identifier: Identifier

    @property
    def scheme(self):
        return self.identifier.scheme

    @property
    def host(self):
        return self.identifier.host

    @property
    def connection_host(self):
        return self.host.strip("[]")

    @property
    def port(self):
        port = self.identifier.port
        return _DEFAULT_PORT[self.scheme] if port is None else port

    @property
    def origin(self):
        return self.scheme, self.host, self.port

    @property
    def request_target(self):
        path = serialize_path(self.identifier.path) or "/"
        query = self.identifier.query
        return path if query is None else path + "?" + query

    @property
    def url(self):
        return serialize_identifier(self.identifier)


def _dns_label(label):
    # Use the standard-library IDNA codec, without silently mapping distinct
    # names to one another (e.g. IDNA 2003 maps sharp s to "ss"). Callers may
    # supply an explicit ASCII A-label for names outside this subset.
    if label.isascii():
        encoded = label.lower()
    else:
        canonical = normalize("NFC", label)
        encoded = canonical.encode("idna").decode("ascii").lower()
        decoded = encoded.encode("ascii").decode("idna")
        if normalize("NFC", decoded).lower() != canonical.lower():
            raise ValueError("HTTP hostname requires an explicit IDNA A-label")
    if not _DNS_LABEL.fullmatch(encoded):
        raise ValueError("invalid HTTP DNS hostname")
    return encoded


def _http_host(host):
    if host.startswith("["):
        # SRFI 275 permits IPvFuture syntax; our TCP transport does not.
        return f"[{IPv6Address(host[1:-1]).compressed}]"

    # Decode reg-name escapes only within the host component, never as
    # delimiters. DNS validation below rejects decoded separators and controls.
    name = str(decode_string(host))
    bare = name.removesuffix(".")
    try:
        return str(IPv4Address(bare))
    except ValueError:
        pass

    labels = [_dns_label(label) for label in bare.split(".")]
    if _NUMERIC_LABEL.fullmatch(labels[-1]):
        # Avoid resolver/browser disagreement on legacy integer, octal,
        # hexadecimal, and abbreviated IPv4 spellings.
        raise ValueError("ambiguous numeric HTTP hostname")
    result = ".".join(labels)
    if len(result) > 253:
        raise ValueError("HTTP DNS hostname is too long")
    return result + ("." if name.endswith(".") else "")


def _canonical_http_target(ident):
    scheme = ident.scheme.lower() if ident.scheme is not None else None
    if scheme not in _DEFAULT_PORT or not ident.host or ident.user is not None:
        raise ValueError("expected an absolute HTTP(S) URL without embedded credentials")
    if ident.port is not None and not 1 <= ident.port <= 65535:
        raise ValueError("HTTP port must be between 1 and 65535")

    # Convert the parsed IRI into a transport URI using SRFI 275 component
    # updaters, not full escape normalization. A signed URL may distinguish
    # "%61" from "a", and "%2E" must not become a literal dot segment.
    uri = replace(ident, iri=False, scheme=scheme, host=_http_host(ident.host),
                  fragment=None)
    uri = URI_API.update_path(uri, ident.path)
    uri = URI_API.update_query(uri, False if ident.query is None else ident.query)
    return HttpURL(URI_API.normalize_path(uri))


def parse_http_url(value):
    """Accept a strict absolute RFC 3986 URI or RFC 3987 IRI for HTTP(S)."""
    text = string_text(value, "fetch URL")
    try:
        return _canonical_http_target(IRI_API.parse_nonrelative(text))
    except SchemeError as error:
        raise ValueError("invalid HTTP URL syntax") from error


def resolve_http_url(base, location):
    """Resolve a redirect with the same parser and HTTP validation as input."""
    try:
        reference = IRI_API.parse(string_text(location, "redirect Location"))
        resolved = IRI_API.resolve(replace(base.identifier, iri=True), reference)
        return _canonical_http_target(resolved)
    except SchemeError as error:
        raise ValueError("invalid HTTP redirect URL syntax") from error


def http_url_string(target):
    return target.url
