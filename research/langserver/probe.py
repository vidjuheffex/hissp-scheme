"""Probe scheme-langserver 2.3.0 over real LSP; research only, not product tests.

No Scheme or Python fixture is evaluated. Unsupported analysis is evidence,
not a test failure. A working pure-Scheme control gates interpretation.
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import re
import shutil
import subprocess
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parents[2]
METHODS = ("definition", "hover", "documentHighlight", "references", "completion")


class LSP:
    def __init__(self, command, workspace, output):
        self.stderr = (output / "stderr.txt").open("wb")
        self.process = subprocess.Popen(
            [str(command), "--top-environment", "R7RS", "--file-filter", "scm,sld",
             "--multi-thread", "disable", "--type-inference", "disable",
             "--auto-expand", "disable", "--log-path", str(output / "server.log")],
            cwd=workspace, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=self.stderr,
        )
        self.messages = queue.Queue()
        self.trace = []
        self.next_id = 0
        self.output = output
        self.reader = threading.Thread(target=self.read_messages, daemon=True)
        self.reader.start()

    def read_messages(self):
        stream = self.process.stdout
        try:
            while True:
                headers = {}
                while True:
                    line = stream.readline()
                    if not line:
                        raise EOFError("server stdout closed")
                    if line in (b"\r\n", b"\n"):
                        break
                    key, sep, value = line.partition(b":")
                    if not sep:
                        raise ValueError(f"not an LSP header: {line[:200]!r}")
                    headers[key.strip().lower()] = value.strip()
                size = int(headers[b"content-length"])
                if size < 0 or size > 32 * 1024 * 1024:
                    raise ValueError(f"invalid LSP message size {size}")
                body = stream.read(size)
                if len(body) != size:
                    raise EOFError("short LSP body")
                self.messages.put(json.loads(body))
        except Exception as error:
            self.messages.put(error)

    def send(self, message):
        self.trace.append({"client": message})
        data = json.dumps(message, ensure_ascii=False).encode("utf-8")
        self.process.stdin.write(
            f"Content-Length: {len(data)}\r\n\r\n".encode("ascii") + data
        )
        self.process.stdin.flush()

    def notify(self, method, params=None):
        message = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            message["params"] = params
        self.send(message)

    def request(self, method, params=None, timeout=45):
        self.next_id += 1
        identifier = self.next_id
        message = {"jsonrpc": "2.0", "id": identifier, "method": method}
        if params is not None:
            message["params"] = params
        self.send(message)
        deadline = time.monotonic() + timeout
        while True:
            try:
                response = self.messages.get(timeout=max(0, deadline - time.monotonic()))
            except queue.Empty as error:
                raise TimeoutError(method) from error
            if isinstance(response, Exception):
                raise response
            self.trace.append({"server": response})
            if "method" in response and "id" in response:
                # The server must not wait on a client request we don't implement.
                reply = {"jsonrpc": "2.0", "id": response["id"]}
                if response["method"] == "workspace/configuration":
                    reply["result"] = [None for _ in response.get("params", {}).get("items", [])]
                elif response["method"] in ("client/registerCapability", "client/unregisterCapability"):
                    reply["result"] = None
                else:
                    reply["error"] = {"code": -32601, "message": "Unsupported client request"}
                self.send(reply)
                continue
            if "method" not in response and str(response.get("id")) == str(identifier):
                return response

    def initialize(self, workspace):
        response = self.request("initialize", {
            "processId": os.getpid(),
            "rootUri": workspace.as_uri(),
            "rootPath": str(workspace),
            "workspaceFolders": [{"uri": workspace.as_uri(), "name": workspace.name}],
            "capabilities": {
                "textDocument": {"hover": {"contentFormat": ["markdown", "plaintext"]}},
                "workspace": {"workspaceFolders": True},
            },
            "clientInfo": {"name": "ocotillo-language-server-spike"},
        }, timeout=120)
        if "error" in response or not isinstance(response.get("result"), dict):
            raise RuntimeError(f"initialize failed: {response}")
        self.notify("initialized", {})
        return response["result"]

    def open(self, path, text):
        self.notify("textDocument/didOpen", {
            "textDocument": {"uri": path.as_uri(), "languageId": "scheme",
                             "version": 1, "text": text},
        })

    def close(self):
        try:
            if self.process.poll() is None:
                self.request("shutdown", timeout=8)
                self.notify("exit")
                self.process.wait(timeout=5)
        except (Exception, KeyboardInterrupt):
            pass
        finally:
            if self.process.poll() is None:
                self.process.kill()
            self.process.wait()
            self.reader.join(timeout=2)
            self.stderr.close()
            (self.output / "transcript.json").write_text(
                json.dumps(self.trace, ensure_ascii=False, indent=2), encoding="utf-8"
            )


def write(workspace, name, text):
    path = workspace / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def position(source, anchor, token):
    if source.count(anchor) != 1:
        raise ValueError(f"anchor not unique: {anchor!r}")
    start = source.index(anchor) + anchor.index(token)
    inside = start + min(1, len(token) - 1)
    line = source.count("\n", 0, inside)
    column_text = source[source.rfind("\n", 0, inside) + 1:inside]
    return {"line": line, "character": len(column_text.encode("utf-16-le")) // 2}


def normalize_location(workspace, path, item):
    uri = item.get("uri", item.get("targetUri", path.as_uri()))
    range_ = item.get("targetSelectionRange", item.get("range"))
    result = {"uri": uri, "range": range_}
    try:
        target = Path(unquote(urlparse(uri).path))
        if target.is_relative_to(workspace):
            result["file"] = str(target.relative_to(workspace))
        else:
            result["file"] = str(target)
        if range_ and target.is_file():
            lines = target.read_text(encoding="utf-8").splitlines()
            a, b = range_["start"], range_["end"]
            if a["line"] == b["line"] and a["line"] < len(lines):
                # Fixtures use ASCII identifiers; slice by UTF-16 code units.
                line = lines[a["line"]].encode("utf-16-le")
                result["text"] = line[2*a["character"]:2*b["character"]].decode(
                    "utf-16-le", errors="replace")
            elif a["line"] < len(lines):
                result["text"] = lines[a["line"]][:200]
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        pass
    return result


def hover_text(result):
    if isinstance(result, dict):
        return hover_text(result.get("contents", result.get("value", "")))
    if isinstance(result, list):
        return "\n".join(hover_text(value) for value in result)
    return result if isinstance(result, str) else ""


def summarize(workspace, path, method, response, token):
    if "error" in response:
        return {"error": response["error"]}
    result = response.get("result")
    if method in ("definition", "references", "documentHighlight"):
        items = result if isinstance(result, list) else [result] if isinstance(result, dict) else []
        return {"count": len(items),
                "locations": [normalize_location(workspace, path, item)
                              for item in items[:30] if isinstance(item, dict)]}
    if method == "hover":
        return {"text": hover_text(result)[:3000]}
    if method == "completion":
        items = result.get("items", []) if isinstance(result, dict) else result or []
        labels = [item.get("label", "") for item in items if isinstance(item, dict)]
        return {"count": len(labels), "exact_label": token in labels,
                "matching_labels": [name for name in labels if token in name][:20]}
    if method == "diagnostic":
        items = result.get("items", []) if isinstance(result, dict) else result or []
        return {"count": len(items), "codes": dict(Counter(
            str(item.get("code", "?")) for item in items if isinstance(item, dict))),
            "messages": [item.get("message") for item in items[:30] if isinstance(item, dict)]}
    return result


def fixtures(workspace, scenario):
    """Return (file, source, [(label, unique anchor, identifier)])."""
    cases = []

    def case(name, source, *queries):
        path = write(workspace, name, source)
        cases.append((path, source, queries))

    if scenario == "control":
        write(workspace, "probe.sld", """(define-library (probe lib)
  (export bump with-value)
  (import (scheme base))
  (begin
    ;; Add one to a number.
    (define (bump n) (+ n 1))
    (define-syntax with-value
      (syntax-rules ()
        ((_ v expr body) (let ((v expr)) body))))))
