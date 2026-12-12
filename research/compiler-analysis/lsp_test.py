"""Talk to the actual ocotillo lsp command over framed JSON-RPC."""

from __future__ import annotations

import io
import json
import queue
import subprocess
import sys
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from ocotillo.lsp.protocol import ProtocolError, read_message, write_message
from ocotillo.lsp.server import Server


class Client:
    def __init__(self, root, python=sys.executable):
        self.process = subprocess.Popen(
            [str(python), "-I", "-B", "-m", "ocotillo", "lsp"],
            cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.next_id = 0
        self.responses = queue.Queue()
        self.notifications = queue.Queue()
        self.reader = threading.Thread(target=self.read, daemon=True)
        self.reader.start()

    def read(self):
        try:
            while (message := read_message(self.process.stdout)) is not None:
                if "method" in message and "id" not in message:
                    self.notifications.put(message)
                else:
                    self.responses.put(message)
            self.responses.put(EOFError("server closed stdout"))
        except Exception as error:
            self.responses.put(error)

    def notify(self, method, params=None):
        message = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            message["params"] = params
        write_message(self.process.stdin, message)

    def request(self, method, params=None):
        self.next_id += 1
        message = {"jsonrpc": "2.0", "method": method, "id": self.next_id}
        if params is not None:
            message["params"] = params
        write_message(self.process.stdin, message)
        result = self.responses.get(timeout=15)
        if isinstance(result, Exception):
            raise result
        if result.get("id") != self.next_id:
            raise AssertionError(f"wrong response: {result}")
        if "error" in result:
            raise AssertionError(result["error"])
        return result["result"]

    def close(self):
        try:
            if self.process.poll() is None:
                self.request("shutdown")
                self.notify("exit")
                self.process.wait(timeout=5)
            if self.process.returncode != 0:
                raise AssertionError(self.process.stderr.read().decode())
        finally:
            if self.process.poll() is None:
                self.process.kill()
                self.process.wait()
            for stream in (self.process.stdin, self.process.stdout, self.process.stderr):
                stream.close()


def cursor(source, anchor, token):
    assert source.count(anchor) == 1, anchor
    offset = source.index(anchor) + anchor.index(token)
    line = source.count("\n", 0, offset)
    prefix = source[source.rfind("\n", 0, offset) + 1:offset]
    return {"line": line, "character": len(prefix.encode("utf-16-le")) // 2}


class ProtocolTests(unittest.TestCase):
    def test_content_length_is_bytes_and_ids_are_preserved(self):
        stream = io.BytesIO()
        message = {"jsonrpc": "2.0", "id": "α", "result": "😀"}
        write_message(stream, message)
        stream.seek(0)
        self.assertEqual(read_message(stream), message)
        self.assertIsNone(read_message(stream))

    def test_invalid_or_truncated_frames(self):
        for data in (b"Content-Length: -1\r\n\r\n",
                     b"Content-Length: 10\r\n\r\n{}",
                     b"Content-Length: 999999999\r\n\r\n"):
            with self.subTest(data=data), self.assertRaises(ProtocolError):
                read_message(io.BytesIO(data))


class LSPTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.path = self.root / "main.scm"
        self.uri = self.path.as_uri()
        self.client = Client(self.root)
        self.addCleanup(self.client.close)
        response = self.client.request("initialize", {
            "processId": None, "rootUri": self.root.as_uri(), "capabilities": {},
        })
        self.capabilities = response["capabilities"]
        self.client.notify("initialized", {})

    def write(self, name, source):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
        return path

    def open(self, source, path=None, version=1):
        path = path or self.path
        self.client.notify("textDocument/didOpen", {"textDocument": {
            "uri": path.as_uri(), "languageId": "scheme", "version": version, "text": source,
        }})

    def change(self, source, path=None, version=2):
        path = path or self.path
        self.client.notify("textDocument/didChange", {
            "textDocument": {"uri": path.as_uri(), "version": version},
            "contentChanges": [{"text": source}],
        })

    def query(self, method, source, anchor, token, **extra):
        return self.client.request("textDocument/" + method, {
            "textDocument": {"uri": self.uri},
            "position": cursor(source, anchor, token),
            **extra,
        })

    def test_actual_library_hover_definition_references_and_import_highlight(self):
        source = """(import (scheme base) (concurrency futures))
(define job (future (+ 1 2)))
(touch job)
(touch 42)
(let ((touch display))
  (touch "local"))
"""
        self.assertEqual(self.capabilities["textDocumentSync"]["change"], 1)
        self.assertTrue(self.capabilities["documentHighlightProvider"])
        self.assertTrue(self.capabilities["implementationProvider"])
        self.open(source)
        hover = self.query("hover", source, "(touch job)", "touch")
        self.assertIn("concurrency futures", hover["contents"]["value"])
        self.assertIn("Alias of", hover["contents"]["value"])
        definition, = self.query("definition", source, "(touch job)", "touch")
        self.assertTrue(definition["uri"].endswith("concurrency_futures.sld"))
        self.assertEqual(definition["range"]["end"]["character"] -
                         definition["range"]["start"]["character"], 5)
        refs = self.query("references", source, "(touch job)", "touch",
                          context={"includeDeclaration": False})
        self.assertEqual({ref["range"]["start"]["line"] for ref in refs}, {2, 3})
        highlights = self.query("documentHighlight", source, "(touch job)", "touch")
        self.assertEqual({ref["range"]["start"]["line"] for ref in highlights}, {0, 2, 3})
        local, = self.query("definition", source, '(touch "local")', "touch")
        self.assertEqual(local["uri"], self.uri)
        self.assertEqual(local["range"]["start"]["line"], 4)
        self.assertFalse(self.path.exists())

    def test_python_hover_and_implementation_without_execution(self):
        marker = self.root / "ran"
        python = self.write("danger.py", f"""from pathlib import Path
Path({str(marker)!r}).write_text("ran")
def add_one(value: int) -> int:
    \"\"\"Add one.\"\"\"
    return value + 1
""")
        source = """(import (scheme base) (only danger add-one) (net fetch))
(define increment add-one)
(increment 42)
(abort-signal-timeout 1)
"""
        self.open(source)
        hover = self.query("hover", source, "(increment 42)", "increment")["contents"]["value"]
        self.assertIn("Add one.", hover)
        self.assertIn("add_one(value: int) -> int", hover)
        definition, = self.query("definition", source, "(increment 42)", "increment")
        self.assertEqual(definition["uri"], self.uri)
        implementation, = self.query("implementation", source, "(increment 42)", "increment")
        self.assertEqual(implementation["uri"], python.as_uri())
        fetch_impl = self.query("implementation", source, "(abort-signal-timeout 1)", "abort-signal-timeout")
        self.assertTrue(any(location["uri"].endswith("fetch_abort.py") for location in fetch_impl))
        self.assertFalse(marker.exists())

    def test_unsaved_buffer_utf16_and_full_sync(self):
        source = '(import (scheme base))\n(define λ 1)\n(list "😀" λ)\n'
        self.open(source)
        definition, = self.query("definition", source, '(list "😀" λ)', "λ")
        self.assertEqual(definition["range"]["start"], {"line": 1, "character": 8})
        changed = '(import (scheme base))\n\n(define λ 1)\n(list "😀" λ)\n(+ λ'
        self.change(changed)
        definition, = self.query("definition", changed, '(list "😀" λ)', "λ")
        self.assertEqual(definition["range"]["start"]["line"], 2)
        hover = self.query("hover", changed, '(list "😀" λ)', "λ")
        self.assertIn("Partial analysis", hover["contents"]["value"])
        # Late changes must not overwrite a newer buffer.
        self.change(source, version=1)
        definition, = self.query("definition", changed, '(list "😀" λ)', "λ")
        self.assertEqual(definition["range"]["start"]["line"], 2)

    def test_dependency_overlays_and_disk_invalidation(self):
        lib_source = """(define-library (helper)
  (export hello)
  (import (scheme base))
  (begin
    ;;> Original documentation.
    (define (hello x) x)))
"""
        lib = self.write("helper.sld", lib_source)
        source = "(import (scheme base) (helper))\n(hello 1)\n"
        self.open(source)
        hover = self.query("hover", source, "(hello 1)", "hello")
        self.assertIn("Original documentation.", hover["contents"]["value"])
        self.write("helper.sld", lib_source.replace("Original documentation.", "Saved longer documentation."))
        hover = self.query("hover", source, "(hello 1)", "hello")
        self.assertIn("Saved longer documentation.", hover["contents"]["value"])
        self.open(lib_source.replace("Original documentation.", "Unsaved documentation."), lib)
        hover = self.query("hover", source, "(hello 1)", "hello")
        self.assertIn("Unsaved documentation.", hover["contents"]["value"])
        self.client.notify("textDocument/didClose", {"textDocument": {"uri": lib.as_uri()}})
        hover = self.query("hover", source, "(hello 1)", "hello")
        self.assertIn("Saved longer documentation.", hover["contents"]["value"])

    def test_macro_occurrence_can_have_two_definitions(self):
        source = """(import (scheme base))
(define-syntax twice
  (syntax-rules () ((_ n) (list (let ((n 1)) n) (let ((n 2)) n)))))
(twice x)
"""
        self.open(source)
        hover = self.query("hover", source, "(twice x)", "x")
        self.assertIn("---", hover["contents"]["value"])
        refs = self.query("documentHighlight", source, "(twice x)", "x")
        self.assertEqual(len(refs), 1)


class CacheTests(unittest.TestCase):
    def make_server(self):
        server = Server()
        self.addCleanup(server.close)
        return server

    def test_repeated_query_reuses_snapshot_and_worker_survives_edits(self):
        with TemporaryDirectory() as directory:
            path = str(Path(directory).resolve() / "main.scm")
            uri = Path(path).as_uri()
            server = self.make_server()
            server.put(path, uri, "(import (scheme base))\n(define x 1)\nx\n", 1)
            a = server.snapshot(path)
            process = server.worker.process
            self.assertIs(a, server.snapshot(path))
            self.assertEqual(server.worker.requests, 1)
            server.put(path, uri, "(import (scheme base))\n(define x 2)\nx\n", 2)
            self.assertIsNot(server.snapshot(path), a)
            self.assertEqual(server.worker.requests, 2)
            self.assertIs(server.worker.process, process)
            server.close()
            self.assertIsNotNone(process.poll())

    def test_unrelated_edit_keeps_cached_document_but_dependency_edit_does_not(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            path = str(root / "main.scm")
            dependency = root / "helper.sld"
            other = str(root / "other.scm")
            source = """(define-library (helper)
  (export answer)
  (import (scheme base))
  (begin (define answer 42)))
"""
            dependency.write_text(source, encoding="utf-8")
            server = self.make_server()
            server.put(path, Path(path).as_uri(), "(import (scheme base) (helper))\nanswer\n", 1)
            server.put(other, Path(other).as_uri(), "(import (scheme base))\n42\n", 1)
            server.put(str(dependency), dependency.as_uri(), source, 1)
            a = server.snapshot(path)
            server.put(other, Path(other).as_uri(), "(import (scheme base))\n43\n", 2)
            self.assertIs(server.snapshot(path), a)
            server.put(str(dependency), dependency.as_uri(), source.replace("42", "43"), 2)
            self.assertIsNot(server.snapshot(path), a)

    def test_worker_timeout_terminates_process_and_next_query_recovers(self):
        from ocotillo.lsp.worker_client import WorkerClient

        worker = WorkerClient(0.1)
        self.addCleanup(worker.close)
        # A deliberately stalled test subprocess, not evaluated Scheme.
        process = subprocess.Popen(
            [sys.executable, "-I", "-c", "import time; time.sleep(10)"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        self.addCleanup(process.stderr.close)
        worker.process = process
        with self.assertRaises(subprocess.TimeoutExpired):
            worker.analyze({"text": "x"})
        self.assertIsNone(worker.process)
        self.assertIsNotNone(process.poll())
        worker.timeout = 5.0
        with TemporaryDirectory() as directory:
            path = str(Path(directory).resolve() / "main.scm")
            result = worker.analyze({"path": path, "text": "(import (scheme base))\n(define x 1)\nx\n"})
            self.assertTrue(result["complete"], result["diagnostics"])
            self.assertIsNot(worker.process, process)

    def test_worker_recycles_and_discards_state(self):
        with TemporaryDirectory() as directory:
            path = str(Path(directory).resolve() / "main.scm")
            server = self.make_server()
            server.put(path, Path(path).as_uri(), "(import (scheme base))\n(define x 1)\nx\n", 1)
            server.snapshot(path)
            old = server.worker.process
            with patch("ocotillo.lsp.worker_client.MAX_REQUESTS", 1):
                server.put(path, Path(path).as_uri(), "(import (scheme base))\n(define x 2)\nx\n", 2)
                server.snapshot(path)
            self.assertIsNot(server.worker.process, old)
            self.assertIsNotNone(old.poll())

    def test_same_size_dependency_edit_with_restored_mtime_invalidates(self):
        import os

        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            path = str(root / "main.scm")
            dependency = root / "helper.sld"
            source = """(define-library (helper)
  (export answer)
  (import (scheme base))
  (begin
    ;;> AAA
    (define answer 42)))
"""
            dependency.write_text(source, encoding="utf-8")
            server = self.make_server()
            server.put(path, Path(path).as_uri(), "(import (scheme base) (helper))\nanswer\n", 1)
            snapshot = server.snapshot(path)
            old = dependency.stat()
            dependency.write_text(source.replace("AAA", "BBB"), encoding="utf-8")
            os.utime(dependency, ns=(old.st_atime_ns, old.st_mtime_ns))
            current = server.snapshot(path)
            self.assertIsNot(current, snapshot)
            hover = current.query("hover", Path(path).as_uri(), {"line": 1, "character": 0}, {})
            self.assertIn("BBB", hover["contents"]["value"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
