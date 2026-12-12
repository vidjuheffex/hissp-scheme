"""Stdio LSP test client and UTF-16 cursor helpers."""

from __future__ import annotations

import queue
import subprocess
import sys
import threading

from ocotillo.lsp.protocol import read_message, write_message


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


def marked(source):
    """Use a fixture-only marker to describe a UTF-16 completion cursor."""
    offset = source.index("¦")
    assert source.count("¦") == 1
    text = source.replace("¦", "")
    line = text.count("\n", 0, offset)
    prefix = text[text.rfind("\n", 0, offset) + 1:offset]
    return text, {"line": line, "character": len(prefix.encode("utf-16-le")) // 2}
