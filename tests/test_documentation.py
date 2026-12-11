"""Documentation regression tests; no renderer or network required."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from web.doc_inventory import preceding_comment
from web.doc_specs import REPORT_ARCHIVE, load_specs, standard, verify_sources
from web.build_docs import formals, guide_links, ROOT, SOURCES


class DocumentationTests(unittest.TestCase):
    def test_upstream_snapshots(self):
        verify_sources()
        self.assertTrue(REPORT_ARCHIVE.is_file())
        self.assertFalse((SOURCES / 'r7rs').exists())
        specs = load_specs()
        self.assertIn("(map proc list1 list2 ...)", specs["r7rs"]["map"]["signatures"])
        self.assertEqual(set(specs), {"r7rs"})
        self.assertEqual(standard(["srfi", 158]), (158, "https://srfi.schemers.org/srfi-158/"))
        self.assertEqual(standard(["scheme", "generator"]), standard(["srfi", 158]))
        self.assertEqual(standard(["srfi", 999]), (999, "https://srfi.schemers.org/srfi-999/"))

    def test_source_helpers(self):
        self.assertEqual(preceding_comment([";;> A", "  ;;> B", "(define x 1)"], 3), "A\nB")
        self.assertEqual(preceding_comment([";;> Not adjacent", "", "(define x 1)"], 3), "")
        self.assertEqual(formals("f", "args"), "(f . args)")
        self.assertEqual(formals("f", "(a b . rest)"), "(f a b . rest)")
        self.assertIn("https://github.com/", guide_links("[source](../README.md)"))
        self.assertEqual(guide_links("[local](repl.md)"), "[local](repl.md)")

    def test_original_chibi_scribble_suite(self):
        with tempfile.TemporaryDirectory() as cache:
            run = subprocess.run(
                [sys.executable, "-m", "ocotillo", "--library-path", str(SOURCES),
                 "--build-dir", cache, str(SOURCES / "run-scribble-tests.scm")],
                cwd=ROOT, capture_output=True, text=True, timeout=120,
            )
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertIn("TOTAL: 106 FAILURES: 0", run.stdout)

    def test_generated_reference(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "manual"
            run = subprocess.run(
                [sys.executable, "-m", "web.build_docs", str(output), "--markdown-only"],
                cwd=ROOT, capture_output=True, text=True, timeout=240,
            )
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertTrue((output / "coverage.md").exists())
            generator = (output / "reference" / "scheme_generator.md").read_text()
            self.assertIn("make-range-generator", generator)
            self.assertIn("Binding origin: <code>srfi158</code>", generator)
            self.assertIn("https://srfi.schemers.org/srfi-158/", generator)
            self.assertIn("../libraries.md#srfi-158", generator)
            self.assertNotIn("Upstream specification excerpt", generator)
            self.assertNotIn("No description extracted yet.", generator)
            logging = (output / "reference" / "srfi215.md").read_text()
            self.assertIn("https://srfi.schemers.org/srfi-215/", logging)
            self.assertIn("../libraries.md#srfi-215", logging)
            self.assertNotIn("Upstream specification excerpt", logging)
            futures = (output / "reference" / "concurrency_futures.md").read_text()
            self.assertIn("Wait for a future and return its values", futures)
            self.assertIn("<code>await</code>", futures)
            base = (output / "reference" / "scheme_base.md").read_text()
            self.assertIn("<code>when</code>", base)
            self.assertIn("**Syntax**", base)
            self.assertIn("Upstream specification excerpt", base)
            self.assertTrue((output / "credits.md").exists())
            inventory = json.loads((output / "inventory.json").read_text())
            for lib in inventory["libraries"]:
                page = (output / "reference" / (lib["module"] + ".md")).read_text()
                self.assertEqual(page.count("\n## "), len(lib["exports"]))
                parts = lib["library"]
                if parts[0] == "srfi":
                    number = parts[1]
                    self.assertIn(f"https://srfi.schemers.org/srfi-{number}/", page)
                    self.assertNotIn("Upstream specification excerpt", page)
                    self.assertNotIn("No description extracted yet.", page)


if __name__ == "__main__":
    unittest.main()
