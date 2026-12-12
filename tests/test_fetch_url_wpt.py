"""Pinned WPT constructor and IDNA checks for the Fetch URL backend."""

import json
from pathlib import Path
import unittest

from pywhatwgurl import URL

from ocotillo.runtime.fetch_url import parse_http_url, resolve_http_url

DATA = Path(__file__).with_name("wpt_url")
FIELDS = ("href", "origin", "protocol", "username", "password", "host",
          "hostname", "port", "pathname", "search", "hash")


def cases(name):
    return [case for case in json.loads((DATA / name).read_bytes())
            if isinstance(case, dict)]


class FetchURLWPTTests(unittest.TestCase):
    def test_url_constructor(self):
        fixtures = cases("urltestdata.json")
        self.assertEqual(len(fixtures), 987)
        for i, case in enumerate(fixtures):
            with self.subTest(case=i, source=case["input"]):
                source, base = case["input"], case.get("base")
                if case.get("failure"):
                    with self.assertRaises(ValueError):
                        URL(source, base)
                    continue
                parsed = URL(source, base)
                for field in FIELDS:
                    if field in case:
                        self.assertEqual(getattr(parsed, field), case[field], field)
                if case.get("protocol") not in ("http:", "https:"):
                    continue
                # Scheme requires scalar input rather than Web IDL USVString coercion.
                if any(0xD800 <= ord(c) <= 0xDFFF for c in source):
                    continue
                if base is None:
                    invoke = lambda: parse_http_url(source)
                    expected = case["href"]
                else:
                    try:
                        http_base = parse_http_url(base)
                    except ValueError:
                        continue
                    invoke = lambda: resolve_http_url(http_base, source)
                    expected = case["href"]
                    if "#" not in expected and "#" in http_base.url:
                        expected += "#" + http_base.url.partition("#")[2]
                if case.get("username") or case.get("password"):
                    with self.assertRaises(ValueError):
                        invoke()
                    continue
                target = invoke()
                self.assertEqual(target.url, expected)
                self.assertEqual(target.response_url, expected.partition("#")[0])
                self.assertEqual(target.scheme, case["protocol"][:-1])
                self.assertEqual(target.host, case["hostname"])
                self.assertEqual(target.port, int(case["port"]) if case["port"]
                                 else {"http:": 80, "https:": 443}[case["protocol"]])
                self.assertEqual(target.request_target,
                                 target.response_url[len(case["protocol"] + "//" + case["host"]):])

    def test_idna_constructors(self):
        for name, count in (("toascii.json", 87), ("IdnaTestV2.json", 2676)):
            fixtures = cases(name)
            self.assertEqual(len(fixtures), count)
            for i, case in enumerate(fixtures):
                host = case["input"]
                # Upstream IdnaTestV2.any.js skips the empty hostname input.
                if name == "IdnaTestV2.json" and host == "":
                    continue
                with self.subTest(fixture=name, case=i, host=host):
                    source = "https://" + host + "/x"
                    expected = case["output"]
                    if expected is None:
                        with self.assertRaises(ValueError):
                            URL(source)
                    else:
                        parsed = URL(source)
                        self.assertEqual(parsed.hostname, expected)
                        self.assertEqual(parsed.host, expected)
                        self.assertEqual(parsed.pathname, "/x")
                        self.assertEqual(parsed.href, "https://" + expected + "/x")
                        target = parse_http_url(source)
                        self.assertEqual(target.host, expected)
                        self.assertEqual(target.url, parsed.href)
