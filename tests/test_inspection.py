"""Regression tests for source-only Scheme/Python binding inspection."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ocotillo import libraries
from ocotillo.lang.inspection import Inspector, inspect_source
from ocotillo.lang.read import IncompleteInput, LocatedSourceReader


class InspectionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.program = self.root / "main.scm"

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def query(self, inspector, anchor, token):
        text = inspector.source.text
        self.assertEqual(text.count(anchor), 1, anchor)
        offset = text.index(anchor) + anchor.index(token)
        return inspector.at(*inspector.source.position(offset))

    def text_at(self, span, inspector=None):
        file = Path(span["file"])
        text = (inspector.source.text if inspector is not None and file == inspector.path
                else file.read_text("utf-8"))
        return text[span["start"]:span["end"]]

    def test_reader_records_distinct_interned_occurrences_and_ignores_comments(self):
        text = '#!fold-case\n(Hello #;ignored |Mixed Name| Hello . rest)\n'
        form, = LocatedSourceReader(text)
        first, escaped, second = form.items
        self.assertIs(first.datum, second.datum)
        self.assertNotEqual(first.start, second.start)
        self.assertEqual(first.symbol, "hello")
        self.assertEqual(text[first.start:first.end], "Hello")
        self.assertEqual(escaped.symbol, "Mixed Name")
        self.assertEqual(text[escaped.start:escaped.end], "|Mixed Name|")
        self.assertEqual(form.tail.symbol, "rest")
        cyclic, = LocatedSourceReader("'#0=(a . #0#)")
        self.assertEqual(cyclic.opening, "'")
        self.assertEqual(len(cyclic.children), 1)

    def test_reader_retains_incomplete_last_list(self):
        reader = LocatedSourceReader("(one)\n(two (three value")
        self.assertEqual(next(reader).items[0].symbol, "one")
        with self.assertRaises(IncompleteInput):
            next(reader)
        partial = reader.partial
        self.assertFalse(partial.complete)
        self.assertEqual(partial.items[0].symbol, "two")
        self.assertEqual(partial.items[1].items[1].symbol, "value")

    def test_actual_futures_docs_import_and_local_shadow(self):
        source = """(import (scheme base) (concurrency futures))
(define job (future (+ 1 2)))
(touch job)
(touch 42)
(let ((touch display))
  (touch "local"))
"""
        inspector = Inspector(self.program, text=source)
        imported = self.query(inspector, "(touch job)", "touch")
        self.assertEqual(imported["status"], "resolved", imported)
        self.assertEqual(imported["scope"], "import")
        self.assertEqual(imported["imported_from"], "(concurrency futures)")
        self.assertEqual(self.text_at(imported["import_site"], inspector), "(concurrency futures)")
        binding = imported["binding"]
        self.assertEqual(binding["origin"], "(concurrency futures)")
        self.assertEqual(self.text_at(binding["definition"]), "touch")
        self.assertTrue(binding["definition"]["file"].endswith("concurrency_futures.sld"))
        self.assertIn("Alias of", binding["documentation"])
        self.assertEqual(binding["implementation"][0]["name"], "await")
        self.assertIn("await", binding["signature"])
        self.assertEqual([ref["range"]["line"] for ref in imported["references"]], [3, 4])
        local = self.query(inspector, '(touch "local")', "touch")
        self.assertEqual(local["scope"], "local")
        self.assertIsNone(local["import_site"])
        self.assertEqual(local["binding"]["definition"]["line"], 5)
        self.assertEqual([ref["range"]["line"] for ref in local["references"]], [5, 6])
        macro = self.query(inspector, "(future (+", "future")
        self.assertEqual(macro["binding"]["kind"], "syntax")
        self.assertIn("expression", macro["binding"]["signature"])
        self.assertEqual(self.query(inspector, "(+ 1 2)", "+")["status"], "resolved")

    def test_fetch_alias_and_record_accessor(self):
        inspector = Inspector(self.program, text="""(import (scheme base) (net fetch))
(abort-signal-timeout 1)
(response-status response)
""")
        alias = inspector.at(2, 2)
        self.assertEqual(alias["imported_from"], "(net fetch)")
        binding = alias["binding"]
        self.assertEqual(binding["language"], "scheme")
        self.assertEqual(self.text_at(binding["definition"]), "abort-signal-timeout")
        impl = binding["implementation"][0]
        self.assertEqual(impl["language"], "python")
        self.assertEqual(impl["origin"], "ocotillo.runtime.fetch_abort")
        self.assertEqual(self.text_at(impl["definition"]), "timeout_signal")
        self.assertIn("seconds", binding["signature"])
        accessor = inspector.at(3, 2)["binding"]
        self.assertEqual(accessor["kind"], "procedure")
        self.assertEqual(self.text_at(accessor["definition"]), "response-status")
        self.assertEqual(accessor["signature"], "(response-status record)")

    def test_python_imports_and_reexports_without_execution(self):
        marker = self.root / "ran.txt"
        self.write("probe_impl.py", f"""from pathlib import Path
