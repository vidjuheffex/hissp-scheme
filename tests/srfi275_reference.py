"""Independent SRFI 275 reference data checks (MIT, Duncan Guthrie, 2026).

Data extracted from the pinned upstream test case definitions. The Chez
pattern-matching harness is not required. Failures print their reference
description and expected/actual values.
"""
import json
from dataclasses import replace
from pathlib import Path

from ocotillo.runtime.srfi275_runtime import (
    URI_API, IRI_API, serialize_identifier, iri_to_uri, uri_to_iri,
)
from ocotillo.runtime.srfi275_path import serialize_path
from ocotillo.runtime.srfi275_components import decode_string

data = json.loads(Path("tests/srfi275_reference_data.json").read_text())
passed = 0
failures = []

def check(label, thunk, expected):
    global passed
    try:
        actual = thunk()
        if actual != expected:
            failures.append((label, expected, actual))
        else:
            passed += 1
    except Exception as exc:
        failures.append((label, expected, f"{type(exc).__name__}: {exc}"))

def fields(api, text, relative, absolute=False):
    v = api.parse_absolute(text) if absolute else api.parse(text)
    result = [v.user, v.host, v.port, serialize_path(v.path), v.query, v.fragment]
    return result if relative else [v.scheme, *result]

for name, rows in data["parsed"].items():
    for row in rows:
        label, text, *expected = row
        # The upstream match-lambda chooses the accessor set by row arity;
        # some non-relative and absolute fixtures omit the scheme expectation.
        relative = len(expected) == 6
        absolute = name.startswith("absolute-")
        for api in (URI_API, IRI_API):
            check((name, label, "iri" if api is IRI_API else "uri"),
                  lambda: fields(api, text, relative, absolute), expected)

for base, reference, expected in data["resolution"]:
    for api in (URI_API, IRI_API):
        check(("resolve", base, reference),
              lambda: serialize_identifier(api.resolve(api.parse(base), api.parse(reference))), expected)
for base, expected, target in data["relativize"]:
    for api in (URI_API, IRI_API):
        check(("relativize", base, target),
              lambda: serialize_identifier(api.relativize(api.parse(base), api.parse(target))), expected)

for group, rows in data["normalization"].items():
    for row in rows:
        label, source, expected, *operation = row
        if group == "uri-to-iri-normalization":
            check(label, lambda: serialize_identifier(uri_to_iri(URI_API.parse(source))), expected)
        elif group == "iri-to-uri-normalization":
            check(label, lambda: serialize_identifier(iri_to_uri(IRI_API.parse(source))), expected)
        else:
            composed = isinstance(operation[0], list)
            attr = (operation[0][1] if composed else operation[0]).split("-")[-1]
            if group.endswith("/ge"):
                check(label, lambda: serialize_identifier(URI_API.normalize_escape(
                    replace(IRI_API.parse(source), iri=False))), expected)
            else:
                apis = (URI_API, IRI_API) if group in ("uri-case-normalization", "uri-path-normalization") else (
                    IRI_API if group.startswith("iri-") else URI_API,
                )
                for api in apis:
                    check((group, label), lambda: serialize_identifier(
                        getattr(api, "normalize_" + attr)(
                            getattr(api, "normalize_" + attr)(api.parse(source)) if composed else api.parse(source))), expected)

def rejects(thunk):
    try:
        thunk()
    except Exception:
        return True
    return False

for label, text in data["invalid"]:
    check(("decode", label), lambda: rejects(lambda: decode_string(text)), True)
    for api in (URI_API, IRI_API):
        for template in ("foo://{}@", "//{}@", "foo://{}/", "//{}/",
                         "foo:{}/", "{}/", "foo:?{}", "?{}", "foo:#{}", "#{}"):
            check(("invalid escape", label, template),
                  lambda: rejects(lambda: api.parse(template.format(text))), True)

print(f"SRFI 275 independent reference checks: {passed} passed, {len(failures)} failed")
for failure in failures[:100]:
    print(repr(failure))
assert not failures
