"""Source-cache equivalence and invalidation across independent expansions."""

from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from ocotillo.lang.analysis import ProjectAnalysis
from ocotillo.lang.source_cache import SourceCache
from ocotillo.lang.source_info import Source
from ocotillo.lang.python_sources import PythonSources


class SourceCacheTests(unittest.TestCase):
    def test_cache_is_bounded_by_source_size_and_entry_count(self):
        cache = SourceCache(max_entries=2, max_chars=5)
        cache.put("a", "aaa", 1)
        cache.put("b", "b", 2)
        self.assertEqual(cache.get("a", "aaa"), 1)
        cache.put("c", "c", 3)
        self.assertIsNone(cache.get("b", "b"))
        self.assertIsNone(cache.get("a", "changed"))
        cache.put("a", "toolarge", 4)
        self.assertIsNone(cache.get("a", "toolarge"))
        self.assertLessEqual(cache.chars, 5)
        self.assertLessEqual(len(cache.entries), 2)

    def test_cached_expansion_matches_fresh_and_recreates_binding_objects(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            path = root / "main.scm"
            lib = root / "helper.sld"
            lib.write_text("""(define-library (helper)
  (export scoped)
  (import (scheme base))
  (begin
    ;;> Scope documentation.
    (define-syntax scoped
      (syntax-rules () ((_ name value body)
                        (let ((name value)) body))))))
""", encoding="utf-8")
            text = "(import (scheme base) (helper) (concurrency futures))\n(scoped x 1 (+ x 2))\n(touch 1)\n"
            cache = SourceCache()
            first = ProjectAnalysis(path, text=text, source_cache=cache)
            self.assertTrue(first.complete, first.diagnostics)
            before = cache.hits
            for value in (2, 3, 4):
                edited = text.replace("x 1", f"x {value}")
                cached = ProjectAnalysis(path, text=edited, source_cache=cache)
                fresh = ProjectAnalysis(path, text=edited)
                self.assertTrue(cached.complete, cached.diagnostics)
                for line, column in ((2, 3), (2, 9), (3, 2)):
                    self.assertEqual(cached.at(line, column), fresh.at(line, column))
                self.assertFalse(set(cached.labels) & set(first.labels))
            self.assertGreater(cache.hits, before)
            # Cache selection is by exact contents; even equal-length edits
            # to a dependency must update the actual definition metadata.
            lib.write_text(lib.read_text(encoding="utf-8").replace("Scope documentation.", "Other documentation."),
                           encoding="utf-8")
            changed = ProjectAnalysis(path, text=text, source_cache=cache)
            self.assertTrue(changed.complete, changed.diagnostics)
            self.assertIn("Other documentation.", changed.at(2, 3)["matches"][0]["binding"]["documentation"])

    def test_python_metadata_follows_edited_source_and_same_named_modules(self):
        cache = SourceCache()
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            for name, doc in (("first", "First."), ("second", "Second.")):
                folder = root / name
                folder.mkdir()
                (folder / "helper.py").write_text(f'def hello():\n    """{doc}"""\n', encoding="utf-8")
            first = root / "first" / "main.scm"
            second = root / "second" / "main.scm"
            self.assertEqual(PythonSources(first, source_cache=cache).attribute("helper", "hello").documentation, "First.")
            self.assertEqual(PythonSources(second, source_cache=cache).attribute("helper", "hello").documentation, "Second.")
            before = cache.hits
            self.assertEqual(PythonSources(first, source_cache=cache).attribute("helper", "hello").documentation, "First.")
            self.assertGreater(cache.hits, before)
            (first.parent / "helper.py").write_text('def hello():\n    """Third."""\n', encoding="utf-8")
            self.assertEqual(PythonSources(first, source_cache=cache).attribute("helper", "hello").documentation, "Third.")

    def test_comments_and_python_locations_do_not_scan_whole_prefix_or_suffix(self):
        source = Source(Path("/tmp/example.scm"), ";\n;;> First\n;;> Second\n(define x 1)\n")
        self.assertEqual(source.preceding_comment(source.span(source.text.index("(define"), source.text.index("(define") + 1)), "First\nSecond")
        self.assertIsNone(source.preceding_comment(source.span(0, 1)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
