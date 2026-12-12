"""End-to-end editor latency comparison using actual JSON-RPC.

A synthetic macro-heavy multi-library project and a small hybrid document,
not the user's private source. Verify hover results on every request. These
are latency measurements on one CI runner, not performance guarantees.
"""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "lsp"))

from lsp_client import Client, cursor


def fixture(root, large):
    prefix = "(import (scheme base) (concurrency futures) (net fetch))"
    extra = ""
    if large:
        libraries = []
        for index in range(5):
            name = f"lib-{index}"
            libraries.append(f"({name})")
            exports = " ".join(f"f{index}-{j}" for j in range(120))
            body = "\n".join(
                f"(define (f{index}-{j} x) (twice (+ x {j})))" for j in range(120)
            )
            (root / f"{name}.sld").write_text(
                f"(define-library ({name}) (export {exports}) (import (scheme base))\n"
                "(begin (define-syntax twice (syntax-rules () "
                "((_ x) (let ((n x)) (+ n n)))))\n" + body + "))\n",
                encoding="utf-8",
            )
        prefix = prefix[:-1] + " " + " ".join(libraries) + ")"
        extra = "\n".join(f"(define (use-{j} x) (f{j%5}-{j%120} x))" for j in range(150))
    return prefix + "\n" + extra + "\n(define x 1)\n(touch x)\n"


def trial(python, root, source):
    client = Client(root, python)
    uri = (root / "main.scm").as_uri()
    other = (root / "other.scm").as_uri()

    def open_(uri, text):
        client.notify("textDocument/didOpen", {"textDocument": {
            "uri": uri, "languageId": "scheme", "version": 1, "text": text,
        }})

    def change(uri, text, version):
        client.notify("textDocument/didChange", {
            "textDocument": {"uri": uri, "version": version},
            "contentChanges": [{"text": text}],
        })

    def hover(text):
        response = client.request("textDocument/hover", {
            "textDocument": {"uri": uri},
            "position": cursor(text, "(touch x)", "touch"),
        })
        value = response["contents"]["value"]
        if "concurrency futures" not in value or "Partial analysis" in value:
            raise AssertionError(response)

    try:
        client.request("initialize", {"rootUri": root.as_uri(), "capabilities": {}})
        client.notify("initialized", {})
        open_(other, "(import (scheme base))\n1")
        open_(uri, source)
        start = time.perf_counter()
        hover(source)
        cold = time.perf_counter() - start

        cached, edited, unrelated = [], [], []
        for i in range(2, 12):
            start = time.perf_counter()
            hover(source)
            cached.append(time.perf_counter() - start)

            source = source.replace(f"(define x {i-1})", f"(define x {i})")
            start = time.perf_counter()
            change(uri, source, i)
            hover(source)
            edited.append(time.perf_counter() - start)

            start = time.perf_counter()
            change(other, f"(import (scheme base))\n{i}", i)
            hover(source)
            unrelated.append(time.perf_counter() - start)
        return {
            "first": 1000 * cold,
            "cached": 1000 * statistics.median(cached),
            "edited": 1000 * statistics.median(edited),
            "unrelated_edit": 1000 * statistics.median(unrelated),
        }
    finally:
        client.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    args = parser.parse_args()
    previous = args.baseline.resolve()
    previous_python = previous / ".venv" / "bin" / "python"
    root = ROOT
    variants = {"previous": previous_python, "current": sys.executable}
    for label, checkout in (("previous", previous), ("current", root)):
        loaded = subprocess.check_output(
            [str(variants[label]), "-I", "-B", "-c",
             "import ocotillo; print(ocotillo.__file__)"], text=True,
        ).strip()
        if Path(loaded).resolve().parent != checkout / "ocotillo":
            raise RuntimeError(f"{label} imported wrong checkout: {loaded}")

    report = {}
    with tempfile.TemporaryDirectory(prefix="ocotillo-lsp-performance-") as folder:
        for case, large in (("small", False), ("multilibrary", True)):
            path = Path(folder) / case
            path.mkdir()
            source = fixture(path, large)
            results = {"previous": [], "current": []}
            for i in range(3):
                order = list(variants)
                if i % 2:
                    order.reverse()
                for label in order:
                    results[label].append(trial(variants[label], path, source))
                    print(f"Measured {case} {label} trial {i+1}", flush=True)
            report[case] = {}
            for metric in ("first", "cached", "edited", "unrelated_edit"):
                base = statistics.median(r[metric] for r in results["previous"])
                new = statistics.median(r[metric] for r in results["current"])
                report[case][metric] = {
                    "previous_ms": round(base, 3), "current_ms": round(new, 3),
                    "change_percent": round(100 * (new / base - 1), 2),
                }
    print("LSP_PERFORMANCE " + json.dumps(report, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
