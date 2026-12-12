"""Loopback HTTP origins for the Scheme Fetch suite."""

import gzip
import zlib
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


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