Path({str(marker)!r}).write_text("executed")
__all__ = ["add_one"]
def add_one(n: int) -> int:
    \"\"\"Adds one in Python.\"\"\"
    return n + 1
def _hidden():
    return 0
""")
        self.write("package/__init__.py", "from .impl import add as other\n")
        self.write("package/impl.py", 'def add(n):\n    "A re-exported procedure."\n    return n\n')
        source = """(import (scheme base)
        (only probe_impl add_one _hidden)
        (prefix probe_impl py-)
        (rename (only package other) (other p-add)))
(add_one 1)
(py-add-one 2)
(_hidden)
(p-add 3)
"""
        before = dict(os.environ)
        settings = libraries._settings
        with (patch.object(libraries, "load", side_effect=AssertionError("ran Scheme library")),
              patch.object(libraries, "configure", side_effect=AssertionError("changed settings")),
              patch.object(libraries.importlib.metadata, "entry_points",
                           side_effect=AssertionError("loaded provider"))):
            inspector = Inspector(self.program, text=source)
        self.assertEqual(dict(os.environ), before)
        self.assertIs(libraries._settings, settings)
        self.assertFalse(marker.exists())
        self.assertNotIn("probe_impl", sys.modules)
        direct = inspector.at(5, 2)
        prefix = inspector.at(6, 2)
        self.assertEqual(direct["binding"]["definition"], prefix["binding"]["definition"])
        self.assertEqual(direct["binding"]["origin"], "probe_impl")
        self.assertEqual(direct["binding"]["signature"], "add_one(n: int) -> int")
        self.assertEqual(direct["binding"]["documentation"], "Adds one in Python.")
        self.assertEqual(self.text_at(prefix["binding"]["definition"]), "add_one")
        self.assertEqual(inspector.at(7, 2)["binding"]["name"], "_hidden")
        reexport = inspector.at(8, 2)["binding"]
        self.assertEqual(reexport["implementation"][0]["origin"], "package.impl")
        self.assertIn("re-exported", reexport["documentation"])

    def test_scheme_reexport_and_nested_import_transformations(self):
        self.write("alpha.sld", """(define-library (alpha)
  (export (rename inc plus-one) unused)
  (import (scheme base))
  (begin (define (inc n) (+ n 1)) (define unused 0)))
""")
        self.write("beta.sld", """(define-library (beta)
  (export again)
  (import (rename (only (alpha) plus-one) (plus-one again))))
""")
        source = """(import (scheme base)
        (prefix (only (beta) again) b:)
        (except (alpha) unused))
(b:again 1)
(plus-one 2)
"""
        inspector = Inspector(self.program, text=source)
        imported = inspector.at(4, 2)
        direct = inspector.at(5, 2)
        self.assertEqual(imported["imported_from"], "(beta)")
        self.assertEqual(direct["imported_from"], "(alpha)")
        self.assertEqual(imported["binding"]["origin"], "(alpha)")
        self.assertEqual(self.text_at(imported["binding"]["definition"]), "inc")
        self.assertEqual(imported["binding"]["definition"], direct["binding"]["definition"])
        self.assertEqual(len(imported["references"]), 2)
        self.assertEqual(self.text_at(imported["import_site"], inspector),
                         "(prefix (only (beta) again) b:)")

    def test_let_scopes_and_internal_forward_definition(self):
        source = """(import (scheme base))
(define value 1)
(let ((value value))
  (let* ((x value) (x (+ x 1)))
    x))
