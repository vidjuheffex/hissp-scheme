"""Loopback HTTP origins for the Scheme Fetch suite."""

import gzip
import zlib
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def _raw_response(fields, body=b"", *, version=b"HTTP/1.1", status=b"200 OK"):
    return version + b" " + status + b"\r\nConnection: close\r\n" + fields + b"\r\n" + body


# Deliberately malformed responses must bypass BaseHTTPRequestHandler's
# header serializer. These endpoints are available only on the local fixture.
FRAMING_RESPONSES = {
    "length-list": _raw_response(
        b"Content-Length: 3, 003\r\nContent-Length: 3\r\n", b"abc"),
    "length-empty-members": _raw_response(b"Content-Length: ,3,,03,\r\n", b"abc"),
    "length-empty-member-short": _raw_response(b"Content-Length: ,3,,03,\r\n", b"a"),
    "length-negative": _raw_response(b"Content-Length: -1\r\n", b"abc"),
    "length-signed": _raw_response(b"Content-Length: +3\r\n", b"abc"),
    "length-nondigit": _raw_response(b"Content-Length: 3x\r\n", b"abc"),
    "length-underscore": _raw_response(b"Content-Length: 0_3\r\n", b"abc"),
    "length-empty": _raw_response(b"Content-Length: \t\r\n", b"abc"),
    "length-empty-list": _raw_response(b"Content-Length: ,,\r\n", b"abc"),
    "length-conflict": _raw_response(b"Content-Length: 3\r\nContent-Length: 4\r\n", b"abc"),
    "length-conflict-list": _raw_response(b"Content-Length: 3,4\r\n", b"abc"),
    "length-transfer": _raw_response(
        b"Content-Length: 3\r\nTransfer-Encoding: chunked\r\n", b"3\r\nabc\r\n0\r\n\r\n"),
    "transfer-chain": _raw_response(b"Transfer-Encoding: gzip, chunked\r\n", b"0\r\n\r\n"),
    "transfer-nonfinal-chunked": _raw_response(b"Transfer-Encoding: chunked, gzip\r\n", b"0\r\n\r\n"),
    "transfer-repeated": _raw_response(
        b"Transfer-Encoding: chunked\r\nTransfer-Encoding: chunked\r\n", b"0\r\n\r\n"),
    "transfer-empty": _raw_response(b"Transfer-Encoding: \r\n", b""),
    "transfer-parameter": _raw_response(b"Transfer-Encoding: chunked; x=y\r\n", b"0\r\n\r\n"),
    "transfer-http10": _raw_response(
        b"Transfer-Encoding: chunked\r\n", b"0\r\n\r\n", version=b"HTTP/1.0"),
    "chunk-valid": _raw_response(
        b"Transfer-Encoding: \tChUnKeD \t\r\n",
        b'3 ; meta="a\\\"b"; flag\r\nabc\r\n'
        b"2;foo=bar\r\nde\r\n0;end\r\nX-Trailer: hidden\r\n\r\n"),
    "chunk-empty": _raw_response(b"Transfer-Encoding: chunked\r\n", b"00\r\n\r\n"),
    "chunk-bad-size": _raw_response(b"Transfer-Encoding: chunked\r\n", b"0x3\r\nabc\r\n0\r\n\r\n"),
    "chunk-signed-size": _raw_response(b"Transfer-Encoding: chunked\r\n", b"+3\r\nabc\r\n0\r\n\r\n"),
    "chunk-bare-lf": _raw_response(b"Transfer-Encoding: chunked\r\n", b"3\nabc\r\n0\r\n\r\n"),
    "chunk-bad-extension": _raw_response(
        b"Transfer-Encoding: chunked\r\n", b'3;x="unterminated\r\nabc\r\n0\r\n\r\n'),
    "chunk-bad-delimiter": _raw_response(b"Transfer-Encoding: chunked\r\n", b"3\r\nabcXX0\r\n\r\n"),
    "chunk-short-data": _raw_response(b"Transfer-Encoding: chunked\r\n", b"3\r\nab"),
    "chunk-missing-last": _raw_response(b"Transfer-Encoding: chunked\r\n", b"3\r\nabc\r\n"),
    "chunk-missing-trailer-end": _raw_response(b"Transfer-Encoding: chunked\r\n", b"0\r\nX-Trailer: v\r\n"),
    "chunk-missing-empty-trailer": _raw_response(b"Transfer-Encoding: chunked\r\n", b"0\r\n"),
    "chunk-trailer-bare-lf": _raw_response(b"Transfer-Encoding: chunked\r\n", b"0\r\n\n"),
    "chunk-malformed-trailer": _raw_response(b"Transfer-Encoding: chunked\r\n", b"0\r\nNoColon\r\n\r\n"),
    "headers-ows": _raw_response(
        b"Content-Length:\t3 \t\r\nX-Item: \tfirst \t\r\n"
        b"x-item: second\t\r\nX-Folded: one \t\r\n\t two \t\r\nX-Octet: \xff\r\n"
        b"Set-Cookie: a=1 \r\nSet-Cookie: b=2\t\r\n", b"abc"),
    "headers-invalid-name": _raw_response(b"Content-Length : 3\r\n", b"abc"),
    "headers-control": _raw_response(b"X-Value: a\x00b\r\n", b""),
    "headers-fold-without-field": b"HTTP/1.1 200 OK\r\n folded\r\nConnection: close\r\n\r\n",
    "headers-incomplete": b"HTTP/1.1 200 OK\r\nContent-Length: 3\r\n",
    "headers-lf": b"HTTP/1.1 200 OK\nConnection: close\nContent-Length: 3\n\nabc",
    "headers-long": _raw_response(b"X-Long: " + b"a" * 65536 + b"\r\n"),
    "headers-too-many": _raw_response(b"X-Field: value\r\n" * 101),
    "http10": _raw_response(b"Content-Length: 3\r\n", b"abc", version=b"HTTP/1.0"),
    "http-unknown-version": _raw_response(b"", version=b"HTTP/2.0"),
    "head-metadata": _raw_response(b"Content-Length: 123\r\n"),
    "not-modified": _raw_response(b"Transfer-Encoding: gzip, chunked\r\n", status=b"304 Not Modified"),
    "close-delimited": _raw_response(b"", b"abc"),
    "redirect-ows": _raw_response(
        b"Content-Length: 0\r\nLocation: \t/target/trimmed \t\r\n", status=b"302 Found"),
}


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def handle_one_request(self):
        # Closing unread bodies and redirects can reset an idle keep-alive socket.
        try:
            super().handle_one_request()
        except (ConnectionResetError, BrokenPipeError):
            self.close_connection = True

    def do_GET(self):
        self.reply()

    do_HEAD = do_POST = do_PUT = do_GET

    def log_message(self, *args):
        pass

    def reply(self):
        path = self.path
        status, headers, data = 200, [], b""
        if self.headers.get("Transfer-Encoding") == "chunked":
            chunks = []
            while size := int(self.rfile.readline().strip(), 16):
                chunks.append(self.rfile.read(size))
                self.rfile.readline()
            self.rfile.readline()
            body = b"".join(chunks)
        else:
            body = self.rfile.read(int(self.headers.get("Content-Length", "0")))

        if path.startswith("/framing/"):
            name = path.removeprefix("/framing/").partition("?")[0]
            self.wfile.write(FRAMING_RESPONSES[name])
            self.close_connection = True
            return
        if path == "/level":
            data = b'\xef\xbb\xbf{"level":4,"tiles":[1,2]} \n'
            headers = [("X-Item", "one"), ("X-Item", "two")]
        elif path == "/gated":
            data = b"ready"
        elif path in ("/wait-headers", "/wait-body"):
            gate, release = self.server.gates[path]
            if path == "/wait-body":
                self.send_response(200)
                self.send_header("Content-Length", "5")
                self.end_headers()
            gate.set()
            if not release.wait(5):
                self.close_connection = True
                return
            if path == "/wait-body":
                self.wfile.write(b"ready")
                return
        elif path.startswith("/together/"):
            try:
                self.server.together.wait()
                data = path.removeprefix("/together/").encode()
            except threading.BrokenBarrierError:
                status, data = 503, b"requests did not overlap"
        elif path == "/informational":
            self.wfile.write(b"HTTP/1.1 100 Continue\r\n\r\n"
                             b"HTTP/1.1 103 Early Hints\r\nLink: </a>\r\n\r\n"
                             b"HTTP/1.1 102 Processing\r\n\r\n")
            data = b"final"
        elif path == "/upgrade":
            self.wfile.write(b"HTTP/1.1 101 Switching Protocols\r\n"
                             b"Connection: Upgrade\r\nUpgrade: example\r\n\r\n")
            self.close_connection = True
            return
        elif path == "/deflate":
            headers, data = [("Content-Encoding", "deflate")], zlib.compress(b"abc" * 1000)
        elif path == "/stacked":
            headers = [("Content-Encoding", "gzip, deflate")]
            data = zlib.compress(gzip.compress(b"abc" * 1000))
        elif path == "/unsupported-coding":
            headers = [("Content-Encoding", "gzip, future-coding")]
            data = b"encoded unchanged"
        elif path == "/gzip-members":
            headers = [("Content-Encoding", "gzip")]
            data = gzip.compress(b"a" * 100000) + gzip.compress(b"b" * 100000)
        elif path == "/truncated-gzip":
            headers = [("Content-Encoding", "gzip")]
            data = gzip.compress(b"abc" * 1000)[:-6]
        elif path == "/truncated-deflate":
            headers = [("Content-Encoding", "deflate")]
            data = zlib.compress(b"abc" * 1000)[:-2]
        elif path == "/deflate-trailing":
            headers = [("Content-Encoding", "deflate")]
            data = zlib.compress(b"abc") + b"trailing"
        elif path in ("/gzip", "/broken-gzip"):
            headers = [("Content-Encoding", "gzip")]
            data = gzip.compress(b"abc" * 1000) if path == "/gzip" else b"invalid gzip"
        elif path == "/echo":
            data = body
            headers = [
                ("Content-Type", self.headers.get("Content-Type", "")),
                ("X-Method", self.command),
                ("X-Type", self.headers.get("Content-Type", "")),
                ("X-Auth", self.headers.get("Authorization", "")),
                ("X-Cookie", self.headers.get("Cookie", "")),
                ("X-Proxy-Auth", self.headers.get("Proxy-Authorization", "")),
                ("X-Accept-Encoding", self.headers.get("Accept-Encoding", "")),
            ]
        elif path == "/cross":
            status, headers = 302, [("Location", self.server.other_origin + "/echo")]
        elif path == "/cross-reference":
            status, headers = 302, [("Location", self.server.other_origin.removeprefix("http:") + "/echo")]
        elif path == "/same-reference":
            status, headers = 302, [("Location", f"//127.0.0.1:{self.server.server_port}/echo")]
        elif path == "/url/redirect":
            status, headers = 302, [("Location", "../target//a%2fb?")]
        elif path == "/query-redirect?old":
            status, headers = 302, [("Location", "?")]
        elif path == "/query-redirect?" or path.startswith("/target"):
            data = self.requestline.split()[1].encode("ascii")
        elif path == "/bad-redirect":
            status, headers = 302, [("Location", "http://[v1.a]/")]
        elif path.startswith("/r/"):
            status, headers = int(path[3:]), [("Location", "../echo")]
        elif path == "/loop":
            status, headers = 302, [("Location", "/loop")]
        elif path == "/invalid-location":
            status, headers = 302, [("Location", "file:///tmp/invalid")]
        elif path == "/two-locations":
            status, headers = 302, [("Location", "/echo"), ("Location", "/level")]
        elif path == "/extra":
            data = b"1 2"
        elif path == "/empty":
            status = 204
        elif path == "/text":
            data = b"\xef\xbb\xbffoo\xff"
        elif path == "/truncated":
            self.send_response(200)
            self.send_header("Content-Length", "100")
            self.end_headers()
            self.wfile.write(b"incomplete")
            self.close_connection = True
            return
        elif path == "/disconnect":
            self.close_connection = True
            return
        else:
            status, data = 404, b"missing"
        self.send_response(status)
        for name, value in headers:
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if path == "/gated" and not self.server.release_body.wait(3):
            data = (
                b"early"  # Indicates the client waited for the body before returning.
            )
        if self.command != "HEAD":
            self.wfile.write(data)


@contextmanager
def _origin(tls=None):
    with ThreadingHTTPServer(("127.0.0.1", 0), _Handler) as server:
        if tls is not None:
            server.socket = tls.wrap_socket(server.socket, server_side=True)
        scheme = "https" if tls is not None else "http"
        thread = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.02}
        )
        thread.start()
        try:
            yield server, f"{scheme}://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


@contextmanager
def fetch_server():
    with _origin() as (server, url), _origin() as (_, other_url):
        server.other_origin = other_url
        server.release_body = threading.Event()
        server.together = threading.Barrier(3, timeout=5)
        server.gates = {
            path: (threading.Event(), threading.Event())
            for path in ("/wait-headers", "/wait-body")
        }

        def wait_for_request(path):
            return server.gates[path][0].wait(5)

        try:
            yield url, server.release_body.set, wait_for_request
        finally:
            server.release_body.set()
            for _, release in server.gates.values():
                release.set()


def call_with_fetch_server(proc):
    with fetch_server() as args:
        return proc(*args)


if __name__ == "__main__":
    # Standalone fixture service for any Scheme implementing the draft.
    with fetch_server() as (origin, release_body, _):
        release_body()
        print(origin, flush=True)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
