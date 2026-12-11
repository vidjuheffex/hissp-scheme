"""RFC 3986/3987 resource identifiers with persistent SRFI 275 operations.

All component strings are canonical percent-escaped spellings; None denotes
an absent component, and "" denotes a present empty component. Path segments
retain escaped separators and literal separators are structural.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from ipaddress import IPv6Address
import re
from types import SimpleNamespace

from ocotillo.runtime.control_runtime import values
from ocotillo.runtime.ports import (
    eof_object, eof_object_q, input_port_q, textual_port_q, peek_char, read_char,
)
from ocotillo.runtime.srfi275_components import (
    URI_COMPONENTS, IRI_COMPONENTS, component, fail,
)
from ocotillo.runtime.srfi275_path import (
    Path, check_index, empty_path, empty_path_q, make_path, merge_paths,
    parse_path, path_ref, path_q, require_path, remove_dot_segments,
    rfc3987_path_abempty_q, serialize_path,
)
from ocotillo.runtime.text import Character, MutableString, string_text

_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*")
_IPVFUTURE = re.compile(r"[vV][0-9A-Fa-f]+\.[A-Za-z0-9._~!$&'()*+,;=:-]+")
_PORT = re.compile(r"[0-9]*")


@dataclass(frozen=True, slots=True)
class Identifier:
    iri: bool
    scheme: str | None = None
    user: str | None = None
    host: str | None = None
    port: int | None = None
    path: Path = Path(False, ())
    query: str | None = None
    fragment: str | None = None

    @property
    def authority(self):
        return self.user, self.host, self.port

    @property
    def has_authority(self):
        return any(x is not None for x in self.authority)


def _name(iri):
    return "iri" if iri else "uri"


def _sets(iri):
    return IRI_COMPONENTS if iri else URI_COMPONENTS


def _require(value, who, iri=None):
    if not isinstance(value, Identifier) or (iri is not None and value.iri != iri):
        fail(who, "not an identifier of the required type", value)
    return value


def _require_nonrelative(value, who, iri=None):
    _require(value, who, iri)
    if value.scheme is None:
        fail(who, "expected a non-relative identifier", value)
    return value


def _scheme(text, who):
    if not _SCHEME.fullmatch(text):
        # First invalid character, including the initial alphabetic requirement.
        for i, c in enumerate(text):
            if not re.fullmatch(r"[A-Za-z]" if not i else r"[A-Za-z0-9+.-]", c):
                fail(who, "invalid scheme character", Character(c), i)
        fail(who, "empty scheme", eof_object(), len(text))
    return text


def _ip_literal(host, who):
    if not host.endswith("]"):
        fail(who, "unterminated IP literal", MutableString(host))
    value = host[1:-1]
    if _IPVFUTURE.fullmatch(value):
        return host
    # Python's IPv6Address also accepts a zone identifier; RFC 3986 does not.
    if "%" in value:
        fail(who, "zone identifier not permitted in IP literal", MutableString(host))
    try:
        IPv6Address(value)
    except ValueError:
        fail(who, "invalid IPv6 or IPvFuture literal", MutableString(host))
    return host


def _host(text, iri, who, *, encode=False, offset=0):
    if text.startswith("[") and (not encode or text.endswith("]")):
        return _ip_literal(text, who)
    return component(text, _sets(iri)["host"], who, encode=encode, offset=offset)


def _parse_authority(text, iri, who, offset):
    user = None
    if "@" in text:
        raw_user, text = text.split("@", 1)
        user = component(raw_user, _sets(iri)["user"], who, offset=offset)
        offset += len(raw_user) + 1
    if text.startswith("["):
        close = text.find("]")
        if close < 0:
            fail(who, "unterminated IP literal", eof_object(), offset + len(text))
        host, suffix = text[:close + 1], text[close + 1:]
        if suffix and not suffix.startswith(":"):
            fail(who, "unexpected text after IP literal", Character(suffix[0]), offset + close + 1)
        raw_port = suffix[1:] if suffix else None
    else:
        host, colon, raw_port = text.partition(":")
        if not colon:
            raw_port = None
    host = _host(host, iri, who, offset=offset)
    port = None
    if raw_port is not None:
        if not _PORT.fullmatch(raw_port):
            i = next(i for i, c in enumerate(raw_port) if not ("0" <= c <= "9"))
            fail(who, "non-decimal port", Character(raw_port[i]), offset + len(host) + 1 + i)
        if raw_port:
            port = int(raw_port)
    # The SRFI's authority model represents an empty host as absent if the
    # user or port already signifies the authority, otherwise as "".
    if not host and (user is not None or port is not None):
        host = None
    return user, host, port


def parse_identifier(text, iri, *, nonrelative=False, absolute=False, who=None):
    who = who or f"string->{_name(iri)}"
    sets = _sets(iri)
    source = text
    offset = 0
    scheme = None
    first = re.match(r"[^/?#]*:", text)
    if first:
        raw_scheme = first.group()[:-1]
        # Use the first colon, rather than a colon inside the rootless path.
        raw_scheme = raw_scheme.split(":", 1)[0]
        scheme = _scheme(raw_scheme, who)
        offset = len(scheme) + 1
        text = text[offset:]
    elif nonrelative or absolute:
        fail(who, "scheme required", eof_object(), len(source))

    user = host = port = None
    if text.startswith("//"):
        end = re.search(r"[/?#]", text[2:])
        end = end.start() + 2 if end else len(text)
        user, host, port = _parse_authority(text[2:end], iri, who, offset + 2)
        text = text[end:]
        offset += end

    path_end = re.search(r"[?#]", text)
    path_end = path_end.start() if path_end else len(text)
    path = parse_path(text[:path_end], sets["segment"], strict=True, who=who, offset=offset)
    text = text[path_end:]
    offset += path_end
    query = fragment = None
    if text.startswith("?"):
        raw_query, marker, rest = text[1:].partition("#")
        query = component(raw_query, sets["query"], who, offset=offset + 1)
        offset += len(raw_query) + 1
        text = marker + rest
    if text.startswith("#"):
        if absolute:
            fail(who, "fragment forbidden in RFC absolute identifier", Character("#"), offset)
        fragment = component(text[1:], sets["fragment"], who, offset=offset + 1)
    return Identifier(iri, scheme, user, host, port, path, query, fragment)


def serialize_identifier(ident):
    parts = []
    if ident.scheme is not None:
        parts.extend((ident.scheme, ":"))
    if ident.has_authority:
        parts.append("//")
        if ident.user is not None:
            parts.extend((ident.user, "@"))
        if ident.host is not None:
            parts.append(ident.host)
        if ident.port is not None:
            parts.extend((":", str(ident.port)))
    parts.append(serialize_path(ident.path))
    if ident.query is not None:
        parts.extend(("?", ident.query))
    if ident.fragment is not None:
        parts.extend(("#", ident.fragment))
    return "".join(parts)


def _optional_string(value):
    return False if value is None else MutableString(value)


def _path_valid(ident, path):
    if ident.has_authority:
        return rfc3987_path_abempty_q(path)
    if path.absolute:
        return not path.segments or bool(path.segments[0])
    if not path.segments:
        return True
    return bool(path.segments[0]) and (ident.scheme is not None or ":" not in path.segments[0])


def _checked(ident, who, *irritants):
    if not _path_valid(ident, ident.path):
        fail(who, "authority and path shape conflict", *irritants)
    return ident


def _authority_settable(ident, value, field):
    who = field + "-settable?"
    _require(ident, who)
    return _path_valid(replace(ident, **{field: None if value is False else value}), ident.path)


def user_settable_q(ident, value):
    return _authority_settable(ident, value, "user")


def host_settable_q(ident, value):
    return _authority_settable(ident, value, "host")


def port_settable_q(ident, value):
    return _authority_settable(ident, value, "port")


def path_settable_q(ident, path):
    _require(ident, "path-settable?")
    require_path(path, "path-settable?")
    return _path_valid(ident, path)


def _update_component(ident, field, value, who):
    if value is False:
        return None
    if field == "port":
        if type(value) is not int or value < 0:
            fail(who, "port must be a nonnegative exact integer or #f", value)
        return value
    text = string_text(value, who)
    if field == "host":
        return _host(text, ident.iri, who, encode=True)
    return component(text, _sets(ident.iri)[field], who, encode=True)


def _set_path(ident, path, who):
    require_path(path, who)
    allowed = _sets(ident.iri)["segment"]
    encoded = make_path(path.absolute, (component(s, allowed, who, encode=True) for s in path.segments))
    return _checked(replace(ident, path=encoded), who, ident, path)


def _disambiguate(ident):
    """Keep a serialized normalized path from being re-parsed as authority."""
    if not ident.has_authority and ident.path.absolute and ident.path.segments and not ident.path.segments[0]:
        return replace(ident, path=Path(False, (".", "", *ident.path.segments)))
    if not ident.has_authority and ident.scheme is None and not ident.path.absolute and ident.path.segments and ":" in ident.path.segments[0]:
        return replace(ident, path=Path(False, (".", *ident.path.segments)))
    return ident


def normalize_case(ident):
    sets = _sets(ident.iri)
    scheme = ident.scheme.lower() if ident.scheme is not None else None
    host = ident.host
    if host is not None:
        if host.startswith("["):
            host = host.lower()
        else:
            host = component(host, sets["host"], "normalize-case", lowercase=True)
    return replace(ident, scheme=scheme, host=host)


def normalize_escape(ident):
    who = "normalize-" + _name(ident.iri) + "-escape"
    sets = _sets(ident.iri)
    updates = {}
    for field in ("user", "host", "query", "fragment"):
        value = getattr(ident, field)
        if value is not None and not (field == "host" and value.startswith("[")):
            updates[field] = component(value, sets[field], who, normalize=True)
    updates["path"] = make_path(ident.path.absolute, (
        component(s, sets["segment"], who, normalize=True) for s in ident.path.segments
    ))
    return _disambiguate(replace(ident, **updates))


def normalize_path(ident):
    if ident.scheme is None:
        return ident
    return _disambiguate(replace(ident, path=remove_dot_segments(ident.path)))


def normalize(ident):
    # Escape first so newly decoded ASCII letters in the hostname receive
    # canonical case, and newly decoded dot segments are normalized.
    return normalize_path(normalize_case(normalize_escape(ident)))


def iri_to_uri(ident):
    _require(ident, "iri->uri", True)
    return normalize(replace(ident, iri=False))


def uri_to_iri(ident):
    _require(ident, "uri->iri", False)
    return normalize(replace(ident, iri=True))


def resolve(base, ref, iri):
    who = "resolve-" + _name(iri)
    _require_nonrelative(base, who, iri)
    _require(ref, who, iri)
    if ref.scheme is not None:
        return normalize_path(ref)
    if ref.has_authority:
        return normalize_path(replace(ref, scheme=base.scheme))
    ident = replace(ref, scheme=base.scheme, user=base.user, host=base.host, port=base.port)
    if empty_path_q(ref.path):
        return replace(ident, path=base.path, query=base.query if ref.query is None else ref.query)
    if not ref.path.absolute:
        ident = replace(ident, path=merge_paths(base.path, ref.path, base.has_authority))
    return normalize_path(ident)


def relativize(base, ident, iri):
    who = "relativize-" + _name(iri)
    _require_nonrelative(base, who, iri)
    _require_nonrelative(ident, who, iri)
    if base.scheme != ident.scheme:
        return ident
    ref = replace(ident, scheme=None)
    if base.authority != ident.authority or empty_path_q(ident.path):
        # A relative reference cannot remove an inherited authority.
        if base.has_authority and not ident.has_authority:
            return ident
        return _disambiguate(ref)
    ref = replace(ref, user=None, host=None, port=None)
    if base.path == ident.path:
        if base.query != ident.query and ident.query is not None:
            return replace(ref, path=empty_path())
        if base.query == ident.query and ident.path.absolute:
            if not ident.path.segments:
                return replace(ref, query=None)
            # The SRFI's relativization rules select the final segment (or ".")
            # when the path and query are equal, and omit the identical query.
            final = ident.path.segments[-1]
            return _disambiguate(replace(ref, path=Path(False, (final or ".",)), query=None))
    bp, tp = remove_dot_segments(base.path), remove_dot_segments(ident.path)
    if not rfc3987_path_abempty_q(bp) or not rfc3987_path_abempty_q(tp):
        fail(who, "normalized path is not RFC path-abempty", bp, tp)
    if empty_path_q(bp):
        return _disambiguate(replace(ref, path=tp))
    bd, td = bp.segments[:-1], tp.segments[:-1]
    final = tp.segments[-1] if tp.segments else ""
    common = 0
    for a, b in zip(bd, td):
        if a != b:
            break
        common += 1
    segments = ("..",) * (len(bd) - common) + td[common:]
    if not segments:
        segments = (final or ".",)
    elif final or segments[-1] not in (".", ".."):
        segments += (final,)
    path = make_path(True, segments[1:]) if not segments[0] else make_path(False, segments)
    return _disambiguate(replace(ref, path=path))


def api(iri):
    """Specialize identical URI and IRI public interfaces."""
    name = _name(iri)

    def predicate(value):
        return isinstance(value, Identifier) and value.iri == iri

    def nonrelative(value):
        return predicate(value) and value.scheme is not None

    def relative(value):
        return predicate(value) and value.scheme is None

    def absolute(value):
        return nonrelative(value) and value.fragment is None

    def equal(*items):
        for x in items:
            _require(x, name + "=?", iri)
        return all(a == b for a, b in zip(items, items[1:]))

    def parse(value, *, nonrelative=False, absolute=False):
        who = "string->" + ("rfc" + ("3987" if iri else "3986") + "-absolute-" if absolute else "non-relative-" if nonrelative else "") + name
        return parse_identifier(string_text(value, who), iri, nonrelative=nonrelative, absolute=absolute, who=who)

    def get(port, stop=eof_object(), *, nonrelative=False, absolute=False):
        who = "get-" + ("rfc" + ("3987" if iri else "3986") + "-absolute-" if absolute else "non-relative-" if nonrelative else "") + name
        if not input_port_q(port) or not textual_port_q(port):
            fail(who, "expected a textual input port", port)
        if not isinstance(stop, Character) and not eof_object_q(stop):
            fail(who, "expected a character or EOF delimiter", stop)
        chars = []
        while True:
            c = peek_char(port)
            if c == stop:
                break
            if eof_object_q(c):
                if not eof_object_q(stop):
                    fail(who, "premature end of input", c, len(chars))
                break
            chars.append(read_char(port).value)
        return parse_identifier("".join(chars), iri, nonrelative=nonrelative, absolute=absolute, who=who)

    def to_string(value):
        return MutableString(serialize_identifier(_require(value, name + "->string", iri)))

    def accessor(field):
        def access(value):
            who = name + "-" + field
            if field == "scheme":
                _require_nonrelative(value, who, iri)
            else:
                _require(value, who, iri)
            result = getattr(value, field)
            if field == "path":
                return result
            if field == "port":
                return False if result is None else result
            return _optional_string(result)
        return access

    def authority(value):
        _require(value, name + "-authority", iri)
        return values(accessor("user")(value), accessor("host")(value), accessor("port")(value))

    def username_password(value):
        _require(value, name + "-username+password", iri)
        if value.user is None:
            return values(False, False)
        user, sep, password = value.user.partition(":")
        return values(MutableString(user), MutableString(password) if sep else False)

    def updater(field):
        def update(ident, value):
            who = "update-" + name + "-" + field
            _require(ident, who, iri)
            if field == "scheme":
                _require_nonrelative(ident, who, iri)
                return replace(ident, scheme=_scheme(string_text(value, who), who))
            if field == "path":
                return _set_path(ident, value, who)
            return _checked(replace(ident, **{field: _update_component(ident, field, value, who)}), who, ident, value)
        return update

    def update_authority(ident, user, host, port):
        who = "update-" + name + "-authority"
        _require(ident, who, iri)
        return _checked(replace(ident, **{
            field: _update_component(ident, field, value, who)
            for field, value in zip(("user", "host", "port"), (user, host, port))
        }), who, ident, user, host, port)

    def segment_ref(ident, k):
        _require(ident, name + "-path-segment-ref", iri)
        return path_ref(ident.path, k)

    def segment_update(ident, k, value):
        who = name + "-path-segment-update"
        _require(ident, who, iri)
        check_index(ident.path, k, who)
        new = component(string_text(value, who), _sets(iri)["segment"], who, encode=True)
        segments = (*ident.path.segments[:k], new, *ident.path.segments[k + 1:])
        return _checked(replace(ident, path=make_path(ident.path.absolute, segments)), who, ident, k, value)

    def normalization(operation, suffix):
        def apply(value):
            _require(value, "normalize-" + name + suffix, iri)
            return operation(value)
        return apply

    fields = ("scheme", "user", "host", "port", "path", "query", "fragment")
    return SimpleNamespace(
        predicate=predicate, nonrelative=nonrelative, relative=relative, absolute=absolute,
        equal=equal, empty=lambda: Identifier(iri), parse=parse,
        parse_nonrelative=lambda s: parse(s, nonrelative=True),
        parse_absolute=lambda s: parse(s, absolute=True),
        get=get, get_nonrelative=lambda p, stop=eof_object(): get(p, stop, nonrelative=True),
        get_absolute=lambda p, stop=eof_object(): get(p, stop, absolute=True),
        to_string=to_string, authority=authority, username_password=username_password,
        update_authority=update_authority, segment_ref=segment_ref, segment_update=segment_update,
        **{field: accessor(field) for field in fields},
        **{"update_" + field: updater(field) for field in fields},
        normalize=normalization(normalize, ""),
        normalize_case=normalization(normalize_case, "-case"),
        normalize_escape=normalization(normalize_escape, "-escape"),
        normalize_path=normalization(normalize_path, "-path"),
        resolve=lambda base, ref: resolve(base, ref, iri),
        relativize=lambda base, ident: relativize(base, ident, iri),
    )


URI_API = api(False)
IRI_API = api(True)

uri_predicate = URI_API.predicate
uri_nonrelative = URI_API.nonrelative
uri_relative = URI_API.relative
uri_absolute = URI_API.absolute
uri_equal = URI_API.equal
uri_empty = URI_API.empty
uri_parse = URI_API.parse
uri_parse_nonrelative = URI_API.parse_nonrelative
uri_parse_absolute = URI_API.parse_absolute
uri_get = URI_API.get
uri_get_nonrelative = URI_API.get_nonrelative
uri_get_absolute = URI_API.get_absolute
uri_to_string = URI_API.to_string
uri_scheme = URI_API.scheme
uri_update_scheme = URI_API.update_scheme
uri_user = URI_API.user
uri_update_user = URI_API.update_user
uri_host = URI_API.host
uri_update_host = URI_API.update_host
uri_port = URI_API.port
uri_update_port = URI_API.update_port
uri_path = URI_API.path
uri_update_path = URI_API.update_path
uri_query = URI_API.query
uri_update_query = URI_API.update_query
uri_fragment = URI_API.fragment
uri_update_fragment = URI_API.update_fragment
uri_authority = URI_API.authority
uri_update_authority = URI_API.update_authority
uri_username_password = URI_API.username_password
uri_segment_ref = URI_API.segment_ref
uri_segment_update = URI_API.segment_update

iri_predicate = IRI_API.predicate
iri_nonrelative = IRI_API.nonrelative
iri_relative = IRI_API.relative
iri_absolute = IRI_API.absolute
iri_equal = IRI_API.equal
iri_empty = IRI_API.empty
iri_parse = IRI_API.parse
iri_parse_nonrelative = IRI_API.parse_nonrelative
iri_parse_absolute = IRI_API.parse_absolute
iri_get = IRI_API.get
iri_get_nonrelative = IRI_API.get_nonrelative
iri_get_absolute = IRI_API.get_absolute
iri_to_string = IRI_API.to_string
iri_scheme = IRI_API.scheme
iri_update_scheme = IRI_API.update_scheme
iri_user = IRI_API.user
iri_update_user = IRI_API.update_user
iri_host = IRI_API.host
iri_update_host = IRI_API.update_host
iri_port = IRI_API.port
iri_update_port = IRI_API.update_port
iri_path = IRI_API.path
iri_update_path = IRI_API.update_path
iri_query = IRI_API.query
iri_update_query = IRI_API.update_query
iri_fragment = IRI_API.fragment
iri_update_fragment = IRI_API.update_fragment
iri_authority = IRI_API.authority
iri_update_authority = IRI_API.update_authority
iri_username_password = IRI_API.username_password
iri_segment_ref = IRI_API.segment_ref
iri_segment_update = IRI_API.segment_update
uri_normalize = URI_API.normalize
uri_normalize_case = URI_API.normalize_case
uri_normalize_escape = URI_API.normalize_escape
uri_normalize_path = URI_API.normalize_path
uri_resolve = URI_API.resolve
uri_relativize = URI_API.relativize
iri_normalize = IRI_API.normalize
iri_normalize_case = IRI_API.normalize_case
iri_normalize_escape = IRI_API.normalize_escape
iri_normalize_path = IRI_API.normalize_path
iri_resolve = IRI_API.resolve
iri_relativize = IRI_API.relativize
