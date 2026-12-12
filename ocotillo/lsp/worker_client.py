"""Bounded, reusable subprocess transport for source analysis.

One server owns one worker. Requests are sequential; the wall-clock timeout
covers both writing the request and reading its result. On a timeout or
broken protocol we kill the worker and forget its caches. No Scheme code
is evaluated in either process.
"""

from __future__ import annotations

import queue
import subprocess
import sys
import threading

from ocotillo.lsp.protocol import read_message, write_message

MAX_OUTPUT = 16 * 1024 * 1024
MAX_REQUESTS = 32


class WorkerClient:
    def __init__(self, timeout):
        self.timeout = timeout
        self.process = None
        self.requests = 0

    def start(self):
        self.close()
        self.process = subprocess.Popen(
            [sys.executable, "-I", "-B", "-m", "ocotillo.lsp.worker", "--serve"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            # Diagnostics go to the server's stderr, never its LSP stream.
            stderr=None,
        )
        self.requests = 0

    def close(self):
        process, self.process = self.process, None
        self.requests = 0
        if process is not None:
            if process.poll() is None:
                process.kill()
            process.wait()
            process.stdin.close()
            process.stdout.close()

    def analyze(self, request):
        if (self.process is None or self.process.poll() is not None
                or self.requests >= MAX_REQUESTS):
            self.start()
        process = self.process
        replies = queue.Queue(maxsize=1)

        def exchange():
            try:
                write_message(process.stdin, request)
                response = read_message(process.stdout, max_message=MAX_OUTPUT)
                if not isinstance(response, dict):
                    raise RuntimeError("analysis worker closed its response stream")
                replies.put(response)
            except Exception as error:
                replies.put(error)

        # Waiting in the server thread is bounded even if a worker never
        # reads the request. No concurrent analysis or shared compiler state
        # is introduced in the editor's process.
        thread = threading.Thread(target=exchange, daemon=True)
        thread.start()
        try:
            response = replies.get(timeout=self.timeout)
        except queue.Empty:
            # Kill before joining or closing pipes: the exchange thread can
            # be blocked inside either pipe's buffered read/write operation.
            if process.poll() is None:
                process.kill()
            process.wait()
            thread.join()
            self.close()
            raise subprocess.TimeoutExpired(process.args, self.timeout) from None
        thread.join()
        if isinstance(response, Exception):
            self.close()
            raise RuntimeError("analysis worker communication failed") from response
        if "error" in response or "snapshot" not in response:
            self.close()
            raise RuntimeError(str(response.get("error", "invalid analysis response")))
        self.requests += 1
        return response["snapshot"]