(letrec ((loop (lambda (n) (if n (loop #f) n))))
  (loop #t))
(define (outer n)
  (define (a) (b))
  (define (b) n)
  (a))
"""
        inspector = Inspector(self.program, text=source)
        outer = self.query(inspector, "value value", "value value")
        self.assertEqual(outer["role"], "definition")
        rhs = inspector.at(3, 14)
        self.assertEqual(rhs["binding"]["definition"]["line"], 2)
        last_x = inspector.at(5, 5)["binding"]["definition"]
        self.assertEqual(last_x["line"], 4)
        self.assertEqual(self.text_at(last_x, inspector), "x")
        previous_x = self.query(inspector, "(+ x 1)", "x")["binding"]["definition"]
        self.assertLess(previous_x["start"], last_x["start"])
        recursion = self.query(inspector, "(loop #f)", "loop")
        self.assertEqual(recursion["binding"]["definition"]["line"], 6)
        self.assertEqual(self.query(inspector, "(define (a) (b))", "(b)")["status"], "no-identifier")
        forward = self.query(inspector, "(b))", "b")
        self.assertEqual(forward["binding"]["definition"]["line"], 10)

    def test_standard_python_modules(self):
        inspector = Inspector(self.program, text="""(import (scheme base)
        (only json dumps)
        (prefix os.path path-))
(dumps 1)
(path-basename "a/b")
""")
        dumps = inspector.at(4, 2)
        self.assertEqual(dumps["imported_from"], "json")
        self.assertEqual(dumps["binding"]["origin"], "json")
        self.assertTrue(dumps["binding"]["definition"]["file"].endswith("json/__init__.py"))
        self.assertIn("Serialize", dumps["binding"]["documentation"])
        basename = inspector.at(5, 2)
        self.assertEqual(basename["imported_from"], "os.path")
        self.assertEqual(basename["binding"]["name"], "basename")
        self.assertEqual(self.text_at(basename["binding"]["definition"]), "basename")
        self.assertIn("basename", basename["binding"]["signature"])

    def test_renamed_core_binding_and_shadowed_keyword(self):
        inspector = Inspector(self.program, text="""(import (rename (scheme base) (let bind)))
(bind ((value 1)) value)
(bind ((bind (lambda (n) n)))
  (bind 3))
""")
        renamed = inspector.at(2, 2)
        self.assertEqual(renamed["binding"]["name"], "let")
        self.assertEqual(renamed["binding"]["kind"], "syntax")
        value = self.query(inspector, "value 1)) value", "value 1")
        self.assertEqual(value["role"], "definition")
        self.assertEqual(inspector.at(2, 19)["binding"]["definition"], value["binding"]["definition"])
        shadowed = inspector.at(4, 4)
        self.assertEqual(shadowed["scope"], "local")
        self.assertEqual(shadowed["binding"]["definition"]["line"], 3)

    def test_dot_syntax_and_python_methods(self):
        inspector = Inspector(self.program, text="""(import (scheme base) (scheme python))
(math..floor 3.5)
(.upper "hello")
(define obj 42)
obj.real
(.upper "world")
""")
        floor = inspector.at(2, 2)
        self.assertEqual(floor["binding"]["origin"], "math")
        self.assertIn("floor", floor["binding"]["signature"])
        upper = inspector.at(3, 2)
        self.assertEqual(upper["binding"]["origin"], "builtins.str")
        self.assertTrue(upper["binding"]["documentation"])
        self.assertEqual([ref["range"]["line"] for ref in upper["references"]], [3, 6])
        dynamic = inspector.at(5, 1)
        self.assertEqual(dynamic["status"], "unresolved")
        self.assertIn("receiver type", dynamic["reason"])
        plain = Inspector(self.program, text="(import (scheme base))\n(define obj.real 42)\nobj.real")
        self.assertEqual(plain.at(3, 1)["binding"]["definition"]["line"], 2)

    def test_incomplete_and_unknown_macro_operands_and_quoted_data(self):
        source = """(import (scheme base))
(define-syntax mystery (syntax-rules () ((_ x) (let ((x 1)) x))))
(define value 7)
(mystery value)
'value
#;value
(+ value
"""
        inspector = Inspector(self.program, text=source)
        self.assertEqual(inspector.at(4, 2)["binding"]["kind"], "syntax")
        self.assertEqual(inspector.at(4, 10)["status"], "not-analyzed")
        self.assertEqual(inspector.at(5, 2)["status"], "not-analyzed")
        self.assertEqual(inspector.at(6, 3)["status"], "no-identifier")
        partial = inspector.at(7, 4)
        self.assertEqual(partial["status"], "resolved")
        self.assertEqual(partial["binding"]["definition"]["line"], 3)
        self.assertTrue(partial["diagnostics"])

    def test_unsaved_buffer_and_cli(self):
        text = '(import (scheme base))\n(define (greet λ) "Docstring." λ)\n(greet 1)\n'
        self.assertFalse(self.program.exists())
        result = inspect_source(self.program, 3, 2, text=text)
        self.assertEqual(result["binding"]["documentation"], "Docstring.")
        self.assertEqual(result["binding"]["signature"], "(greet λ)")
        result = subprocess.run(
            [sys.executable, "-m", "ocotillo", "inspect", str(self.program),
             "3", "2", "--stdin"], input=text, text=True, capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["binding"]["name"], "greet")
        self.assertFalse(self.program.exists())
        self.assertFalse((self.root / ".scheme-build").exists())

    def test_project_library_search_and_included_source(self):
        self.write("pyproject.toml", '[tool.ocotillo]\nlibrary-path = ["lib"]\n')
        self.write("lib/example.sld", """(define-library (example)
  (export exported)
  (import (scheme base))
  (include "body.scm"))
""")
        self.write("lib/body.scm", ';;> Documentation from included source.\n(define (exported x) x)\n')
        inspector = Inspector(self.root / "app" / "main.scm", text="""(import (scheme base) (example))
(exported 1)
""")
        result = inspector.at(2, 2)
        self.assertEqual(result["binding"]["documentation"], "Documentation from included source.")
        self.assertTrue(result["binding"]["definition"]["file"].endswith("body.scm"))
        self.assertEqual(self.text_at(result["binding"]["definition"]), "exported")

    def test_unavailable_import_does_not_hide_independent_definitions(self):
        source = """(import (scheme base) (missing library))
(define independent 2)
(+ independent 3)
"""
        result = inspect_source(self.program, 3, 4, text=source)
        self.assertEqual(result["status"], "resolved")
        self.assertTrue(result["diagnostics"])
        self.assertEqual(result["binding"]["definition"]["line"], 2)