""")
        case("main.scm", """(import (scheme base) (probe lib))
(define answer (bump 4))
(define another (bump 5))
(let ((bump (lambda (x) (* x 2))))
  (bump 6))
(with-value bound 7 (+ bound 1))
""",
             ("plain import", "(probe lib)", "lib"),
             ("imported use", "(bump 4)", "bump"),
             ("local shadow", "(bump 6)", "bump"),
             ("macro name", "(with-value bound", "with-value"),
             ("macro-generated local", "(+ bound 1)", "bound"))
        case("transforms.scm", """(import (scheme base)
        (prefix (probe lib) p:)
        (rename (only (probe lib) bump) (bump increment)))
(p:bump 8)
(increment 9)
""",
             ("prefixed use", "(p:bump 8)", "p:bump"),
             ("renamed nested import", "(increment 9)", "increment"))
        case("editing.scm", """(import (scheme base) (probe lib))
(define local-value (bump 3))
(+ local-value 4)
""", ("before edit", "(+ local-value 4)", "local-value"))
    elif scenario in ("hybrid", "hybrid-stub"):
        # These are ordinary Ocotillo imports, not R7RS library names.
        write(workspace, "probe_impl.py", '''def increment(value: int) -> int:
    """Add one, implemented in Python."""
    return value + 1
''')
        bridge = """(define-library (probe bridge)
  (export wrapped direct)
  (import (scheme base) (prefix probe_impl py-))
  (begin
    ;; Public Scheme wrapper.
    (define (wrapped n) (py-increment n))
    (define direct py-increment)))
