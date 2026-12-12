"""End-to-end project research tests: no replacement Scheme scope engine."""

from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from ocotillo import libraries
from ocotillo.lang import module
from ocotillo.lang.analysis import ProjectAnalysis
from ocotillo.lang.source_info import Source


def blocked(*args, **kwargs):
    raise AssertionError("the analyzer tried to execute or import application code")


class ProjectTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.path = self.root / "main.scm"

    def write(self, filename, text):
        path = self.root / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def analyze(self, text, *, work_limit=250_000):
        before = dict(os.environ)
        settings = libraries._settings
        with (
            patch.object(libraries, "load", blocked),
            patch.object(libraries, "configure", blocked),
            patch.object(libraries.importlib.metadata, "entry_points", blocked),
            patch.object(module.Session, "run", blocked),
            patch.object(module.Session, "_run", blocked),
            patch.object(module.Session, "_value", blocked),
            patch.object(module, "_execute", blocked),
            patch.object(module.importlib, "import_module", blocked),
        ):
            analysis = ProjectAnalysis(self.path, text=text, work_limit=work_limit)
        self.assertEqual(before, dict(os.environ))
        self.assertIs(libraries._settings, settings)
        self.assertFalse((self.root / ".scheme-build").exists())
        return analysis

    def query(self, project, anchor, token, *, occurrence=0, file=None):
        path = str(file or self.path)
        text = project.sources[path].text
        self.assertEqual(text.count(anchor), 1, anchor)
        offset = -1
        for _ in range(occurrence + 1):
            offset = anchor.index(token, offset + 1)
        offset += text.index(anchor)
        line, column = project.sources[path].position(offset)
        return project.at(line, column, file=path)

    def binding(self, project, anchor, token, **kwargs):
        result = self.query(project, anchor, token, **kwargs)
        self.assertEqual(result["status"], "resolved", result)
        self.assertEqual(len(result["matches"]), 1, result)
        return result["matches"][0]

    def text_at(self, project, range_):
        source = project.sources.get(range_["file"])
        text = (source.text if source is not None else
                Path(range_["file"]).read_text(encoding="utf-8"))
        return text[range_["start"]:range_["end"]]

    def test_actual_futures(self):
        project = self.analyze("""(import (scheme base) (concurrency futures))
(define job (future (+ 1 2)))
(touch job)
(touch 42)
(let ((touch display))
  (touch "local"))
""")
        self.assertTrue(project.complete, project.diagnostics)
        touch = self.binding(project, "(touch job)", "touch")
        self.assertEqual(touch["binding"]["origin"], "(concurrency futures)")
        self.assertEqual(self.text_at(project, touch["binding"]["definition"]), "touch")
        self.assertTrue(touch["binding"]["definition"]["file"].endswith("concurrency_futures.sld"))
        self.assertIn("Alias of", touch["binding"]["documentation"])
        self.assertEqual(touch["binding"]["implementation"]["name"], "await")
        self.assertIn("await", touch["binding"]["signature"])
        self.assertEqual(touch["imports"][0]["library"], "(concurrency futures)")
        self.assertEqual(self.text_at(project, touch["imports"][0]["range"]), "(concurrency futures)")
        self.assertEqual([ref["range"]["line"] for ref in touch["references"]], [3, 4])
        local = self.binding(project, '(touch "local")', "touch")
        self.assertEqual(local["binding"]["scope"], "local")
        self.assertEqual(local["imports"], [])
        self.assertEqual(local["binding"]["definition"]["line"], 5)
        self.assertEqual([ref["range"]["line"] for ref in local["references"]], [5, 6])
        future = self.binding(project, "(future (+", "future")
        self.assertEqual(future["binding"]["kind"], "syntax")
        self.assertIn("expression", future["binding"]["signature"])
        plus = self.binding(project, "(+ 1 2)", "+")
        self.assertEqual(plus["binding"]["language"], "python")

    def test_actual_fetch(self):
        project = self.analyze("""(import (scheme base) (net fetch))
(define response (fetch "http://example.invalid/"))
(response-status response)
(abort-signal-timeout 1)
""")
        self.assertTrue(project.complete, project.diagnostics)
        fetch = self.binding(project, '(fetch "http', "fetch")
        self.assertEqual(fetch["binding"]["origin"], "(net fetch)")
        self.assertEqual(fetch["binding"]["signature"], "(fetch input . init)")
        alias = self.binding(project, "(abort-signal-timeout 1)", "abort-signal-timeout")["binding"]
        self.assertEqual(self.text_at(project, alias["definition"]), "abort-signal-timeout")
        implementation = alias["implementation"]
        self.assertEqual(implementation["language"], "python")
        self.assertEqual(implementation["origin"], "ocotillo.runtime.fetch_abort")
        self.assertEqual(self.text_at(project, implementation["definition"]), "timeout_signal")
        self.assertIn("seconds", alias["signature"])
        accessor = self.binding(project, "(response-status response)", "response-status")
        self.assertEqual(self.text_at(project, accessor["binding"]["definition"]), "response-status")
        self.assertTrue(accessor["binding"]["definition"]["file"].endswith("net_fetch.sld"))

    def test_python_direct_imports_and_dots(self):
        marker = self.root / "executed"
        self.write("probe_impl.py", f"""from pathlib import Path
Path({str(marker)!r}).write_text("executed")
def add_one(n: int) -> int:
    \"\"\"Adds one in Python.\"\"\"
    return n + 1
""")
        project = self.analyze("""(import (scheme base) (scheme python)
        (only probe_impl add_one)
        (prefix probe_impl py-)
        (only json dumps))
(add_one 1)
(py-add-one 2)
(probe_impl..add_one 3)
(dumps 1)
(math..floor 3.5)
""")
        self.assertTrue(project.complete, project.diagnostics)
        self.assertFalse(marker.exists())
        self.assertNotIn("probe_impl", sys.modules)
        a = self.binding(project, "(add_one 1)", "add_one")
        b = self.binding(project, "(py-add-one 2)", "py-add-one")
        c = self.binding(project, "(probe_impl..add_one 3)", "probe_impl..add_one")
        self.assertEqual(a["binding"]["definition"], b["binding"]["definition"])
        self.assertEqual(a["binding"]["definition"], c["binding"]["definition"])
        self.assertEqual(a["binding"]["signature"], "add_one(n: int) -> int")
        self.assertEqual(a["binding"]["documentation"], "Adds one in Python.")
        self.assertEqual(self.text_at(project, a["imports"][0]["range"]), "(only probe_impl add_one)")
        self.assertEqual(self.text_at(project, b["imports"][0]["range"]), "(prefix probe_impl py-)")
        self.assertEqual(c["imports"], [])
        dumps = self.binding(project, "(dumps 1)", "dumps")["binding"]
        self.assertIn("Serialize", dumps["documentation"])
        self.assertEqual(self.binding(project, "(math..floor 3.5)", "math..floor")["binding"]["origin"], "math")

    def test_project_path_include_macro_and_reexport(self):
        self.write("pyproject.toml", '[tool.ocotillo]\nlibrary-path = ["lib"]\n')
        library = self.write("lib/demo/values.sld", """(define-library (demo values)
  (export with-value bind-twice)
  (import (scheme base))
  (include "body.scm"))
""")
        body = self.write("lib/demo/body.scm", """;;> Bind the supplied name before evaluating the body.
(define-syntax with-value
  (syntax-rules () ((_ name value body) (let ((name value)) body))))
(define-syntax bind-twice
  (syntax-rules () ((_ name)
    (list (let ((name 1)) name) (let ((name 2)) name)))))
""")
        self.write("lib/demo/reexport.sld", """(define-library (demo reexport)
  (export (rename with-value use-value) bind-twice)
  (import (demo values)))
""")
        project = self.analyze("""(import (scheme base)
        (prefix (only (demo reexport) use-value bind-twice) p:))
(define x 100)
(p:use-value x 42 (+ x 1))
(p:bind-twice y)
""")
        self.assertTrue(project.complete, project.diagnostics)
        macro = self.binding(project, "(p:use-value x", "p:use-value")
        self.assertEqual(macro["binding"]["origin"], "(demo values)")
        self.assertEqual(macro["imports"][0]["library"], "(demo reexport)")
        self.assertEqual(macro["binding"]["definition"]["file"], str(body))
        self.assertIn("Bind the supplied name", macro["binding"]["documentation"])
        definition = self.binding(project, "p:use-value x 42", "x")
        reference = self.binding(project, "(+ x 1)", "x")
        self.assertEqual(definition["binding"]["definition"], reference["binding"]["definition"])
        self.assertEqual(reference["binding"]["scope"], "local")
        multiple = self.query(project, "(p:bind-twice y)", "y")
        self.assertEqual(multiple["status"], "ambiguous", multiple)
        self.assertEqual(len(multiple["matches"]), 2)
        self.assertIn(str(library), project.sources)

    def test_unknown_procedural_macro_does_not_execute(self):
        marker = self.root / "procedural-ran"
        self.write("unsafe_plugin.py", f"""from pathlib import Path
Path({str(marker)!r}).write_text("executed")
def transformer(form):
    raise AssertionError("must never run")
""")
        project = self.analyze("""(import (scheme base) (only unsafe_plugin transformer))
(define-syntax arbitrary transformer)
(arbitrary name)
(define (independent n) n)
(independent 42)
""")
        self.assertFalse(marker.exists())
        self.assertNotIn("unsafe_plugin", sys.modules)
        self.assertFalse(project.complete)
        self.assertTrue(any("procedural macro not expanded" in item["message"]
                            for item in project.diagnostics), project.diagnostics)
        macro = self.binding(project, "(arbitrary name)", "arbitrary")
        self.assertEqual(macro["binding"]["kind"], "syntax")
        operand = self.query(project, "(arbitrary name)", "name")
        self.assertEqual(operand["status"], "not-analyzed")
        self.assertEqual(self.binding(project, "(independent 42)", "independent")["binding"]["signature"],
                         "(independent n)")

    def test_application_and_library_initializers_never_run(self):
        marker = self.root / "library-ran"
        self.write("side_effect.py", f"""from pathlib import Path
Path({str(marker)!r}).write_text("imported")
def run():
    Path({str(marker)!r}).write_text("called")
    return 1
""")
        self.write("unsafe.sld", """(define-library (unsafe)
  (export value)
  (import (scheme base) (only side_effect run))
  (begin (define value (run)) (run)))
""")
        project = self.analyze("""(import (scheme base) (unsafe) (only side_effect run))
(run)
value
""")
        self.assertTrue(project.complete, project.diagnostics)
        self.assertFalse(marker.exists())
        self.assertNotIn("side_effect", sys.modules)
        self.assertEqual(project.at(3, 1)["matches"][0]["binding"]["origin"], "(unsafe)")

    def test_shadowed_transformer_constructor_is_not_trusted(self):
        project = self.analyze("""(import (scheme base) (scheme python) ocotillo.lang.core)
(define (er-macro-transformer ignored) ignored)
(define-syntax not-trusted (er-macro-transformer ocotillo.lang.derived..define_record_type))
(not-trusted <r> (new-r) r?)
(define independent 3)
independent
""")
        self.assertFalse(project.complete)
        self.assertTrue(any("procedural macro not expanded: not-trusted" in d["message"]
                            for d in project.diagnostics), project.diagnostics)
        self.assertEqual(project.at(6, 1)["status"], "resolved")

    def test_cond_expand_uses_source_availability_without_imports(self):
        self.write("feature-test.sld", """(define-library (feature-test)
  (export answer)
  (import (scheme base))
  (cond-expand ((library (concurrency futures))
                (begin (define answer 42)))))
""")
        project = self.analyze("""(import (scheme base) (feature-test))
answer
(cond-expand (r7rs (let ((a 1)) a)) (else 0))
""")
        self.assertTrue(project.complete, project.diagnostics)
        self.assertEqual(project.at(2, 1)["matches"][0]["binding"]["origin"], "(feature-test)")

    def test_incomplete_prefix_and_unavailable_import(self):
        project = self.analyze("""(import (scheme base) (missing lib))
(define independent 42)
(+ independent 1)
(+ independent
""")
        self.assertFalse(project.complete)
        self.assertTrue(any("missing lib" in d["message"] for d in project.diagnostics))
        self.assertEqual(project.at(3, 4)["status"], "resolved")
        self.assertEqual(project.at(4, 4)["status"], "not-analyzed")

    def test_recursive_macro_hits_a_work_limit(self):
        project = self.analyze("""(import (scheme base))
(define-syntax forever (syntax-rules () ((_) (forever))))
(forever)
""", work_limit=40_000)
        self.assertFalse(project.complete)
        self.assertTrue(any("work limit" in d["message"] for d in project.diagnostics),
                        project.diagnostics)

    def test_json_serializable_index(self):
        project = self.analyze("""(import (scheme base) (concurrency futures))
(touch 1)
""")
        result = project.at(2, 2)
        self.assertEqual(json.loads(json.dumps(result)), result)


if __name__ == "__main__":
    unittest.main(verbosity=2)
