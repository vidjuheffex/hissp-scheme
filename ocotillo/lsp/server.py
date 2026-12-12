"""Ocotillo's experimental language server (LSP over stdio)."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import OrderedDict, defaultdict
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

from ocotillo import __version__
from ocotillo.lang.source_cache import file_stamp
from ocotillo.lsp.protocol import ProtocolError, read_message, write_message
from ocotillo.lsp.worker_client import WorkerClient

MAX_DOCUMENT = 2_000_000
MAX_OPEN_TEXT = 6_000_000
MAX_DOCUMENTS = 128
MAX_SNAPSHOTS = 4


def path_from_uri(uri):
    parsed = urlsplit(uri)
    if parsed.scheme != "file" or parsed.netloc not in ("", "localhost"):
        raise ValueError("only local file URIs are supported")
    return str(Path(url2pathname(parsed.path)).resolve())


def point(position):
    line, character = position["line"], position["character"]
    if type(line) is not int or type(character) is not int or line < 0 or character < 0:
        raise ValueError("invalid position")
    return line, character


def contains(range_, position):
    return point(range_["start"]) <= point(position) < point(range_["end"])


def unique(items):
    seen = set()
    result = []
    for item in items:
        key = json.dumps(item, sort_keys=True)
        if key not in seen:
            seen.add(key)
            result.append(item)
    return result


def prose(value):
    """Escape workspace-authored Markdown/HTML, including command links."""
    value = value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return re.sub(r"([\\`*_\[\]()#!|~])", r"\\\1", value)


def binding_locations(binding):
    return binding["definitions"] or (
        [binding["definition"]] if binding["definition"] is not None else []
    )


class Snapshot:
    def __init__(self, data):
        self.data = data
        self.lines = defaultdict(list)
        self.references = defaultdict(list)
        for event in data["occurrences"]:
            range_ = event["range"]
            for line in range(range_["start"]["line"], range_["end"]["line"] + 1):
                self.lines[line].append(event)
            self.references[event["binding"]].append(event)

    def fresh(self):
        for path, stamp in self.data["stamps"].items():
            if stamp != file_stamp(Path(path)):
                return False
        return True

    def selected(self, position):
        return [event for event in self.lines[point(position)[0]]
                if contains(event["range"], position)]

    def query(self, method, uri, position, params):
        selected = self.selected(position)
        indices = list(dict.fromkeys(event["binding"] for event in selected))
        if method == "hover":
            if not selected:
                return None
            sections = []
            for index in indices:
                binding = self.data["bindings"][index]
                events = [event for event in selected if event["binding"] == index]
                signature = binding["signature"] or binding["name"]
                language = binding["language"]
                # Escape any fence characters written by the workspace.
                fence = "~~~"
                while fence in signature:
                    fence += "~"
                section = f"{fence}{language}\n{signature}\n{fence}\n\n"
                section += prose(f"{binding['kind']} · {binding['origin']}")
                sites = list(dict.fromkeys(event["import"]["library"] for event in events
                                           if event["import"] is not None))
                if sites:
                    section += "\n\nImported from " + prose(", ".join(sites))
                if binding["status"] != "resolved":
                    section += f"\n\nSource analysis: {binding['status']}."
                if binding["documentation"]:
                    # Workspace-controlled strings are plain documentation,
                    # not raw HTML or executable editor commands.
                    text = prose(binding["documentation"])
                    section += "\n\n" + text
                if "implementation" in binding:
                    target = binding["implementation"]
                    section += "\n\nImplementation: " + prose(f"{target['origin']} · {target['name']}")
                sections.append(section)
            if not self.data["complete"]:
                sections.append("Partial analysis; some bindings may be unavailable.")
            return {"contents": {"kind": "markdown", "value": "\n\n---\n\n".join(sections)},
                    "range": selected[0]["range"]}
        if method in ("definition", "implementation"):
            locations = []
            for index in indices:
                binding = self.data["bindings"][index]
                if method == "implementation":
                    binding = binding.get("implementation")
                    while binding is not None:
                        locations.extend(binding_locations(binding))
                        binding = binding.get("implementation")
                else:
                    locations.extend(binding_locations(binding))
            return unique(locations)
        if method == "references":
            include = params.get("context", {}).get("includeDeclaration", False)
            locations = []
            for index in indices:
                locations.extend(
                    {"uri": uri, "range": event["range"]}
                    for event in self.references[index]
                    if event["role"] != "definition" or include
                )
                if include:
                    locations.extend(binding_locations(self.data["bindings"][index]))
            return unique(locations)
        if method == "documentHighlight":
            # Keep genuine references separate from the import's larger span.
            # The latter is an intentional visual cue, not a declaration or
            # reference location returned by textDocument/references.
            highlights = []
            for index in indices:
                for event in self.references[index]:
                    kind = 3 if event["role"] in ("definition", "write") else 2
                    highlights.append({"range": event["range"], "kind": kind})
            for event in selected:
                site = event["import"]
                if site and site["range"] and path_from_uri(site["range"]["uri"]) == path_from_uri(uri):
                    highlights.append({"range": site["range"]["range"], "kind": 1})
            # If the same range is both read and write (macro duplication),
            # retain the strongest kind rather than duplicate highlights.
            by_range = {}
            for item in highlights:
                key = json.dumps(item["range"], sort_keys=True)
                if key not in by_range or by_range[key]["kind"] < item["kind"]:
                    by_range[key] = item
            return list(by_range.values())
        raise KeyError(method)


@dataclass
class Document:
    uri: str
    text: str
    version: int | None


class Server:
    def __init__(self, *, library_path=(), timeout=5.0):
        self.library_path = [str(Path(path).resolve()) for path in library_path]
        self.timeout = timeout
        self.documents = {}
        self.snapshots = OrderedDict()
        self.completions = OrderedDict()
        self.worker = WorkerClient(timeout)
        self.initialized = False
        self.shutdown_requested = False
        self.publish_diagnostics = False
        self.diagnostic_versions = False
        self.outgoing = None
        self.published = {}

    def invalidate(self, path=None):
        # Completion probes are separate from real document snapshots.
        self.completions.clear()
        if path is None:
            self.snapshots.clear()
        else:
            # Incomplete snapshots might have an unresolved dependency, so
            # do not assume their known file set is exhaustive.
            for key, snapshot in tuple(self.snapshots.items()):
                if key == path or not snapshot.data["complete"] or path in snapshot.data["stamps"]:
                    del self.snapshots[key]

    def close(self):
        self.worker.close()
        self.invalidate()
        self.published.clear()

    def publish(self, uri, diagnostics, version=None):
        if not self.publish_diagnostics or self.outgoing is None:
            return
        params = {"uri": uri, "diagnostics": diagnostics}
        if self.diagnostic_versions and version is not None:
            params["version"] = version
        if self.published.get(uri) == params:
            return
        write_message(self.outgoing, {"jsonrpc": "2.0",
                      "method": "textDocument/publishDiagnostics", "params": params})
        self.published[uri] = params

    def refresh_diagnostics(self, path, snapshot=None):
        if not self.publish_diagnostics or self.outgoing is None:
            return
        doc = self.documents.get(path)
        if doc is None:
            return
        try:
            if snapshot is None:
                snapshot = self.snapshot(path)
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
            # An unavailable analyzer is not a compiler error. Clear stale
            # diagnostics, log the actual failure, and retain the server.
            print(f"Ocotillo diagnostics: {error}", file=sys.stderr)
            self.publish(doc.uri, [], doc.version)
            return
        items = []
        for diagnostic in snapshot.data["diagnostics"]:
            location = diagnostic["location"]
            if location is None or path_from_uri(location["uri"]) != path:
                continue
            items.append({
                "range": location["range"],
                "message": diagnostic["message"],
                "code": diagnostic["code"],
                "severity": diagnostic["severity"],
                "source": "ocotillo",
            })
        self.publish(doc.uri, unique(items), doc.version)

    def refresh_affected_diagnostics(self, path):
        # Refresh the edited file immediately. Clear invalidated dependent
        # diagnostics rather than blocking each edit on an entire workspace.
        # They are republished when the client queries or saves those files.
        if not self.publish_diagnostics:
            return
        for name, doc in self.documents.items():
            if name != path and name not in self.snapshots:
                self.publish(doc.uri, [], doc.version)
        self.refresh_diagnostics(path)

    def put(self, path, uri, text, version):
        if not isinstance(text, str) or len(text) > MAX_DOCUMENT:
            raise ValueError("document exceeds size limit")
        if path not in self.documents and len(self.documents) >= MAX_DOCUMENTS:
            raise ValueError("too many open documents")
        total = sum(len(doc.text) for key, doc in self.documents.items() if key != path)
        if total + len(text) > MAX_OPEN_TEXT:
            raise ValueError("open document text exceeds size limit")
        previous = self.documents.get(path)
        self.documents[path] = Document(uri, text, version)
        if previous is None:
            self.invalidate()
        elif previous.text != text:
            self.invalidate(path)

    def analysis_request(self, path):
        doc = self.documents.get(path)
        return {
            "path": path, "text": doc.text if doc is not None else None,
            "overlays": {name: value.text for name, value in self.documents.items() if name != path},
            "library_path": self.library_path,
        }

    def snapshot(self, path):
        cached = self.snapshots.get(path)
        if cached is not None and cached.fresh():
            self.snapshots.move_to_end(path)
            return cached
        self.snapshots.pop(path, None)
        request = self.analysis_request(path)
        encoded = json.dumps(request, ensure_ascii=False).encode("utf-8")
        if len(encoded) > 8 * 1024 * 1024:
            raise ValueError("analysis request exceeds size limit")
        snapshot = Snapshot(self.worker.analyze(request))
        if not snapshot.fresh():
            raise RuntimeError("a source file changed during analysis; retry the request")
        self.snapshots[path] = snapshot
        while len(self.snapshots) > MAX_SNAPSHOTS:
            self.snapshots.popitem(last=False)
        return snapshot

    def completion(self, path, position):
        return self.editor_query(path, position, "completion")

    def editor_query(self, path, position, kind):
        key = kind, path, point(position)
        cached = self.completions.get(key)
        if cached is not None and all(
                stamp == file_stamp(Path(file))
                for file, stamp in cached["stamps"].items()):
            self.completions.move_to_end(key)
            return cached[kind]
        request = self.analysis_request(path)
        request[kind] = position
        encoded = json.dumps(request, ensure_ascii=False).encode("utf-8")
        if len(encoded) > 8 * 1024 * 1024:
            raise ValueError("analysis request exceeds size limit")
        result = self.worker.analyze(request)
        if any(stamp != file_stamp(Path(file))
               for file, stamp in result["stamps"].items()):
            raise RuntimeError("a source file changed during editor query; retry the request")
        self.completions[key] = result
        self.completions.move_to_end(key)
        while len(self.completions) > MAX_SNAPSHOTS:
            self.completions.popitem(last=False)
        return result[kind]

    def initialize(self, params=None):
        if self.initialized:
            raise ValueError("server already initialized")
        self.initialized = True
        capabilities = (params or {}).get("capabilities", {})
        diagnostics = capabilities.get("textDocument", {}).get("publishDiagnostics")
        self.publish_diagnostics = isinstance(diagnostics, dict)
        self.diagnostic_versions = (self.publish_diagnostics
                                    and diagnostics.get("versionSupport", False))
        return {
            "serverInfo": {"name": "Ocotillo (experimental)", "version": __version__},
            "capabilities": {
                "positionEncoding": "utf-16",
                "textDocumentSync": {"openClose": True, "change": 1, "save": {"includeText": False}},
                "hoverProvider": True,
                "completionProvider": {"resolveProvider": False, "triggerCharacters": ["."]},
                "signatureHelpProvider": {"triggerCharacters": [" ", "("],
                                          "retriggerCharacters": [" "]},
                "definitionProvider": True,
                "implementationProvider": True,
                "referencesProvider": True,
                "documentHighlightProvider": True,
            },
        }

    def notification(self, method, params):
        if method == "initialized":
            return
        if method == "textDocument/didOpen":
            doc = params["textDocument"]
            path = path_from_uri(doc["uri"])
            self.put(path, doc["uri"], doc["text"], doc.get("version"))
            self.refresh_affected_diagnostics(path)
        elif method == "textDocument/didChange":
            doc = params["textDocument"]
            path = path_from_uri(doc["uri"])
            changes = params["contentChanges"]
            if len(changes) != 1 or "range" in changes[0]:
                raise ValueError("only full document synchronization is supported")
            current = self.documents.get(path)
            version = doc.get("version")
            if current and version is not None and current.version is not None and version <= current.version:
                return
            self.put(path, doc["uri"], changes[0]["text"], version)
            self.refresh_affected_diagnostics(path)
        elif method == "textDocument/didClose":
            uri = params["textDocument"]["uri"]
            self.documents.pop(path_from_uri(uri), None)
            self.publish(uri, [])
            self.published.pop(uri, None)
            self.invalidate()
            for doc in self.documents.values():
                self.publish(doc.uri, [], doc.version)
        elif method == "textDocument/didSave":
            self.invalidate()
            self.refresh_affected_diagnostics(path_from_uri(params["textDocument"]["uri"]))
        elif method in ("workspace/didChangeWatchedFiles",
                        "workspace/didChangeConfiguration", "workspace/didChangeWorkspaceFolders"):
            self.invalidate()
            for doc in self.documents.values():
                self.publish(doc.uri, [], doc.version)
        # Ignore notifications for unimplemented features and cancellation.
        # Diagnostics share the bounded synchronous worker. The client
        # controls edit debounce; no concurrent compiler state is needed.

    def request(self, method, params):
        if method == "initialize":
            return self.initialize(params)
        if not self.initialized:
            raise RPCError(-32002, "server not initialized")
        if method == "shutdown":
            self.shutdown_requested = True
            self.close()
            return None
        if self.shutdown_requested:
            raise RPCError(-32600, "server has shut down")
        if method in ("textDocument/hover", "textDocument/definition",
                      "textDocument/implementation", "textDocument/references",
                      "textDocument/documentHighlight", "textDocument/completion",
                      "textDocument/signatureHelp"):
            uri = params["textDocument"]["uri"]
            path = path_from_uri(uri)
            position = params["position"]
            point(position)
            if method == "textDocument/completion":
                return self.completion(path, position)
            if method == "textDocument/signatureHelp":
                return self.editor_query(path, position, "signatureHelp")
            snapshot = self.snapshot(path)
            if self.publish_diagnostics:
                self.refresh_diagnostics(path, snapshot)
            return snapshot.query(method.split("/")[-1], uri, position, params)
        raise RPCError(-32601, f"method not supported: {method}")

    def serve(self, incoming, outgoing):
        self.outgoing = outgoing
        try:
            return self._serve(incoming, outgoing)
        finally:
            self.close()
            self.outgoing = None

    def _serve(self, incoming, outgoing):
        while True:
            try:
                message = read_message(incoming)
            except ProtocolError as error:
                print(f"Ocotillo LSP protocol error: {error}", file=sys.stderr)
                return 1
            if message is None:
                return 0 if self.shutdown_requested else 1
            if not isinstance(message, dict):
                write_message(outgoing, {"jsonrpc": "2.0", "id": None,
                                        "error": {"code": -32600, "message": "invalid request"}})
                continue
            method = message.get("method")
            params = message.get("params") or {}
            if method == "exit" and "id" not in message:
                return 0 if self.shutdown_requested else 1
            if "id" not in message:
                try:
                    if self.initialized and not self.shutdown_requested:
                        self.notification(method, params)
                except (KeyError, TypeError, ValueError, OSError) as error:
                    print(f"Ocotillo LSP notification: {error}", file=sys.stderr)
                continue
            reply = {"jsonrpc": "2.0", "id": message["id"]}
            try:
                if message.get("jsonrpc") != "2.0" or not isinstance(method, str):
                    raise RPCError(-32600, "invalid request")
                reply["result"] = self.request(method, params)
            except RPCError as error:
                reply["error"] = {"code": error.code, "message": str(error)}
            except (KeyError, TypeError, ValueError) as error:
                reply["error"] = {"code": -32602, "message": str(error)}
            except subprocess.TimeoutExpired:
                reply["error"] = {"code": -32803, "message": "source analysis timed out"}
            except Exception as error:
                print(f"Ocotillo LSP request: {error}", file=sys.stderr)
                reply["error"] = {"code": -32603, "message": "source analysis failed"}
            write_message(outgoing, reply)


class RPCError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def main(argv=None):
    parser = argparse.ArgumentParser(prog="ocotillo lsp", description=__doc__)
    parser.add_argument("--library-path", action="append", default=[], type=Path)
    parser.add_argument("--analysis-timeout", type=float, default=5.0, metavar="SECONDS")
    args = parser.parse_args(argv)
    if not 0 < args.analysis_timeout <= 60:
        parser.error("--analysis-timeout must be between 0 and 60 seconds")
    return Server(library_path=args.library_path, timeout=args.analysis_timeout).serve(
        sys.stdin.buffer, sys.stdout.buffer
    )


if __name__ == "__main__":
    raise SystemExit(main())