"""
        direct_import = "probe_impl"
        if scenario == "hybrid-stub":
            # An experiment, NOT a proposed change to Ocotillo syntax.
            # A synthetic R7RS export stub alone requires a virtual-source
            # adaptation: wrap the bare Python module import in a list.
            write(workspace, "probe_impl.sld", """(define-library (probe_impl)
  (export increment)
  (import (scheme base))
  (begin
    ;; Add one, implemented in Python.
    (define (increment value) (error "editor-only stub"))))
""")
            bridge = bridge.replace("prefix probe_impl", "prefix (probe_impl)")
            direct_import = "(probe_impl)"
        case("bridge.sld", bridge,
             ("Python target inside wrapper", "(py-increment n)", "py-increment"),
             ("Python alias RHS", "(define direct py-increment)", "py-increment"))
        case("use.scm", """(import (scheme base) (probe bridge))
(wrapped 5)
(direct 6)
""", ("Scheme wrapper", "(wrapped 5)", "wrapped"),
             ("Scheme alias", "(direct 6)", "direct"))
        case("direct.scm", f"""(import (scheme base) (only {direct_import} increment))
(define result (increment 7))
(let ((increment (lambda (n) (+ n 10))))
  (increment 8))
""", ("Python import use", "(increment 7)", "increment"),
             ("local despite Python import", "(increment 8)", "increment"))
    else:
        for suffix in ("*.sld", "*.scm"):
            for path in (ROOT / "ocotillo").rglob(suffix):
                dest = workspace / "bundled" / path.relative_to(ROOT / "ocotillo")
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, dest)
        case("futures.scm", """(import (scheme base) (concurrency futures))
(define job (future (+ 1 2)))
(touch job)
(let ((touch display))
  (touch "local"))
""", ("futures import", "(concurrency futures)", "futures"),
             ("future macro", "(future (+ 1 2))", "future"),
             ("touch procedure", "(touch job)", "touch"),
             ("local shadow", '(touch "local")', "touch"))
        case("fetch.scm", """(import (scheme base) (net fetch))
(define response (fetch "http://example.invalid/"))
(response-status response)
(abort-signal-timeout 1)
""", ("fetch import", "(net fetch)", "fetch"),
             ("fetch procedure", '(fetch "http://example.invalid/")', "fetch"),
             ("response accessor", "(response-status response)", "response-status"),
             ("Python-backed alias", "(abort-signal-timeout 1)", "abort-signal-timeout"))
        case("python.scm", """(import (scheme base) (only json dumps)
        (prefix os.path path-))
(dumps 1)
(path-basename "a/b")
(define independent 2)
(+ independent 3)
""", ("Python json", "(dumps 1)", "dumps"),
             ("prefixed Python import", '(path-basename "a/b")', "path-basename"),
             ("local despite Python imports", "(+ independent 3)", "independent"))
        case("dots.scm", """(import (scheme base) (scheme python))
