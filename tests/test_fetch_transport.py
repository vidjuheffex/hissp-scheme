"""Deterministic transport tests for timing and ownership at the Python boundary."""

import io
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from unittest.mock import Mock, patch

import urllib3

from hissp_scheme.runtime import fetch_abort, fetch_runtime
from hissp_scheme.runtime.fetch_body import BodyPort, FetchError


class FetchTransportTests(unittest.TestCase):
    def test_default_origin_ports(self):
        for scheme, port in (("http", 80), ("https", 443)):
            with self.subTest(scheme=scheme):
                self.assertEqual(
                    fetch_runtime._origin(f"{scheme}://example.test"),
                    fetch_runtime._origin(f"{scheme}://example.test:{port}/path"),
                )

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
                    stack, signal, "GET", "https://example.test/", {}, None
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
                    stack, signal, "GET", "https://example.test/", {}, None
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
        with patch.object(fetch_runtime._pool, "urlopen", return_value=raw):
            with self.assertRaisesRegex(ValueError, "record creation failed"):
                fetch_runtime.send(
                    "http://example.test/", "GET", raw.headers, False, False, received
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
            fetch_runtime._response_port(Mock(), resources, False, signal)
        release.assert_called_once()

    def test_live_signal_preserves_body_read_failure(self):
        signal = fetch_abort.AbortSignal()
        raw = Mock()
        raw.read1.side_effect = OSError("read failed")
        resources = ExitStack()
        resources.callback(raw.close)
        port = fetch_runtime._response_port(raw, resources, False, signal)
        with self.assertRaisesRegex(FetchError, "read failed"):
            port.consume()
        raw.close.assert_called_once()

    def test_response_without_read1_is_read_with_read(self):
        # urllib3's response in a browser (Emscripten) has read but no read1.
        raw = Mock()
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
                with (
                    patch.object(fetch_runtime.sys, "platform", platform),
                    patch.object(
                        fetch_runtime._pool, "urlopen", return_value=raw
                    ) as urlopen,
                ):
                    fetch_runtime.send(
                        "https://example.test/", "GET", {}, False, False, Mock()
                    )
                self.assertEqual(
                    urlopen.call_args.kwargs["headers"].get("accept-encoding"),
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
