"""Regression tests for reuse and publication of the bundled libraries."""

import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from hissp_scheme import package_dir


class BuildCacheTests(unittest.TestCase):
    def test_concurrent_builds_and_invalidation(self):
        with TemporaryDirectory() as root:
            root = Path(root)
            package = root / "hissp_scheme"
            shutil.copytree(package_dir(), package, ignore=shutil.ignore_patterns("__pycache__"))
            build = root / "build"
            source = package / "scheme" / "scheme_file.sld"
            with source.open("a", encoding="utf8") as stream:
                stream.write('\n(include "../../extra.inc")\n')
            include = root / "extra.inc"
            include.write_text("(define probe 1)", "utf8")

            command = [
                sys.executable, "-c",
                "from hissp_scheme.build import build_core_libraries; "
                "build_core_libraries('build'); import scheme_file; print(scheme_file.probe)",
            ]

            def run():
                return subprocess.check_output(command, cwd=root, text=True).strip()

            with subprocess.Popen(command, cwd=root, stdout=subprocess.PIPE, text=True) as first:
                self.assertEqual(run(), "1")
                self.assertEqual(first.communicate()[0].strip(), "1")
                self.assertEqual(first.returncode, 0)

            manifest = build / ".scheme-build.json"
            original = manifest.stat().st_mtime_ns
            self.assertEqual(run(), "1")
            self.assertEqual(manifest.stat().st_mtime_ns, original)

            # Same length and timestamps, different source contents.
            stamp = include.stat()
            include.write_text("(define probe 2)", "utf8")
            os.utime(include, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            self.assertEqual(run(), "2")

            snapshot = manifest.read_bytes()
            output = build / "scheme_file.py"
            generated = output.read_bytes()
            include.write_text("(", "utf8")
            failed = subprocess.run(command, cwd=root, capture_output=True)
            self.assertNotEqual(failed.returncode, 0)
            self.assertEqual(output.read_bytes(), generated)
            self.assertEqual(manifest.read_bytes(), snapshot)

            include.write_text("(define probe 3)\n(define (branch x) (if x 1 2))", "utf8")
            self.assertEqual(run(), "3")
            output.write_text("probe = -1", "utf8")
            self.assertEqual(run(), "3")

            compiler = package / "macro" / "inline.py"
            stamp = compiler.stat()
            original = compiler.read_text("utf8")
            updated = original.replace('f" else ({alternate_code}', 'f"  else({alternate_code}')
            self.assertNotEqual(original, updated)
            compiler.write_text(updated, "utf8")
            os.utime(compiler, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            self.assertEqual(run(), "3")
            self.assertIn("else(", output.read_text("utf8"))