(math..floor 3.5)
(.upper "hello")
(define obj 42)
obj.real
""", ("Python module attribute", "(math..floor 3.5)", "math..floor"),
             ("Python method", '(.upper "hello")', ".upper"),
             ("Python object attribute", "obj.real", "obj.real"))
        path = workspace / "bundled/net/net_fetch.sld"
        cases.append((path, path.read_text(encoding="utf-8"),
                      (("actual Python alias RHS",
                        "(define abort-signal-timeout abort-timeout-signal)",
                        "abort-timeout-signal"),)))
    return cases


def probe(server, workspace, path, source, label, anchor, token):
    params = {"textDocument": {"uri": path.as_uri()},
              "position": position(source, anchor, token)}
    report = {"label": label, "token": token, "position": params["position"]}
    for method in METHODS:
        args = dict(params)
        if method == "references":
            args["context"] = {"includeDeclaration": True}
        if method == "completion":
            args["context"] = {"triggerKind": 1}
            # Ask after the complete name, the position an editor uses for completion.
            args["position"] = dict(params["position"])
            args["position"]["character"] += len(token) - min(1, len(token)-1)
        response = server.request("textDocument/" + method, args)
        report[method] = summarize(workspace, path, method, response, token)
    return report


def run_scenario(binary, output, scenario):
    folder = output / scenario
    folder.mkdir()
    report = {"scenario": scenario, "files": []}
    with tempfile.TemporaryDirectory(prefix="ocotillo-lsp-") as tmp:
        workspace = Path(tmp).resolve()
        cases = fixtures(workspace, scenario)
        server = LSP(binary, workspace, folder)
        try:
            report["initialize"] = server.initialize(workspace)
            for path, source, queries in cases:
                server.open(path, source)
                file_report = {"file": str(path.relative_to(workspace)), "queries": []}
                report["files"].append(file_report)
                print(f"{scenario}: {file_report['file']}", flush=True)
                for label, anchor, token in queries:
                    file_report["queries"].append(
                        probe(server, workspace, path, source, label, anchor, token)
                    )
                diagnostic = server.request("textDocument/diagnostic",
                                            {"textDocument": {"uri": path.as_uri()}})
                file_report["diagnostics"] = summarize(
                    workspace, path, "diagnostic", diagnostic, "")
                if scenario == "control" and path.name == "editing.scm":
                    # Send a normal incremental edit creating an incomplete expression.
                    partial = "(+ local-value "
                    line = source.splitlines()[-1]
                    server.notify("textDocument/didChange", {
                        "textDocument": {"uri": path.as_uri(), "version": 2},
                        "contentChanges": [{"range": {
                            "start": {"line": 2, "character": 0},
                            "end": {"line": 2, "character": len(line)}},
                            "text": partial}],
                    })
                    updated = source.replace(line, partial)
                    file_report["queries"].append(probe(
                        server, workspace, path, updated, "incomplete buffer",
                        partial, "local-value"))
        except Exception as error:
            report["failure"] = f"{type(error).__name__}: {error}"
        finally:
            server.close()
    (folder / "results.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def print_report(report):
    print(f"\n=== {report['scenario']} ===")
    if "failure" in report:
        print("PROTOCOL FAILURE:", report["failure"])
    for file in report["files"]:
        print(f"\n{file['file']}")
        for q in file["queries"]:
            defs = q["definition"]
            targets = [f"{loc.get('file', loc.get('uri'))}:{loc.get('range', {}).get('start', {}).get('line', '?')}:{loc.get('text', '')}"
                       for loc in defs.get("locations", [])]
            hover = q["hover"].get("text", "").replace("\n", " ")[:220]
            highlights = q["documentHighlight"]
            locations = [(loc.get("range"), loc.get("text")) for loc in highlights.get("locations", [])]
            print(f"  {q['label']}: def={targets or defs.get('error', [])}; "
                  f"hover={hover!r}; highlights={locations or highlights.get('error', [])}; "
                  f"references={q['references'].get('count', q['references'].get('error'))}; "
                  f"completion={q['completion'].get('exact_label', q['completion'].get('error'))}")
        print("  diagnostics:", file.get("diagnostics", {}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--scenario", choices=("control", "hybrid", "hybrid-stub", "ocotillo"),
                        action="append")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    reports = []
    for scenario in args.scenario or ("control", "hybrid", "hybrid-stub", "ocotillo"):
        report = run_scenario(args.binary.resolve(), output, scenario)
        reports.append(report)
        print_report(report)
    (output / "results.json").write_text(
        json.dumps(reports, ensure_ascii=False, indent=2), encoding="utf-8")
    control = next((r for r in reports if r["scenario"] == "control"), None)
    if control is not None:
        queries = [q for file in control["files"] for q in file["queries"]]
        imported = next((q for q in queries if q["label"] == "imported use"), {})
        local = next((q for q in queries if q["label"] == "local shadow"), {})
        imported_ok = any(loc.get("file") == "probe.sld"
                          for loc in imported.get("definition", {}).get("locations", []))
        local_ok = any(loc.get("file") == "main.scm"
                       for loc in local.get("definition", {}).get("locations", []))
        print("\nCONTROL", {"imported_definition": imported_ok,
                            "local_definition": local_ok,
                            "protocol_failure": control.get("failure")})
        if not imported_ok or not local_ok or "failure" in control:
            return 1
    return int(any("failure" in report for report in reports))


if __name__ == "__main__":
    raise SystemExit(main())
