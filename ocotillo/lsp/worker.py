"""Build a bounded, serializable LSP snapshot using the shared expander.

This is a subprocess entry point. It does not run the workspace program,
import workspace Python modules, or execute arbitrary procedural macros.
It is not a security sandbox.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from ocotillo.lang.analysis import ProjectAnalysis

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

    def range_to_lsp(span):
        if span is None:
            return None
        source = sources.get(span["file"])
        if source is None:
            return None
        start, end = span["start"], span["end"]
        if not 0 <= start <= end <= len(source.text):
            return None

        def position(offset):
            line, _ = source.position(offset)
            prefix = source.text[source.starts[line - 1]:offset]
            return {"line": line - 1, "character": len(prefix.encode("utf-16-le")) // 2}

        return {"uri": Path(span["file"]).as_uri(),
                "range": {"start": position(start), "end": position(end)}}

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
    for diagnostic in project.diagnostics:
        location = range_to_lsp(diagnostic["range"])
        diagnostics.append({
            "file": diagnostic["file"], "message": diagnostic["message"],
            "location": location,
        })

    # These are the disk files actually examined. The server invalidates a
    # cached snapshot on buffer changes and on changes to these dependencies.
    stamps = {}
    for file in sources:
        try:
            stat = Path(file).stat()
            stamps[file] = [stat.st_mtime_ns, stat.st_size]
        except OSError:
            stamps[file] = None
    return {"bindings": bindings, "occurrences": occurrences,
            "complete": project.complete, "diagnostics": diagnostics,
            "stamps": stamps}


def main():
    limits()
    data = sys.stdin.buffer.read(MAX_INPUT + 1)
    if len(data) > MAX_INPUT:
        raise ValueError("analysis request exceeds the size limit")
    request = json.loads(data)
    project = ProjectAnalysis(
        request["path"], text=request.get("text"), overlays=request.get("overlays"),
        library_path=request.get("library_path", ()),
    )
    output = json.dumps(index_snapshot(project), ensure_ascii=False).encode("utf-8")
    if len(output) > MAX_OUTPUT:
        raise ValueError("analysis snapshot exceeds the size limit")
    sys.stdout.buffer.write(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
