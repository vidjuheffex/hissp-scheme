"""Small synchronous DAP client for adapter integration tests."""

import json
import queue
import subprocess
import sys
import threading
import time
from contextlib import suppress


class Client:
    def __init__(self):
        self.process = subprocess.Popen(
            [sys.executable, "-m", "ocotillo", "dap"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        )
        self.inbox = queue.Queue()
        self.pending = []
        self.seq = 0
        threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        stream = self.process.stdout
        try:
            while True:
                headers = {}
                while (line := stream.readline()).strip():
                    name, value = line.decode().split(":", 1)
                    headers[name.lower()] = value.strip()
                if not line:
                    break
                self.inbox.put(json.loads(stream.read(int(headers["content-length"]))))
        finally:
            self.inbox.put(None)

    def send(self, command, **arguments):
        self.seq += 1
        payload = json.dumps(dict(
            seq=self.seq, type="request", command=command, arguments=arguments,
        )).encode()
        self.process.stdin.write(
            f"Content-Length: {len(payload)}\r\n\r\n".encode() + payload
        )
        self.process.stdin.flush()
        return self.seq

    def receive(self, predicate):
        deadline = time.monotonic() + 30
        while True:
            for i, message in enumerate(self.pending):
                if predicate(message):
                    return self.pending.pop(i)
            message = self.inbox.get(timeout=max(0, deadline - time.monotonic()))
            if message is None:
                raise RuntimeError("adapter closed")
            if message.get("event") == "output":
                print("OUTPUT", message.get("body", {}), flush=True)
            self.pending.append(message)

    def response(self, seq):
        message = self.receive(lambda m: m.get("type") == "response"
                               and m.get("request_seq") == seq)
        if not message.get("success"):
            raise RuntimeError(message)
        return message.get("body", {})

    def request(self, command, **arguments):
        return self.response(self.send(command, **arguments))

    def event(self, *events):
        return self.receive(lambda m: m.get("type") == "event"
                            and m.get("event") in events)

    def close(self):
        try:
            if self.process.poll() is None:
                with suppress(RuntimeError, BrokenPipeError, queue.Empty):
                    self.request("disconnect", terminateDebuggee=True)
        finally:
            self.process.stdin.close()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
            self.process.stdout.close()

