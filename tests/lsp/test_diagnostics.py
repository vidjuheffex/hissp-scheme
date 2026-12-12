"""Recovery and versioned push diagnostics through real stdio JSON-RPC."""

from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from lsp_client import Client, cursor
from ocotillo.lang.analysis import ProjectAnalysis
from ocotillo.lang.read import IncompleteInput, SourceReader, SyntaxSourceReader
from ocotillo.lsp.worker import analyze


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.path = self.root / "main.scm"

    def inspect(self, source):
        return ProjectAnalysis(self.path, text=source)

    def test_eof_list_recovery_preserves_local_scope(self):
        source = "(import (scheme base))\n(define (foo x) (let ((y x)) (+ y x"
        project = self.inspect(source)
        self.assertFalse(project.complete)
        x = project.at(2, len(source.splitlines()[1]))
        self.assertEqual(x["status"], "resolved")
        self.assertEqual(x["matches"][0]["binding"]["scope"], "local")
        errors = [d for d in project.diagnostics if d["code"] == "incomplete-input"]
        self.assertEqual(len(errors), 1)
        self.assertIn("3 closing parentheses", errors[0]["message"])
        self.assertEqual(errors[0]["range"]["start"], source.index("(+"))
        for reader in (SourceReader, SyntaxSourceReader):
            with self.assertRaises(IncompleteInput):
                list(reader(source))

    def test_stray_outer_delimiters_do_not_hide_later_forms(self):
        project = self.inspect("(import (scheme base))\n)\n.\n(define ok 42)\nok")
        self.assertFalse(project.complete)
        self.assertEqual(project.at(5, 1)["status"], "resolved")
        errors = [d for d in project.diagnostics if d["code"] == "read-error"]
        self.assertEqual([d["range"]["line"] for d in errors], [2, 3])
        self.assertTrue(all(d["severity"] == 1 for d in errors))

    def test_recover_inside_function_and_inspect_later_siblings(self):
        source = "(import (scheme base))\n(define (foo x) (if) (+ x 1))\n(foo 4)"
        project = self.inspect(source)
        self.assertFalse(project.complete)
        self.assertEqual(project.at(2, source.splitlines()[1].rindex("x") + 1)["status"], "resolved")
        self.assertEqual(project.at(3, 2)["status"], "resolved")
        self.assertTrue(any(d["code"] == "syntax-error" for d in project.diagnostics))

    def test_opaque_macro_is_information_not_a_proven_syntax_error(self):
        source = """(import (scheme base) (scheme python) ocotillo.lang.core)
(define-syntax opaque (er-macro-transformer (lambda (form rename compare) form)))
(define (foo x) (list (opaque unknown) x))
(foo 1)
"""
        project = self.inspect(source)
        self.assertFalse(project.complete)
        self.assertTrue(any(d["code"] == "analysis-gap" and d["severity"] == 3
                            for d in project.diagnostics), project.diagnostics)
        self.assertEqual(project.at(3, source.splitlines()[2].rindex("x") + 1)["status"], "resolved")
        self.assertFalse(project.unresolved_diagnostics())

    def test_unresolved_lint_uses_full_module_and_is_conservative(self):
        project = self.inspect("""(import (scheme base) (scheme python))
(define (foo x) (later x))
(define (later x) x)
(list foo missing-name math..unverified)
""")
        self.assertTrue(project.complete, project.diagnostics)
        lint = project.unresolved_diagnostics()
        self.assertEqual([d["message"] for d in lint], ["Unresolved Scheme binding: missing-name"])
        self.assertEqual(lint[0]["severity"], 2)
        project = self.inspect("(import (scheme base) (missing lib))\nunknown\n")
        self.assertTrue(any(d["code"] == "import-unavailable" and d["severity"] == 2
                            for d in project.diagnostics))
        self.assertFalse(project.unresolved_diagnostics())

    def test_unfinished_string_still_preserves_prefix_without_inventing_a_close(self):
        source = '(import (scheme base))\n(define foo 1)\n(list foo "unfinished'
        project = self.inspect(source)
        self.assertFalse(project.complete)
        self.assertEqual(project.at(2, 9)["status"], "resolved")
        self.assertEqual(project.at(3, 7)["status"], "not-analyzed")
        self.assertTrue(any(d["code"] == "incomplete-input" for d in project.diagnostics))

    def test_read_error_after_emoji_has_utf16_coordinates(self):
        source = '(import (scheme base))\n"😀" )'
        result = analyze({"path": str(self.path), "text": source})
        errors = [d for d in result["diagnostics"] if d["code"] == "read-error"]
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["location"]["range"], {
            "start": {"line": 1, "character": 5},
            "end": {"line": 1, "character": 6},
        })


class DiagnosticTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.path = self.root / "main.scm"
        self.uri = self.path.as_uri()
        self.client = Client(self.root)
        self.addCleanup(self.client.close)
        self.client.request("initialize", {"capabilities": {
            "textDocument": {"publishDiagnostics": {"versionSupport": True}},
        }})
        self.client.notify("initialized", {})

    def notify_open(self, uri, text, version=1):
        self.client.notify("textDocument/didOpen", {"textDocument": {
            "uri": uri, "languageId": "scheme", "version": version, "text": text,
        }})

    def change(self, uri, text, version):
        self.client.notify("textDocument/didChange", {
            "textDocument": {"uri": uri, "version": version},
            "contentChanges": [{"text": text}],
        })

    def next_diagnostics(self):
        message = self.client.notifications.get(timeout=10)
        self.assertEqual(message["method"], "textDocument/publishDiagnostics")
        return message["params"]

    def test_publish_change_clear_close_and_late_version(self):
        invalid = "(import (scheme base))\n(+ 1"
        self.notify_open(self.uri, invalid)
        initial = self.next_diagnostics()
        self.assertEqual(initial["uri"], self.uri)
        self.assertEqual(initial["version"], 1)
        self.assertEqual(initial["diagnostics"][0]["code"], "incomplete-input")
        fixed = invalid + ")"
        self.change(self.uri, fixed, 2)
        self.assertEqual(self.next_diagnostics(), {
            "uri": self.uri, "version": 2, "diagnostics": [],
        })
        self.change(self.uri, invalid, 1)
        result = self.client.request("textDocument/hover", {
            "textDocument": {"uri": self.uri},
            "position": cursor(fixed, "(+ 1)", "+"),
        })
        self.assertNotIn("Partial analysis", result["contents"]["value"])
        self.assertTrue(self.client.notifications.empty())
        self.change(self.uri, fixed + "\nmisspelled", 3)
        warning = self.next_diagnostics()
        self.assertEqual(warning["version"], 3)
        self.assertEqual(warning["diagnostics"][0]["code"], "unresolved-binding")
        self.client.notify("textDocument/didClose", {"textDocument": {"uri": self.uri}})
        self.assertEqual(self.next_diagnostics(), {"uri": self.uri, "diagnostics": []})

    def test_dependency_change_clears_stale_diagnostics(self):
        lib = self.root / "helper.sld"
        original = "(define-library (helper) (export value) (import (scheme base)) (begin (define value 1)))"
        lib.write_text(original, encoding="utf-8")
        self.notify_open(lib.as_uri(), original)
        self.next_diagnostics()
        self.notify_open(self.uri, "(import (scheme base) (helper))\nmissing-name")
        initial = self.next_diagnostics()
        self.assertEqual(initial["diagnostics"][0]["code"], "unresolved-binding")
        self.change(lib.as_uri(), original.replace("value", "missing-name"), 2)
        cleared = self.next_diagnostics()
        self.assertEqual(cleared["uri"], self.uri)
        self.assertEqual(cleared["diagnostics"], [])
        self.assertEqual(self.next_diagnostics()["uri"], lib.as_uri())

    def test_unsupported_dependency_diagnostics_not_published_with_wrong_uri(self):
        lib = self.root / "broken.sld"
        lib.write_text("(define-library (broken) (export value) (import (scheme base)) (begin (define value 1)", encoding="utf-8")
        self.notify_open(self.uri, "(import (scheme base) (broken))\nvalue")
        items = self.next_diagnostics()["diagnostics"]
        self.assertTrue(items)
        self.assertTrue(all(item["range"]["start"]["line"] == 0 for item in items))
        self.assertTrue(all(item["severity"] != 1 for item in items))


if __name__ == "__main__":
    unittest.main(verbosity=2)
