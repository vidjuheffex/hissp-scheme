"""Run a real DAP client against Ocotillo, without changing the compiler.

Feasibility probe; run with uv run --locked --with debugpy==1.8.20 python tests/debugger_probe.py.
The cold/warm/include cases are measurements, not assertions of support.
"""
import json
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory


class Client:
    def __init__(self):
        self.process = subprocess.Popen(
            [sys.executable, "-m", "debugpy.adapter"],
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
                self.request("disconnect", terminateDebuggee=True)
        finally:
            self.process.stdin.close()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
            self.process.stdout.close()


def observe(client, label):
    event = client.event("stopped", "terminated")
    print(label, event, flush=True)
    if event["event"] != "stopped":
        return None
    thread = event["body"]["threadId"]
    frames = client.request("stackTrace", threadId=thread)["stackFrames"]
    print("STACK", [(f["name"], f.get("source", {}).get("path"), f["line"])
                    for f in frames], flush=True)
    if frames:
        for scope in client.request("scopes", frameId=frames[0]["id"])["scopes"]:
            if scope["name"].lower() == "locals":
                variables = client.request("variables", variablesReference=scope["variablesReference"])
                print("LOCALS", variables["variables"], flush=True)
    return thread, frames


def probe(root, cache, target, line, commands=()):
    client = Client()
    try:
        client.request("initialize", adapterID="python", linesStartAt1=True,
                       columnsStartAt1=True, pathFormat="path")
        launch = client.send(
            "launch", module="ocotillo", python=[sys.executable],
            args=["--build-dir", str(cache), str(root / "main.scm"), "sample"],
            cwd=str(root), console="internalConsole", justMyCode=True,
            redirectOutput=True, subProcess=False,
        )
        client.event("initialized")
        source = {"path": str(target)}
        print("BREAKPOINTS", client.request(
            "setBreakpoints", source=source, breakpoints=[{"line": line}]), flush=True)
        client.request("configurationDone")
        client.response(launch)
        stopped = observe(client, "BREAKPOINT")
        if stopped is None:
            return False
        thread, frames = stopped
        hit = bool(frames and frames[0].get("source", {}).get("path") == str(target)
                   and frames[0]["line"] == line)
        client.request("setBreakpoints", source=source, breakpoints=[])
        for command in commands:
            client.request(command, threadId=thread)
            stopped = observe(client, command)
            if stopped is None:
                return hit
            thread, frames = stopped
        client.request("continue", threadId=thread)
        print("END", client.event("terminated"), flush=True)
        return hit
    finally:
        client.close()


PROGRAM = """(import (scheme base) (scheme write) (probe lib))
(define (plus-one value)
  (+ value 1))
(define (outer item)
  (let ((next-value (plus-one item)))
    (+ next-value 2)))
(define (count-down n acc)
  (if (= n 0)
      acc
      (count-down (- n 1) (+ acc n))))
(write (outer 7))
(newline)
(write (library-value 8))
(newline)
(write (included-value 9))
(newline)
(write (count-down 5 0))
(newline)
"""

LIBRARY = """(define-library (probe lib)
  (export library-value included-value)
  (import (scheme base))
  (begin
    (define (library-value input)
      (+ input 100)))
  (include "fragment.scm"))
"""

FRAGMENT = """; Included source has its own filename and line positions.

(define (included-value input)
  (+ input 200))
"""

METADATA = """import sys
from ocotillo.cli import run
run(sys.argv[1], ['sample'], build_dir=sys.argv[2])
for name in ('__main__', 'probe_lib'):
    module = sys.modules[name]
    for key, value in vars(module).items():
        if key in ('outer', 'plus__one', 'count__down', 'library__value', 'included__value'):
            code = getattr(getattr(value, '_scheme_raw', value), '__code__', None)
            if code is not None:
                print('CODE', name, key, code.co_filename, code.co_firstlineno,
                      sorted({n for _, _, n in code.co_lines() if n is not None}),
                      code.co_varnames, code.co_freevars)
"""


def main():
    with TemporaryDirectory() as temp:
        root = Path(temp)
        script = root / "main.scm"
        library = root / "probe_lib.sld"
        fragment = root / "fragment.scm"
        script.write_text(PROGRAM, encoding="utf8")
        library.write_text(LIBRARY, encoding="utf8")
        fragment.write_text(FRAGMENT, encoding="utf8")
        results = {}
        for label, cache, file, line, commands in (
            ("script", root / "script-cache", script, 5, ("stepIn", "stepOut", "next")),
            ("library-cold", root / "library-cache", library, 6, ()),
            ("library-warm", root / "library-cache", library, 6, ()),
            ("include-cold", root / "include-cache", fragment, 4, ()),
            ("tail-call", root / "script-cache", script, 10, ("next",)),
        ):
            print("\nCASE", label, flush=True)
            results[label] = probe(root, cache, file, line, commands)
            print("CACHE", [p.name for p in sorted(cache.glob("probe_lib*"))], flush=True)
        for label in ("cold", "warm"):
            print("\nCODE OBJECTS", label, flush=True)
            subprocess.run([sys.executable, "-c", METADATA, str(script),
                            str(root / "metadata-cache")], check=True, cwd=root)
        print("RESULTS", json.dumps(results, sort_keys=True), flush=True)
        if not results["script"]:
            raise SystemExit("Baseline Scheme script breakpoint failed")


if __name__ == "__main__":
    main()
