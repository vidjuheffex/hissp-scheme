"""End-to-end DAP launch, source breakpoints, stepping and variables."""

import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from dap_client import Client


PROGRAM = """(import (scheme base) (scheme write) (scheme process-context) (probe lib))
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
(write (count-down 5 0))
(newline)
(write (cadr (command-line)))
(newline)
"""

LIBRARY = """(define-library (probe lib)
  (export library-value)
  (import (scheme base))
  (begin
    (define (library-value input)
      (+ input 100))))
"""


class DebuggerTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.script = self.root / "main.scm"
        self.library = self.root / "probe_lib.sld"
        self.cache = self.root / "cache"
        self.script.write_text(PROGRAM, encoding="utf8")
        self.library.write_text(LIBRARY, encoding="utf8")

    def launch(self, path, line):
        client = Client()
        self.addCleanup(client.close)
        client.request("initialize", adapterID="python", linesStartAt1=True,
                       columnsStartAt1=True, pathFormat="path")
        launch = client.send(
            "launch", module="ocotillo", python=[sys.executable],
            args=["--source-libraries", "--build-dir", str(self.cache),
                  str(self.script), "sample"],
            cwd=str(self.root), console="internalConsole", justMyCode=True,
            redirectOutput=True, subProcess=False,
            env={"OCOTILLO_PREBUILT": None, "OCOTILLO_LIBRARY_PATH": None},
        )
        client.event("initialized")
        response = client.request(
            "setBreakpoints", source={"path": str(path)}, breakpoints=[{"line": line}],
        )
        self.assertTrue(response["breakpoints"][0]["verified"])
        client.request("configurationDone")
        client.response(launch)
        return client

    def stopped(self, client, path, line, name, reason):
        event = client.event("stopped", "terminated")
        self.assertEqual(event["event"], "stopped", event)
        self.assertEqual(event["body"]["reason"], reason)
        thread = event["body"]["threadId"]
        frames = client.request("stackTrace", threadId=thread)["stackFrames"]
        top = frames[0]
        self.assertEqual((top["source"]["path"], top["line"], top["name"]),
                         (str(path), line, name), frames)
        return thread, frames

    def locals(self, client, frame):
        scopes = client.request("scopes", frameId=frame["id"])["scopes"]
        scope = next(s for s in scopes if s["name"].lower() == "locals")
        values = client.request("variables", variablesReference=scope["variablesReference"])
        return {value["name"]: value["value"] for value in values["variables"]}

    def finish(self, client, thread):
        client.request("continue", threadId=thread)
        client.event("terminated")
        # DAP output events can precede termination; the client preserves them.
        output = "".join(m.get("body", {}).get("output", "")
                         for m in client.pending if m.get("event") == "output"
                         and m.get("body", {}).get("category") == "stdout")
        self.assertEqual(output, '10\n108\n15\n"sample"\n')

    def cache_contents(self):
        return {p.relative_to(self.cache): (p.stat().st_mtime_ns, p.read_bytes())
                for p in self.cache.rglob("*") if p.is_file()}

    def test_source_breakpoint_stepping_and_locals(self):
        client = self.launch(self.script, 5)
        thread, frames = self.stopped(client, self.script, 5, "outer", "breakpoint")
        self.assertEqual(self.locals(client, frames[0])["item"], "7")
        client.request("setBreakpoints", source={"path": str(self.script)}, breakpoints=[])
        client.request("stepIn", threadId=thread)
        thread, frames = self.stopped(client, self.script, 3, "plus__one", "step")
        self.assertEqual(frames[1]["name"], "outer")
        self.assertEqual(self.locals(client, frames[0])["value"], "7")
        client.request("stepOut", threadId=thread)
        thread, _ = self.stopped(client, self.script, 5, "outer", "step")
        client.request("next", threadId=thread)
        thread, frames = self.stopped(client, self.script, 6, "outer", "step")
        self.assertEqual(self.locals(client, frames[0])["next__value"], "8")
        self.finish(client, thread)
        self.assertFalse(self.cache.exists())

    def test_library_breakpoint_without_a_cache(self):
        client = self.launch(self.library, 6)
        thread, frames = self.stopped(client, self.library, 6, "library__value", "breakpoint")
        self.assertEqual(self.locals(client, frames[0])["input"], "8")
        self.finish(client, thread)
        self.assertFalse(self.cache.exists())

    def test_library_breakpoint_with_a_warm_normal_cache(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("OCOTILLO_")}
        result = subprocess.run(
            [sys.executable, "-m", "ocotillo", "--build-dir", str(self.cache),
             str(self.script), "sample"],
            cwd=self.root, env=env, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, '10\n108\n15\n"sample"\n')
        before = self.cache_contents()
        self.assertIn(Path("probe_lib.py"), before)
        for _ in range(2):
            client = self.launch(self.library, 6)
            thread, _ = self.stopped(client, self.library, 6, "library__value", "breakpoint")
            self.finish(client, thread)
            self.assertEqual(self.cache_contents(), before)

    def test_step_into_a_program_include(self):
        helper = self.root / "helper.scm"
        helper.write_text("; procedure in another file\n(define (plus-one value)\n  (+ value 1))\n",
                          encoding="utf8")
        self.script.write_text(
            PROGRAM.replace("(define (plus-one value)\n  (+ value 1))",
                            '(include "helper.scm")\n; keep the original line numbers'),
            encoding="utf8",
        )
        client = self.launch(self.script, 5)
        thread, _ = self.stopped(client, self.script, 5, "outer", "breakpoint")
        client.request("setBreakpoints", source={"path": str(self.script)}, breakpoints=[])
        client.request("stepIn", threadId=thread)
        thread, frames = self.stopped(client, helper, 3, "plus__one", "step")
        self.assertEqual(frames[1]["source"]["path"], str(self.script))
        self.assertEqual(self.locals(client, frames[0])["value"], "7")
        client.request("stepOut", threadId=thread)
        thread, _ = self.stopped(client, self.script, 5, "outer", "step")
        self.finish(client, thread)

    def test_library_fragments_have_distinct_files_even_on_the_same_line(self):
        fragment = self.root / "fragment.scm"
        helper = self.root / "helper.scm"
        declarations = self.root / "declarations.scm"
        self.library.write_text(
            '(define-library (probe lib)\n'
            '  (export library-value)\n'
            '  (import (scheme base))\n'
            '  (include-library-declarations "declarations.scm"))\n', encoding="utf8",
        )
        declarations.write_text('(include "helper.scm")\n(include-ci "fragment.scm")\n',
                                encoding="utf8")
        helper.write_text("; helper\n\n(define (fragment-helper value)\n  (+ value 0))\n",
                          encoding="utf8")
        fragment.write_text("; folded case\n\n(DEFINE (LIBRARY-VALUE INPUT)\n"
                            "  (+ (FRAGMENT-HELPER INPUT) 100))\n", encoding="utf8")

        env = {k: v for k, v in os.environ.items() if not k.startswith("OCOTILLO_")}
        result = subprocess.run(
            [sys.executable, "-m", "ocotillo", "--build-dir", str(self.cache),
             str(self.script), "sample"],
            cwd=self.root, env=env, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        before = self.cache_contents()
        self.assertIn(Path("probe_lib.py"), before)
        client = self.launch(fragment, 4)
        thread, frames = self.stopped(client, fragment, 4, "library__value", "breakpoint")
        self.assertEqual(self.locals(client, frames[0])["input"], "8")
        client.request("setBreakpoints", source={"path": str(fragment)}, breakpoints=[])
        client.request("stepIn", threadId=thread)
        thread, frames = self.stopped(client, helper, 4, "fragment__helper", "step")
        self.assertEqual(frames[1]["source"]["path"], str(fragment))
        self.assertEqual(self.locals(client, frames[0])["value"], "8")
        self.finish(client, thread)
        self.assertEqual(self.cache_contents(), before)

    def test_tail_call_breakpoint_preserves_execution(self):
        client = self.launch(self.script, 10)
        thread, frames = self.stopped(client, self.script, 10, "count__down", "breakpoint")
        self.assertEqual(self.locals(client, frames[0])["n"], "5")
        client.request("setBreakpoints", source={"path": str(self.script)}, breakpoints=[])
        self.finish(client, thread)


if __name__ == "__main__":
    unittest.main()
