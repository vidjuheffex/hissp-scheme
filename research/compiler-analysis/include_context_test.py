"""Edit actual included Scheme source, rather than an isolated library body."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from completion_test import marked
from lsp_test import Client, cursor
from ocotillo.lang.analysis import ProjectAnalysis
from ocotillo.lang.completion import complete
from ocotillo.lsp.worker import analyze
from ocotillo.lsp.server import Server


ROCK = '''(define BED-THICKNESS 45.0)
(define (bed-rock seed index)
  (let ((draw (geo-random seed index)))
    (if (< draw 0.4) 'limestone 'granite)))
(define (rock-at seed index)
  (bed-rock seed index))
'''
OWNER = '''(define-library (world rock)
  (export rock-at bed-rock)
  (import (scheme base) (scheme inexact) (world geohash))
  (include "rock.scm"))
'''
GEO = '''(define-library (world geohash)
  (export geo-random)
  (import (scheme base))
  (begin (define (geo-random seed index) (+ seed index))))
'''


class IncludeContextTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.src = self.root / "src"
        self.src.mkdir()
        (self.root / "pyproject.toml").write_text(
            '[tool.ocotillo]\nlibrary-path = ["src"]\n', encoding="utf-8"
        )
        self.path = self.src / "rock.scm"
        self.path.write_text(ROCK, encoding="utf-8")
        self.owner = self.src / "world_rock.sld"
        self.owner.write_text(OWNER, encoding="utf-8")
        self.geo = self.src / "world_geohash.sld"
        self.geo.write_text(GEO, encoding="utf-8")

    def inspect(self, text=ROCK, **options):
        return ProjectAnalysis(self.path, text=text, **options)

    def binding(self, project, text, anchor, name):
        offset = text.index(anchor) + anchor.index(name)
        line, column = project.sources[str(self.path)].position(offset)
        result = project.at(line, column)
        self.assertEqual(result["status"], "resolved", result)
        return result["matches"][0]["binding"]

    def test_library_fragment_uses_actual_imports_and_local_scope(self):
        project = self.inspect()
        self.assertEqual(project.context_owner, self.owner)
        self.assertTrue(project.complete, project.diagnostics)
        self.assertFalse(project.unresolved_diagnostics())
        local = self.binding(project, ROCK, "(geo-random seed index)", "index")
        self.assertEqual(local["scope"], "local")
        self.assertEqual(local["definition"]["file"], str(self.path))
        self.assertEqual(local["definition"]["line"], 2)
        imported = self.binding(project, ROCK, "(geo-random seed index)", "geo-random")
        self.assertEqual(imported["definition"]["file"], str(self.geo))
        procedure = self.binding(project, ROCK, "(bed-rock seed index))", "bed-rock")
        self.assertEqual(procedure["signature"], "(bed-rock seed index)")
        self.assertEqual(procedure["definition"]["file"], str(self.path))

    def test_real_typo_is_still_reported_at_fragment_coordinates(self):
        source = ROCK.replace("(geo-random seed index)", "(geo-random seed typo)")
        result = analyze({"path": str(self.path), "text": source})
        warnings = [d for d in result["diagnostics"] if d["code"] == "unresolved-binding"]
        self.assertEqual(len(warnings), 1, result["diagnostics"])
        self.assertEqual(warnings[0]["message"], "Unresolved Scheme binding: typo")
        self.assertEqual(warnings[0]["location"]["uri"], self.path.as_uri())
        self.assertEqual(warnings[0]["location"]["range"]["start"],
                         cursor(source, "(geo-random seed typo)", "typo"))

    def test_completion_signature_and_incomplete_unsaved_fragment(self):
        text, position = marked(ROCK.replace("geo-random seed index", "geo-ran¦ seed index"))
        result = complete({"path": str(self.path), "text": text, "completion": position})
        self.assertIn("geo-random", {item["label"] for item in result["completion"]["items"]})
        text, position = marked(ROCK.replace("(bed-rock seed index))", "(bed-rock seed ¦"))
        result = analyze({"path": str(self.path), "text": text, "signatureHelp": position})
        self.assertEqual(result["signatureHelp"]["activeParameter"], 1)
        self.assertEqual(result["signatureHelp"]["signatures"][0]["label"], "(bed-rock seed index)")
        text, position = marked(ROCK.replace("(bed-rock seed index))", "(bed-ro¦"))
        result = complete({"path": str(self.path), "text": text, "completion": position})
        self.assertIn("bed-rock", {item["label"] for item in result["completion"]["items"]})

    def test_ambiguous_owners_are_not_guessed_and_quoted_includes_are_ignored(self):
        another = self.src / "another.sld"
        another.write_text(
            '''(define-library (another)
                (export) (import (scheme base))
                (begin '(include "rock.scm")))''', encoding="utf-8"
        )
        self.assertEqual(self.inspect().context_owner, self.owner)
        another.write_text(OWNER.replace("(world rock)", "(another)"), encoding="utf-8")
        project = self.inspect()
        self.assertFalse(project.complete)
        self.assertFalse(project.unresolved_diagnostics())
        self.assertTrue(any(d["code"] == "include-context" for d in project.diagnostics))
        self.assertFalse(any(event.span.file == str(self.path) for event in project.occurrences))
        self.assertIsNone(project.context_owner)

    def test_no_owner_does_not_emit_cascading_unresolved_diagnostics(self):
        self.owner.unlink()
        project = self.inspect()
        self.assertFalse(project.unresolved_diagnostics())
        self.assertTrue(any(d["code"] == "include-context" for d in project.diagnostics))

    def test_owner_overlay_and_cache_invalidation(self):
        # Editing an existing owner must invalidate both the source context
        # and the document's previous diagnostic snapshot.
        server = Server()
        self.addCleanup(server.close)
        path = str(self.path)
        server.put(path, self.path.as_uri(), ROCK, 1)
        first = server.snapshot(path)
        self.assertTrue(first.data["complete"])
        self.assertIn(str(self.owner), first.data["stamps"])
        overlay = OWNER.replace("(world geohash)", "")
        server.put(str(self.owner), self.owner.as_uri(), overlay, 1)
        second = server.snapshot(path)
        self.assertIsNot(first, second)
        self.assertTrue(any("geo-random" in d["message"] for d in second.data["diagnostics"]))
        server.put(str(self.owner), self.owner.as_uri(), OWNER, 2)
        self.assertFalse(server.snapshot(path).data["diagnostics"])
        other = self.src / "another.sld"
        other.write_text(OWNER.replace("(world rock)", "(another)"), encoding="utf-8")
        self.assertFalse(server.snapshot(path).data["complete"])

    def test_include_ci_uses_owners_reader_options(self):
        self.owner.write_text(OWNER.replace("include ", "include-ci "), encoding="utf-8")
        source = ROCK.replace("geo-random", "GEO-RANDOM").replace("BED-THICKNESS", "bed-thickness")
        project = self.inspect(source)
        self.assertTrue(project.complete, project.diagnostics)
        self.assertFalse(project.unresolved_diagnostics())

    def test_actual_stdio_push_diagnostics_and_navigation(self):
        client = Client(self.root)
        self.addCleanup(client.close)
        client.request("initialize", {"capabilities": {"textDocument": {
            "publishDiagnostics": {"versionSupport": True}
        }}})
        client.notify("initialized", {})
        uri = self.path.as_uri()
        client.notify("textDocument/didOpen", {"textDocument": {
            "uri": uri, "languageId": "scheme", "version": 1, "text": ROCK,
        }})
        note = client.notifications.get(timeout=10)
        self.assertEqual(note["params"]["diagnostics"], [])
        result = client.request("textDocument/definition", {
            "textDocument": {"uri": uri},
            "position": cursor(ROCK, "(geo-random seed index)", "geo-random"),
        })
        self.assertEqual(result[0]["uri"], self.geo.as_uri())
        invalid = ROCK.replace("(geo-random seed index)", "(geo-random seed typo)")
        client.notify("textDocument/didChange", {
            "textDocument": {"uri": uri, "version": 2},
            "contentChanges": [{"text": invalid}],
        })
        note = client.notifications.get(timeout=10)
        self.assertEqual([d["message"] for d in note["params"]["diagnostics"]],
                         ["Unresolved Scheme binding: typo"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
