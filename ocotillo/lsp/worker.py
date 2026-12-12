"""Build a bounded, serializable LSP snapshot using the shared expander.

This is a subprocess entry point. It does not run the workspace program,
import workspace Python modules, or execute arbitrary procedural macros.
It is not a security sandbox.
"""

from __future__ import annotations

import json
import sys
from functools import lru_cache
from pathlib import Path

from ocotillo.lang.analysis import ProjectAnalysis
from ocotillo.lang.source_cache import SourceCache
from ocotillo.lsp.protocol import read_message, write_message

MAX_INPUT = 8 * 1024 * 1024
MAX_OUTPUT = 16 * 1024 * 1024


def limits():
    # Linux only: a second line of defense against unusually large expansion
    # graphs. The parent enforces a wall-clock limit on every platform.
    if sys.platform.startswith("linux"):
        import resource

        cap = 1024 * 1024 * 1024
        _, hard = resource.getrlimit(resource.RLIMIT_AS)
        if hard != resource.RLIM_INFINITY:
            cap = min(cap, hard)
        resource.setrlimit(resource.RLIMIT_AS, (cap, hard))


def index_snapshot(project):
    path = str(project.path)
    # Only bindings with occurrences in the entry document need entries.
    events = sorted((event for event in project.occurrences if event.span.file == path),
                    key=lambda event: (event.span.start, event.span.end, event.role,
                                       event.name))
    keys = {}
    bindings = []
    occurrences = []
    for event in events:
        if event.key not in keys:
            keys[event.key] = len(bindings)
            bindings.append(project.describe(event.key))
        occurrences.append({
            "binding": keys[event.key],
            "name": event.name,
            "range": project.location(event.span),
            "role": event.role,
            "import": ({"library": event.site.provider,
                        "range": project.location(event.site.span)}
                       if event.site is not None else None),
        })

    sources = project.sources | project.python.sources
    ascii_files = {path: source.text.isascii() for path, source in sources.items()}

    @lru_cache(maxsize=8192)
    def position(file, offset):
        source = sources[file]
        line, _ = source.position(offset)
        start = source.starts[line - 1]
        character = offset - start
        if not ascii_files[file]:
            character = len(source.text[start:offset].encode("utf-16-le")) // 2
        return {"line": line - 1, "character": character}

    @lru_cache(maxsize=256)
    def uri(file):
        return Path(file).as_uri()

    def range_to_lsp(span):
        if span is None:
            return None
        source = sources.get(span["file"])
        if source is None:
            return None
        start, end = span["start"], span["end"]
        if not 0 <= start <= end <= len(source.text):
            return None

        file = span["file"]
        return {"uri": uri(file),
                "range": {"start": position(file, start), "end": position(file, end)}}

    def describe(binding):
        binding["definition"] = range_to_lsp(binding["definition"])
        binding["definitions"] = [
            location for span in binding["definitions"]
            if (location := range_to_lsp(span)) is not None
        ]
        if "implementation" in binding:
            describe(binding["implementation"])
        return binding

    for binding in bindings:
        describe(binding)
    for event in occurrences:
        event["range"] = range_to_lsp(event["range"])["range"]
        if event["import"] is not None:
            event["import"]["range"] = range_to_lsp(event["import"]["range"])

    diagnostics = []
    for diagnostic in project.diagnostics + project.unresolved_diagnostics():
        location = range_to_lsp(diagnostic["range"])
        if location is None and (source := sources.get(diagnostic["file"])) is not None:
            location = range_to_lsp({"file": diagnostic["file"], "start": 0,
                                     "end": min(1, len(source.text))})
        diagnostics.append({
            "file": diagnostic["file"], "message": diagnostic["message"],
            "code": diagnostic["code"], "severity": diagnostic["severity"],
            "location": location,
        })

    # Use stamps from the actual reads, not from the end of expansion:
    # otherwise an edit racing analysis could certify stale source as fresh.
    return {"bindings": bindings, "occurrences": occurrences,
            "complete": project.complete, "diagnostics": diagnostics,
            "stamps": project.stamps | project.python.stamps}


def analyze(request, cache=None):
    if "completion" in request:
        from ocotillo.lang.completion import complete

        return complete(request, source_cache=cache)
    if "signatureHelp" in request:
        from ocotillo.lang.editor_queries import signature_help

        return signature_help(request, source_cache=cache)
    project = ProjectAnalysis(
        request["path"], text=request.get("text"), overlays=request.get("overlays"),
        library_path=request.get("library_path", ()), source_cache=cache,
    )
    return index_snapshot(project)


def serve():
    cache = SourceCache()
    while (request := read_message(sys.stdin.buffer, max_message=MAX_INPUT)) is not None:
        try:
            response = {"snapshot": analyze(request, cache)}
            # Enforce the response budget before attempting a pipe write.
            if len(json.dumps(response, ensure_ascii=False,
                              separators=(",", ":")).encode("utf-8")) > MAX_OUTPUT:
                raise ValueError("analysis snapshot exceeds the size limit")
        except Exception as error:
            write_message(sys.stdout.buffer, {"error": str(error)[:1000]})
            return 1
        write_message(sys.stdout.buffer, response)
    return 0


def main():
    limits()
    if sys.argv[1:] == ["--serve"]:
        return serve()
    data = sys.stdin.buffer.read(MAX_INPUT + 1)
    if len(data) > MAX_INPUT:
        raise ValueError("analysis request exceeds the size limit")
    request = json.loads(data)
    output = json.dumps(analyze(request), ensure_ascii=False).encode("utf-8")
    if len(output) > MAX_OUTPUT:
        raise ValueError("analysis snapshot exceeds the size limit")
    sys.stdout.buffer.write(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
