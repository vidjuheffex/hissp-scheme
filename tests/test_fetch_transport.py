"""Deterministic transport tests for timing and ownership at the Python boundary."""

import gc
import gzip
import http.client
import io
import os
import shutil
import ssl
import subprocess
import tempfile
import threading
import sys
import unittest
import weakref
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from unittest.mock import Mock, patch

import urllib3

from fetch_fixture import FRAMING_RESPONSES, _origin, fetch_server
from ocotillo.runtime import fetch_abort, fetch_form, fetch_runtime, fetch_http, ports
from ocotillo.runtime.fetch_body import BodyPort, FetchError
from ocotillo.runtime.fetch_url import parse_http_url, resolve_http_url


class FetchTransportTests(unittest.TestCase):
    def test_framing_and_received_headers_on_all_native_transports(self):
        valid = {
            "length-list": b"abc", "length-empty-members": b"abc",
            "chunk-valid": b"abcde", "chunk-empty": b"",
            "headers-ows": b"abc", "headers-lf": b"abc",
            "http10": b"abc", "close-delimited": b"abc",
            "redirect-ows": b"/target/trimmed",
        }
        null_body = {"head-metadata": "HEAD", "not-modified": "GET"}
        body_failures = {
            "length-empty-member-short", "chunk-bad-size", "chunk-signed-size",
            "chunk-bare-lf", "chunk-bad-extension", "chunk-bad-delimiter",
            "chunk-short-data", "chunk-missing-last", "chunk-missing-trailer-end",
            "chunk-missing-empty-trailer", "chunk-trailer-bare-lf", "chunk-malformed-trailer",
        }

        with fetch_server() as (origin, _, _):
            for transport in ("pooled", "direct", "abortable"):
                def request(name, method="GET"):
                    suffix = "?raw=%2f" if transport == "direct" else ""
                    signal = fetch_abort.AbortSignal() if transport == "abortable" else False
                    result = fetch_runtime.send(
                        parse_http_url(origin + "/framing/" + name + suffix),
                        method, urllib3.HTTPHeaderDict(), False, signal,
                        lambda *args: args,
                    )
                    return result

                for name, expected in valid.items():
                    with self.subTest(transport=transport, case=name):
                        r = request(name)
                        self.assertEqual(r[-1].consume(), expected)
                        if name == "headers-ows":
                            headers = r[-2]
                            self.assertEqual(headers.getlist("x-item"), ["first", "second"])
                            self.assertEqual(headers["x-folded"], "one two")
                            self.assertEqual(headers["x-octet"], "\xff")
                            self.assertEqual(headers.getlist("set-cookie"), ["a=1", "b=2"])
                        if name == "length-list":
                            self.assertEqual(r[-2].getlist("content-length"), ["3, 003", "3"])
                        if name == "chunk-valid":
                            self.assertNotIn("x-trailer", r[-2])
                for name, method in null_body.items():
                    with self.subTest(transport=transport, case=name):
                        self.assertIs(request(name, method)[-1], False)

                for name in FRAMING_RESPONSES.keys() - valid.keys() - null_body.keys():
                    with self.subTest(transport=transport, case=name):
                        if name in body_failures:
                            r = request(name)
                            self.assertEqual(r[1], 200)
                            with self.assertRaises(FetchError):
                                r[-1].consume()
                            self.assertTrue(r[-1].closed)
                        else:
                            with self.assertRaises(FetchError):
                                request(name)

                # After all malformed responses, the same client's next request
                # still succeeds (no invalid connection is returned to the pool).
                self.assertEqual(request("length-list")[-1].consume(), b"abc")

    def test_framing_uses_one_validated_length_and_bounded_numeric_parsing(self):
        sock = Mock()
        wire = FRAMING_RESPONSES["length-list"].replace(b"Connection: close\r\n", b"")
        sock.makefile.return_value = io.BytesIO(wire)
        response = fetch_http._FinalResponse(sock, method="GET")
        with response:
            response.begin()
            response.begin()
            self.assertEqual(response.length, 3)
            self.assertFalse(response.will_close)
            self.assertEqual(response.read1(3), b"abc")
            self.assertEqual(response.read1(0), b"")
        # A zero-length read must not be mistaken for premature EOF.
        sock.makefile.return_value = io.BytesIO(FRAMING_RESPONSES["length-list"])
        with fetch_http._FinalResponse(sock, method="GET") as response:
            response.begin()
            self.assertEqual(response.read1(0), b"")
            self.assertEqual(response.read1(1), b"a")
        sock.makefile.return_value = io.BytesIO(FRAMING_RESPONSES["chunk-valid"])
        with fetch_http._FinalResponse(sock, method="GET") as response:
            response.begin()
            self.assertEqual(response.read1(1), b"a")
            self.assertEqual(response.read1(2), b"bc")
            self.assertEqual(response.read1(1), b"d")
            self.assertEqual(response.read1(1), b"e")
            self.assertEqual(response.read1(1), b"")
        old_limit = sys.get_int_max_str_digits()
        try:
            sys.set_int_max_str_digits(640)
            with self.assertRaisesRegex(http.client.HTTPException, "parser limits"):
                fetch_http._content_length(["9" * 641])
            self.assertEqual(fetch_http._content_length(["0" * 5000 + "3"]), 3)
        finally:
            sys.set_int_max_str_digits(old_limit)

    @unittest.skipUnless(shutil.which("openssl"), "requires openssl for loopback TLS certificate")
    def test_https_verifies_chain_and_hostname_on_both_transports(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            key, cert = root / "key.pem", root / "cert.pem"
            subprocess.run([
                "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                "-keyout", str(key), "-out", str(cert), "-days", "1",
                "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1",
            ], check=True, capture_output=True)
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(cert, key)

            def request(url, signal):
                return fetch_runtime.send(
                    parse_http_url(url), "GET", urllib3.HTTPHeaderDict(), False,
                    signal, lambda *response: response,
                )

            with _origin(context) as (_, origin):
                for signalled in (False, True):
                    def signal():
                        return fetch_abort.AbortSignal() if signalled else False

                    with self.subTest(signalled=signalled):
                        with fetch_http.pool_manager() as pool:
                            with patch.object(fetch_runtime, "_pool", pool):
                                with self.assertRaises(FetchError):
                                    request(origin + "/level", signal())
                        with patch.dict(os.environ, {"SSL_CERT_FILE": str(cert)}):
                            with fetch_http.pool_manager() as pool:
                                with patch.object(fetch_runtime, "_pool", pool):
                                    result = request(origin + "/level", signal())
                                    self.assertEqual(result[1], 200)
                                    self.assertIn(b'"level":4', result[-1].consume())
                                    with self.assertRaises(FetchError):
                                        request(origin.replace("127.0.0.1", "localhost") + "/level", signal())

    def test_deadline_during_body_consumption(self):
        with fetch_server() as (origin, _, wait_for_request):
            signal = fetch_abort.timeout_signal(2)
            response = fetch_runtime.send(
                parse_http_url(origin + "/wait-body"), "GET", urllib3.HTTPHeaderDict(),
                False, signal, lambda *args: args,
            )
            self.assertTrue(wait_for_request("/wait-body"))
            self.assertEqual(response[1], 200)
            port = response[-1]
            with self.assertRaises(fetch_abort.TimeoutError):
                port.consume()
            self.assertTrue(port.closed)
            self.assertFalse(signal.active)

    def test_closing_a_network_readiness_probe_releases_transport(self):
        with fetch_server() as (origin, _, wait_for_request):
            response = fetch_runtime.send(
                parse_http_url(origin + "/wait-body"), "GET", urllib3.HTTPHeaderDict(),
                False, False, lambda *args: args,
            )
            self.assertTrue(wait_for_request("/wait-body"))
            port = response[-1]
            self.assertFalse(ports.u8_ready_q(port))
            source = port.source
            port.close()
            with source.changed:
                self.assertTrue(source.changed.wait_for(lambda: not source.reading, 3))
                self.assertIsNone(source.read)

    def test_abandoned_deadline_callbacks_do_not_retain_signals(self):
        # Exercise the race in which a timer callback has already started
        # when the final reference to its signal disappears.
        for elapsed in (0.5, 2.0):
            with self.subTest(elapsed=elapsed):
                with (
                    patch.object(fetch_abort.time, "monotonic",
                                 side_effect=[0.0, 0.0, elapsed]),
                    patch.object(fetch_abort.threading, "Timer") as timer,
                ):
                    signal = fetch_abort.timeout_signal(1)
                    reference = weakref.ref(signal)
                    callback = timer.return_value.function
                    del signal
                    gc.collect()
                    self.assertIsNone(reference())
                    timer.return_value.cancel.assert_called_once()
                    callback()

    def test_signalled_streamed_upload(self):
        source = io.BytesIO(b"streamed")
        body = BodyPort.open(source.read, lambda: None)
        with fetch_server() as (origin, _, _):
            response = fetch_runtime.send(
                parse_http_url(origin + "/echo"), "POST", urllib3.HTTPHeaderDict(),
                body, fetch_abort.AbortSignal(), lambda *args: args,
            )
            self.assertEqual(response[-1].consume(), b"streamed")
            self.assertFalse(source.closed)
            self.assertTrue(body.closed)

    def test_aborting_uncancellable_lookahead_discards_late_bytes(self):
        started, release, closed = threading.Event(), threading.Event(), threading.Event()

        def read(size):
            started.set()
            if not release.wait(5):
                raise AssertionError("lookahead was not released")
            return b"x"

        signal = fetch_abort.AbortSignal()
        with BodyPort.open(read, closed.set, signal=signal) as port:
            signal.track(port.source)
            self.assertFalse(ports.u8_ready_q(port))
            self.assertTrue(started.wait(5))
            signal.abort()
            self.assertTrue(ports.u8_ready_q(port))
            release.set()
            self.assertTrue(closed.wait(5))
            with port.source.changed:
                self.assertTrue(port.source.changed.wait_for(lambda: not port.source.reading, 5))
                self.assertFalse(port.buffer)
            with self.assertRaises(fetch_abort.AbortError):
                port.read(1)

    def test_readiness_lock_contention_and_failed_thread_start(self):
        stream = io.BytesIO(b"abc")
        entered, release = threading.Event(), threading.Event()
        with BodyPort.open(stream.read, stream.close) as port:
            def hold_lock():
                with port.source.changed:
                    entered.set()
                    return release.wait(5)

            with ThreadPoolExecutor(1) as workers:
                job = workers.submit(hold_lock)
                try:
                    self.assertTrue(entered.wait(5))
                    self.assertFalse(ports.u8_ready_q(port))
                finally:
                    release.set()
                self.assertTrue(job.result(5))

            with patch.object(threading, "Thread") as thread:
                thread.return_value.start.side_effect = RuntimeError("cannot start")
                with self.assertRaisesRegex(RuntimeError, "cannot start"):
                    ports.u8_ready_q(port)
            self.assertFalse(port.source.reading)
            self.assertEqual(port.read(3), b"abc")

    def test_fixed_length_reads_and_memory_readiness(self):
        # Short socket reads and lookahead must not truncate read-bytevector.
        chunks = iter((b"a", b"b", b"c", b""))
        with BodyPort.open(lambda size: next(chunks), lambda: None) as port:
            self.assertEqual(ports.read_bytevector(2, port), bytearray(b"ab"))
            self.assertEqual(ports.read_bytevector(2, port), bytearray(b"c"))
            self.assertTrue(ports.u8_ready_q(port))
            self.assertEqual(port.read(1), b"")
        stream = io.BytesIO(b"abc")
        with BodyPort.open(stream.read, stream.close, replay=b"abc") as port:
            self.assertTrue(ports.u8_ready_q(port))
            self.assertFalse(port.used)
            self.assertEqual(port.consume(), b"abc")

    def test_mime_parameter_edges_and_quoted_commas(self):
        self.assertEqual(fetch_form._mime_type("text/plain; bare"), ("text/plain", {}))
        self.assertEqual(fetch_form._mime_type('text/plain; a="unterminated'),
                         ("text/plain", {"a": "unterminated"}))
        self.assertEqual(fetch_form._mime_type('text/plain; a="x"ignored; z=y'),
                         ("text/plain", {"a": "x", "z": "y"}))
        self.assertEqual(fetch_form._mime_type("text/plain; bad name=x; z=\x00"),
                         ("text/plain", {}))
        self.assertEqual(list(fetch_form._split_values(r'text/plain; p="a\",b", text/plain')),
                         [r'text/plain; p="a\",b"', " text/plain"])

    def test_no_interrupt_after_response_has_closed(self):
        sock = Mock()
        sock.makefile.return_value = io.BytesIO(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n")
        response = fetch_http._FinalResponse(sock)
        response.close()
        response.interrupt()
        sock.shutdown.assert_not_called()
        fetch_http.interrupt_response(Mock(_original_response=None))

    def test_decoder_without_immediate_output_and_browser_identity(self):
        encoded = gzip.compress(b"payload")
        self.assertEqual(b"".join(fetch_http._decoded_chunks(
            iter((encoded[:2], encoded[2:])), "gzip")), b"payload")
        raw = Mock(headers={"content-encoding": "identity"})
        raw.read1.return_value = b"x"
        self.assertEqual(fetch_http.body_reader(raw)(1), b"x")
        raw.read1.assert_called_once_with(1, decode_content=False)
        raw.read1.reset_mock()
        with patch.object(fetch_http.sys, "platform", "emscripten"):
            with fetch_http.pool_manager() as pool:
                self.assertIs(pool.pool_classes_by_scheme["http"], urllib3.HTTPConnectionPool)
            self.assertEqual(fetch_http.body_reader(raw)(1), b"x")
            raw.read1.assert_called_once_with(1, decode_content=True)

    def test_multipart_boundary_collision_and_media_types(self):
        form = fetch_form.FormData()
        file = fetch_form.FormFile("x.bin", bytearray(b"\r\n--collision\r\nx"),
                                  'application/octet-stream; name="a,b"')
        form.append("field", file)
        with patch.object(fetch_form, "choose_boundary", side_effect=["collision", "safe"]):
            data, content_type = form.encode()
        self.assertEqual(content_type, "multipart/form-data; boundary=safe")
        parsed = fetch_form.decode_form(data, [content_type])
        self.assertEqual(parsed.get("field").data, file.data)
        self.assertEqual(parsed.get("field").content_type, file.content_type)
        for media_type in ("not a media type", "text/", "text/plain; a",
                           "text/plain; a=", "text/plain; a=\"unterminated", "text /plain"):
            with self.subTest(media_type=media_type), self.assertRaises(ValueError):
                fetch_form.FormFile("x", bytearray(), media_type)
        self.assertEqual(fetch_form.FormFile("x", bytearray(), "text/plain;").content_type,
                         "text/plain;")
        for op in (form.delete, form.get, form.values):
            with self.assertRaises(TypeError):
                op(42)

    def test_urlencoded_forms_percent_decode_before_utf8(self):
        media_type = ["application/x-www-form-urlencoded"]
        cases = (
            (b"\xc3%A9=%C3\xa9", [("é", "é")]),
            (b"%E2\x82%AC=%F0\x9f%92\xa9", [("€", "💩")]),
            (b"\xef%BB%BF=%EF\xbb%BF", [("\ufeff", "\ufeff")]),
            (b"bad=%FF&bad=%C3&bad=\xff%41", [("bad", "�"), ("bad", "�"), ("bad", "�A")]),
            (b"&&empty&=blank&&a=b=c&x=%26%3D%2B+%25&semi=a;b", [
                ("empty", ""), ("", "blank"), ("a", "b=c"),
                ("x", "&=+ %"), ("semi", "a;b"),
            ]),
            (b"%GG=%2&%=%%41&plus+key=+%2B", [
                ("%GG", "%2"), ("%", "%A"), ("plus key", " +"),
            ]),
            (b"%00=%00", [("\x00", "\x00")]),
            (b"&&", []),
            (b"", []),
        )
        for data, expected in cases:
            for kind in (bytes, bytearray):
                with self.subTest(data=data, kind=kind):
                    form = fetch_form.decode_form(kind(data), media_type)
                    self.assertEqual(form.entries, expected)

    def test_mime_extraction_and_boundary_validation(self):
        headers = ["invalid", 'text/plain; x="a,b", application/x-www-form-urlencoded',
                   "*/*", "invalid/"]
        form = fetch_form.decode_form(b"x=1&x=&%CE%BB=%2B", headers)
        self.assertEqual(form.entries, [("x", "1"), ("x", ""), ("λ", "+")])
        for header in ("multipart/form-data", 'multipart/form-data; boundary=""',
                       'multipart/form-data; boundary="bad@"',
                       'multipart/form-data; boundary="end "',
                       'multipart/form-data; boundary=' + "x" * 71):
            with self.subTest(header=header), self.assertRaises(ValueError):
                fetch_form.decode_form(b"--a--\r\n", [header])
        data = b'--a,b\r\nContent-Disposition: form-data; name="f"; filename=""\r\n\r\nx\r\n--a,b--\r\n'
        form = fetch_form.decode_form(data, ['multipart/form-data; boundary="a,b"'])
        self.assertEqual(form.get("f").name, "")
        self.assertEqual(form.get("f").content_type, "text/plain")
        self.assertEqual(form.get("f").data, b"x")

    def test_mime_quoted_values_and_invalid_parameters(self):
        self.assertEqual(fetch_form._mime_type('Text/Plain ; bad; x="a\\\"b"; x=c; y=;z=ok'),
                         ("text/plain", {"x": 'a"b', "z": "ok"}))
        with self.assertRaises(ValueError):
            fetch_form.decode_form(b"", [])
        data = (b'--a\r\nContent-Disposition: form-data; name="x"; filename="f"\r\n'
                b'Content-Type: text/plain\r\nContent-Type: image/png\r\n\r\nx\r\n--a--\r\n')
        with self.assertRaises(ValueError):
            fetch_form.decode_form(data, ["multipart/form-data; boundary=a"])

    def test_default_origin_ports(self):
        for scheme, port in (("http", 80), ("https", 443)):
            with self.subTest(scheme=scheme):
                self.assertEqual(
                    parse_http_url(f"{scheme}://example.test").origin,
                    parse_http_url(f"{scheme}://example.test:{port}/path").origin,
                )

    def test_canonical_target_and_origin(self):
        cases = (
            ("HTTPS://EXAMPLE.test:443/a/../b?x=#drop",
             "https://example.test/b?x=#drop", "/b?x=", ("https", "example.test", 443)),
            ("http://example.test", "http://example.test/", "/", ("http", "example.test", 80)),
            ("http://example.test?", "http://example.test/?", "/?", ("http", "example.test", 80)),
            ("http://%65xample.test/a/%2e%2e/%61%2f//?",
             "http://example.test/%61%2f//?",
             "/%61%2f//?", ("http", "example.test", 80)),
            ("https://Bücher.example/café?λ",
             "https://xn--bcher-kva.example/caf%C3%A9?%CE%BB",
             "/caf%C3%A9?%CE%BB", ("https", "xn--bcher-kva.example", 443)),
            ("http://[2001:0DB8:0:0:0:0:0:1]:8080/",
             "http://[2001:db8::1]:8080/", "/", ("http", "[2001:db8::1]", 8080)),
            ("http://127.0.0.1./", "http://127.0.0.1/", "/", ("http", "127.0.0.1", 80)),
            ("http://example.test./", "http://example.test./", "/", ("http", "example.test.", 80)),
            ("http://127.1/", "http://127.0.0.1/", "/", ("http", "127.0.0.1", 80)),
            ("http://faß.example/", "http://xn--fa-hia.example/", "/", ("http", "xn--fa-hia.example", 80)),
            ("http://example.test:0/", "http://example.test:0/", "/", ("http", "example.test", 0)),
            ("http://@example.test:", "http://example.test/", "/", ("http", "example.test", 80)),
            ("http://example.test/%FF%GG", "http://example.test/%FF%GG", "/%FF%GG",
             ("http", "example.test", 80)),
        )
        for source, canonical, target, origin in cases:
            with self.subTest(source=source):
                result = parse_http_url(source)
                self.assertEqual((result.url, result.request_target, result.origin),
                                 (canonical, target, origin))
                self.assertEqual(result.response_url, canonical.partition("#")[0])
                self.assertEqual(parse_http_url(result.url), result)

    def test_invalid_http_targets(self):
        invalid = (
            "relative/path", "http://", "file:///tmp/x",
            "http://user@example.test/", "http://:secret@example.test/",
            "http://example.test:65536/", "http://example.test:bad/",
            "http://[v1.a]/", "http://[::1%25zone]/", "http://%5B::1%5D/",
            "http://%40example.test/", "http://example%2F.test/",
            "http://%00example.test/", "http://example.1/",
            "http://example.test/\ud800",
        )
        for source in invalid:
            with self.subTest(source=source), self.assertRaises(ValueError):
                parse_http_url(source)

    def test_reference_resolution_preserves_structure(self):
        base = parse_http_url("https://example.test/a//b?old")
        for reference, expected in (
            ("../c", "https://example.test/a/c"),
            ("c//d%2f?new=", "https://example.test/a//c//d%2f?new="),
            ("?", "https://example.test/a//b?"),
            ("#fragment", base.url + "#fragment"),
            ("", base.url),
            ("//OTHER.test/a", "https://other.test/a"),
            ("/a/%2E%2E/b", "https://example.test/b"),
            ("/a/../b", "https://example.test/b"),
            ("./c:part", "https://example.test/a//c:part"),
            ("https://example.test:443/?", "https://example.test/?"),
        ):
            with self.subTest(reference=reference):
                self.assertEqual(resolve_http_url(base, reference).url, expected)
        self.assertEqual(resolve_http_url(base, "//EXAMPLE.test:443/x").origin, base.origin)
        self.assertNotEqual(resolve_http_url(base, "//example.test:444/x").origin, base.origin)
        self.assertNotEqual(resolve_http_url(base, "http://example.test/x").origin, base.origin)
        with_fragment = parse_http_url(base.url + "#original")
        self.assertEqual(resolve_http_url(with_fragment, "/next").url,
                         "https://example.test/next#original")
        self.assertEqual(resolve_http_url(with_fragment, "/next#").url,
                         "https://example.test/next#")

    def test_port_zero_never_reaches_transport(self):
        for signal in (False, fetch_abort.AbortSignal()):
            with (
                self.subTest(signal=signal),
                patch.object(fetch_runtime._pool, "connection_from_host") as select,
                patch.object(fetch_abort, "open_response") as abortable,
                self.assertRaisesRegex(FetchError, "port zero"),
            ):
                fetch_runtime.send(parse_http_url("http://example.test:0/"), "GET",
                                   urllib3.HTTPHeaderDict(), False, signal, Mock())
            select.assert_not_called()
            abortable.assert_not_called()

    def test_exact_target_uses_direct_connection_when_pool_would_rewrite(self):
        for platform in ("linux", "emscripten"):
            for scheme, cls in (("http", "HTTPConnection"), ("https", "HTTPSConnection")):
                with self.subTest(platform=platform, scheme=scheme):
                    target = parse_http_url(f"{scheme}://example.test/a%2f%GG?")
                    conn = Mock()
                    raw = conn.getresponse.return_value
                    raw.status = 204
                    raw.headers = urllib3.HTTPHeaderDict()
                    with (
                        patch.object(fetch_runtime.sys, "platform", platform),
                        patch.object(urllib3.connection if platform == "emscripten" else fetch_http,
                                     cls, return_value=conn) as connect,
                        patch.object(fetch_runtime._pool, "connection_from_host") as pool,
                    ):
                        fetch_runtime.send(target, "GET", urllib3.HTTPHeaderDict(),
                                           False, False, Mock())
                    connect.assert_called_once_with(target.connection_host, target.port, timeout=None)
                    wire = target.response_url if platform == "emscripten" else target.request_target
                    self.assertEqual(conn.request.call_args.args[:3], ("GET", wire, None))
                    self.assertFalse(conn.request.call_args.kwargs["preload_content"])
                    raw.close.assert_called_once()
                    conn.close.assert_called_once()
                    pool.assert_not_called()

    def test_invalid_redirect_is_not_sent(self):
        for location in ("http://", "//user@other.test/", "//other.test:65536/",
                         "//other.test%2F.example/", "file:///tmp/x",
                         "https://[v1.a]/", "http://%00example.test/"):
            with self.subTest(location=location):
                raw = Mock(status=302, headers=urllib3.HTTPHeaderDict({"Location": location}))
                pool = Mock()
                pool.urlopen.return_value = raw
                with patch.object(fetch_runtime._pool, "connection_from_host", return_value=pool):
                    with self.assertRaisesRegex(FetchError, "invalid redirect URL"):
                        fetch_runtime.send(parse_http_url("https://example.test/a"), "GET",
                                           urllib3.HTTPHeaderDict({"Authorization": "secret"}),
                                           False, False, Mock())
                pool.urlopen.assert_called_once()
                raw.close.assert_called_once()
                raw.release_conn.assert_called_once()

    def test_pool_and_abort_connection_use_same_target(self):
        target = parse_http_url("https://[2001:0DB8::1]:8443/a/%61%2F//?")
        pool = Mock()
        pool.urlopen.return_value = Mock(status=204, headers=urllib3.HTTPHeaderDict())
        with patch.object(fetch_runtime._pool, "connection_from_host", return_value=pool) as select:
            fetch_runtime.send(target, "GET", urllib3.HTTPHeaderDict(), False, False, Mock())
        select.assert_called_once_with("[2001:db8::1]", port=8443, scheme="https")
        self.assertEqual(pool.urlopen.call_args.args, ("GET", "/a/%61%2F//?"))
        connection = Mock()
        with patch.object(fetch_abort, "HTTPSConnection", return_value=connection) as connect:
            with ExitStack() as stack:
                fetch_abort.open_response(stack, fetch_abort.AbortSignal(), "GET", target, {}, None)
        connect.assert_called_once_with("2001:db8::1", 8443, timeout=None)
        connection.request.assert_called_once_with("GET", "/a/%61%2F//?", None, {}, preload_content=False)

    def test_cross_origin_comparison_matches_connection_selection(self):
        for location, same in (
            ("//EXAMPLE.test:443/next", True),
            ("//%65xample.test/next", True),
            ("//example.test:444/next", False),
            ("http://example.test/next", False),
            ("//example.test./next", False),
            ("//other.test/next", False),
        ):
            with self.subTest(location=location):
                base = parse_http_url("https://example.test/start")
                first, second = Mock(), Mock()
                first.urlopen.return_value = Mock(
                    status=302, headers=urllib3.HTTPHeaderDict({"Location": location}))
                second.urlopen.return_value = Mock(status=204, headers=urllib3.HTTPHeaderDict())
                headers = urllib3.HTTPHeaderDict({
                    "Authorization": "secret", "Cookie": "a=b", "Proxy-Authorization": "private",
                })
                with patch.object(fetch_runtime._pool, "connection_from_host",
                                  side_effect=[first, second]) as select:
                    fetch_runtime.send(base, "GET", headers, False, False, Mock())
                target = resolve_http_url(base, location)
                self.assertEqual(select.call_args.args, (target.host,))
                self.assertEqual(select.call_args.kwargs, {"port": target.port, "scheme": target.scheme})
                forwarded = second.urlopen.call_args.kwargs["headers"]
                for name in headers:
                    self.assertEqual(name in forwarded, same)
                self.assertEqual(headers["authorization"], "secret")

    def test_combined_signals_preserve_first_cause_and_do_not_abort_parents(self):
        from ocotillo.runtime.pairs import scheme_list
        left, right = fetch_abort.AbortSignal(), fetch_abort.AbortSignal()
        combined = fetch_abort.any_signal(scheme_list(left, right, left))
        nested = fetch_abort.any_signal(scheme_list(combined))
        self.assertFalse(nested.aborted)
        right.abort(fetch_abort.TimeoutError)
        left.abort()
        for signal in (combined, nested, right):
            with self.assertRaises(fetch_abort.TimeoutError):
                signal.check()
        with self.assertRaises(fetch_abort.AbortError) as error:
            left.check()
        self.assertNotIsInstance(error.exception, fetch_abort.TimeoutError)
        first = fetch_abort.any_signal(scheme_list(left, right))
        with self.assertRaises(fetch_abort.AbortError) as error:
            first.check()
        self.assertNotIsInstance(error.exception, fetch_abort.TimeoutError)
        self.assertFalse(fetch_abort.any_signal(()).aborted)
        with self.assertRaises(TypeError):
            fetch_abort.any_signal(scheme_list(False))

    def test_timeout_signal_validation_and_elapsed_time(self):
        import time
        from fractions import Fraction
        for value in (True, False, -1, float("nan"), float("inf"), "1", 1j):
            with self.subTest(value=value), self.assertRaises(ValueError):
                fetch_abort.timeout_signal(value)
        with self.assertRaises(fetch_abort.TimeoutError):
            fetch_abort.timeout_signal(0).check()
        self.assertFalse(fetch_abort.timeout_signal(10**400).aborted)
        start = time.monotonic()
        signal = fetch_abort.timeout_signal(Fraction(1, 20))
        with signal.condition:
            self.assertTrue(signal.condition.wait_for(lambda: signal.aborted, timeout=5))
        self.assertGreaterEqual(time.monotonic() - start, 0.05)
        with self.assertRaises(fetch_abort.TimeoutError):
            signal.check()
        with patch.object(fetch_abort.sys, "platform", "emscripten"):
            with self.assertRaises(FetchError):
                fetch_abort.timeout_signal(1)
            with ExitStack() as stack, self.assertRaises(FetchError):
                fetch_abort.open_response(stack, fetch_abort.AbortSignal(), "GET",
                                          parse_http_url("https://example.test/"), {}, None)

    def test_readiness_lookahead_is_nonblocking_and_shared(self):
        started, release = threading.Event(), threading.Event()
        stream = io.BytesIO(b"xyz")

        def read(size):
            started.set()
            if not release.wait(5):
                raise AssertionError("lookahead was not released")
            return stream.read(size)

        with BodyPort.open(read, stream.close) as port:
            self.assertFalse(ports.u8_ready_q(port))
            self.assertTrue(started.wait(5))
            self.assertFalse(ports.u8_ready_q(port))
            self.assertFalse(port.used)
            with port.clone() as clone:
                release.set()
                with port.source.changed:
                    self.assertTrue(port.source.changed.wait_for(lambda: not port.source.reading, 5))
                self.assertTrue(ports.u8_ready_q(port))
                self.assertTrue(ports.u8_ready_q(clone))
                self.assertFalse(port.used)
                self.assertEqual(port.consume(), b"xyz")
                self.assertEqual(clone.consume(), b"xyz")

    def test_readiness_error_and_close(self):
        started, interrupted = threading.Event(), threading.Event()
        closed = threading.Event()

        def read(size):
            started.set()
            if not interrupted.wait(5):
                raise AssertionError("lookahead was not interrupted")
            raise FetchError("read interrupted")

        port = BodyPort.open(read, closed.set, interrupt=interrupted.set)
        self.assertFalse(ports.u8_ready_q(port))
        self.assertTrue(started.wait(5))
        port.close()
        self.assertTrue(closed.wait(5))

        def fail(size):
            raise FetchError("lookahead failed")

        with BodyPort.open(fail, lambda: None) as port:
            self.assertFalse(ports.u8_ready_q(port))
            with port.source.changed:
                self.assertTrue(port.source.changed.wait_for(lambda: not port.source.reading, 5))
            self.assertTrue(ports.u8_ready_q(port))
            self.assertFalse(port.used)
            with self.assertRaisesRegex(FetchError, "lookahead failed"):
                port.read(1)

    def test_successful_eof_remains_eof_after_abort(self):
        signal = fetch_abort.AbortSignal()
        stream = io.BytesIO(b"x")
        with BodyPort.open(stream.read, stream.close, signal=signal) as port:
            signal.track(port.source)
            self.assertEqual(port.read(1), b"x")
            self.assertEqual(port.read(1), b"")
            signal.abort()
            self.assertEqual(port.read(1), b"")

    def test_connect_error_preserves_cause(self):
        signal = fetch_abort.AbortSignal()
        error = OSError("connection failed")
        with patch.object(
            fetch_abort.HTTPSConnection,
            "connect",
            side_effect=error,
        ):
            with ExitStack() as stack, self.assertRaises(FetchError) as caught:
                fetch_abort.open_response(
                    stack, signal, "GET", parse_http_url("https://example.test/"), {}, None
                )
        self.assertIs(caught.exception.__cause__, error)
        self.assertFalse(signal.active)

    def test_abort_during_connect_never_sends_request(self):
        started, release, closed = (threading.Event() for _ in range(3))
        connection = Mock()
        signal = fetch_abort.AbortSignal()

        def connect():
            started.set()
            self.assertTrue(release.wait(5))

        def request():
            with ExitStack() as stack:
                fetch_abort.open_response(
                    stack, signal, "GET", parse_http_url("https://example.test/"), {}, None
                )

        connection.connect.side_effect = connect
        connection.close.side_effect = closed.set
        with patch.object(
            fetch_abort,
            "HTTPSConnection",
            return_value=connection,
        ):
            with ThreadPoolExecutor(1) as workers:
                job = workers.submit(request)
                try:
                    self.assertTrue(started.wait(5))
                    signal.abort()
                    with self.assertRaises(fetch_abort.AbortError):
                        job.result(5)
                finally:
                    release.set()
            self.assertTrue(closed.wait(5))
        connection.request.assert_not_called()
        self.assertFalse(signal.active)

    def test_failed_response_handoff_closes_the_port(self):
        raw = Mock(status=200, headers=fetch_runtime.urllib3.HTTPHeaderDict())
        received = Mock(side_effect=ValueError("record creation failed"))
        pool = Mock()
        pool.urlopen.return_value = raw
        with patch.object(fetch_runtime._pool, "connection_from_host", return_value=pool):
            with self.assertRaisesRegex(ValueError, "record creation failed"):
                fetch_runtime.send(
                    parse_http_url("http://example.test/"), "GET", raw.headers, False, False, received
                )
        self.assertTrue(received.call_args.args[-1].closed)
        raw.close.assert_called_once()
        raw.release_conn.assert_called_once()

    def test_claimed_stream_has_only_one_upload_reader(self):
        with io.BytesIO(b"data") as stream:
            with (
                BodyPort.open(stream.read, lambda: None) as port,
                port.upload() as upload,
            ):
                with self.assertRaises(FetchError):
                    port.read(1)
                self.assertEqual(b"".join(upload), b"data")
            self.assertFalse(stream.closed)

    def test_abort_during_response_handoff_releases_connection(self):
        signal = fetch_abort.AbortSignal()
        resources = ExitStack()
        release = Mock()
        resources.callback(release)
        signal.abort()
        with self.assertRaises(fetch_abort.AbortError):
            fetch_runtime._response_port(Mock(headers=urllib3.HTTPHeaderDict()), resources, False, signal)
        release.assert_called_once()

    def test_live_signal_preserves_body_read_failure(self):
        signal = fetch_abort.AbortSignal()
        raw = Mock(headers=urllib3.HTTPHeaderDict())
        raw.read1.side_effect = OSError("read failed")
        resources = ExitStack()
        resources.callback(raw.close)
        port = fetch_runtime._response_port(raw, resources, False, signal)
        with self.assertRaisesRegex(FetchError, "read failed"):
            port.consume()
        raw.close.assert_called_once()

    def test_response_without_read1_is_read_with_read(self):
        # urllib3's response in a browser (Emscripten) has read but no read1.
        raw = Mock(headers=urllib3.HTTPHeaderDict())
        raw.read1.side_effect = NotImplementedError
        raw.read.side_effect = [b"abc", b"de", b""]
        port = fetch_runtime._response_port(raw, ExitStack(), False, None)
        self.assertEqual(port.consume(), b"abcde")
        raw.read1.assert_called_once()

    def test_browser_keeps_its_own_accept_encoding(self):
        # A browser refuses a page's Accept-Encoding and decodes the body itself.
        for platform, expected in (("emscripten", None), ("linux", "gzip, deflate")):
            with self.subTest(platform=platform):
                raw = Mock(status=204, headers=urllib3.HTTPHeaderDict())
                pool = Mock()
                pool.urlopen.return_value = raw
                with (
                    patch.object(fetch_runtime.sys, "platform", platform),
                    patch.object(
                        fetch_runtime._pool, "connection_from_host", return_value=pool
                    ),
                ):
                    fetch_runtime.send(
                        parse_http_url("https://example.test/"), "GET", {}, False, False, Mock()
                    )
                self.assertEqual(
                    pool.urlopen.call_args.kwargs["headers"].get("accept-encoding"),
                    expected,
                )

    def test_clone_can_read_buffered_data_while_original_waits(self):
        waiting, release = threading.Event(), threading.Event()
        chunks = iter([b"abc", b""])

        def read(size):
            value = next(chunks)
            if not value:
                waiting.set()
                self.assertTrue(release.wait(5))
            return value

        close = Mock()
        with BodyPort.open(read, close) as port, port.clone() as clone:
            self.assertEqual(port.read(0), b"")
            self.assertFalse(port.used)
            with ThreadPoolExecutor(1) as workers:
                job = workers.submit(port.consume)
                try:
                    self.assertTrue(waiting.wait(5))
                    self.assertEqual(clone.read(2), b"ab")
                    self.assertEqual(clone.read(1), b"c")
                finally:
                    release.set()
                self.assertEqual(job.result(5), b"abc")
            self.assertEqual(clone.read(), b"")
            self.assertEqual(clone.read(), b"")
        close.assert_called_once()

    def test_abort_releases_idle_body_and_discards_buffered_bytes(self):
        signal = fetch_abort.AbortSignal()
        stream = io.BytesIO(b"body")
        with (
            BodyPort.open(stream.read, stream.close, signal=signal) as port,
            port.clone() as clone,
        ):
            signal.track(port.source)
            self.assertEqual(port.read(2), b"bo")
            signal.abort()
            self.assertTrue(stream.closed)
            with self.assertRaises(fetch_abort.AbortError):
                clone.read()
