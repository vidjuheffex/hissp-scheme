"""Regression tests for reuse and publication of compiled libraries."""

import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from ocotillo import package_dir


def environment(**changes):
    """This process's environment without the settings a parent run exports."""
    env = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith("OCOTILLO_") and name not in ("AKKU_ENV", "R7RS_PATH")
    }
    return {**env, **changes}


class BuildCacheTests(unittest.TestCase):
    def test_concurrent_builds_and_invalidation(self):
        with TemporaryDirectory() as root:
            root = Path(root)
            package = root / "ocotillo"
            shutil.copytree(package_dir(), package, ignore=shutil.ignore_patterns("__pycache__"))
            build = root / "build"
            source = package / "scheme" / "scheme_file.sld"
            with source.open("a", encoding="utf8") as stream:
                stream.write('\n(include "../../extra.inc")\n')
            include = root / "extra.inc"
            include.write_text("(define probe 1)", "utf8")

            command = [sys.executable, "-c", "import ocotillo, scheme_file; print(scheme_file.probe)"]
            env = environment(OCOTILLO_BUILD_DIR=str(build))

            def run():
                return subprocess.check_output(command, cwd=root, env=env, text=True).strip()

            with subprocess.Popen(
                command, cwd=root, env=env, stdout=subprocess.PIPE, text=True
            ) as first:
                self.assertEqual(run(), "1")
                self.assertEqual(first.communicate()[0].strip(), "1")
                self.assertEqual(first.returncode, 0)

            manifest = build / ".manifest" / "scheme_file.json"
            base = build / ".manifest" / "scheme_base.json"
            original = manifest.stat().st_mtime_ns, base.stat().st_mtime_ns
            self.assertEqual(run(), "1")
            self.assertEqual((manifest.stat().st_mtime_ns, base.stat().st_mtime_ns), original)

            # Same length and timestamps, different source contents.
            stamp = include.stat()
            include.write_text("(define probe 2)", "utf8")
            os.utime(include, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            self.assertEqual(run(), "2")
            # Only the library that includes the file was compiled again.
            self.assertEqual(base.stat().st_mtime_ns, original[1])

            snapshot = manifest.read_bytes()
            output = build / "scheme_file.py"
            generated = output.read_bytes()
            include.write_text("(", "utf8")
            failed = subprocess.run(command, cwd=root, env=env, capture_output=True)
            self.assertNotEqual(failed.returncode, 0)
            self.assertEqual(output.read_bytes(), generated)
            self.assertEqual(manifest.read_bytes(), snapshot)

            include.write_text("(define probe 3)\n(define (branch x) (if x (branch #f) 2))", "utf8")
            self.assertEqual(run(), "3")
            output.write_text("probe = -1", "utf8")
            self.assertEqual(run(), "3")

            # Same length and timestamps, different compiler.
            compiler = package / "lang" / "emit.py"
            stamp = compiler.stat()
            original = compiler.read_text("utf8")
            updated = original.replace('"scheme_procedure"', '"scheme_operation"')
            self.assertNotEqual(original, updated)
            compiler.write_text(updated, "utf8")
            os.utime(compiler, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            self.assertEqual(run(), "3")
            self.assertIn("@_Z_scheme_operation\ndef branch(x):", output.read_text("utf8"))

            # A process that had loaded the old compiler before it could be
            # checked caches nothing, and the next one compiles with the new.
            stamp = compiler.stat()
            compiler.write_text(original, "utf8")
            os.utime(compiler, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            eager = [sys.executable, "-c", "import ocotillo.lang.emit, scheme_file"]
            subprocess.run(eager, cwd=root, env=env, check=True)
            self.assertIn("@_Z_scheme_operation\ndef branch(x):", output.read_text("utf8"))
            self.assertEqual(run(), "3")
            self.assertIn("@_Z_scheme_procedure\ndef branch(x):", output.read_text("utf8"))

    def test_a_library_is_compiled_again_when_one_it_imports_changes(self):
        with TemporaryDirectory() as root:
            root = Path(root)
            (root / "pyproject.toml").write_text('[tool.ocotillo]\nlibrary-path = ["src"]\n')
            (root / "src" / "shapes").mkdir(parents=True)
            sides = root / "src" / "shapes" / "sides.sld"
            sides.write_text(
                "(define-library (shapes sides)\n"
                "  (export sides)\n"
                "  (import (scheme base))\n"
                "  (begin (define-syntax sides (syntax-rules () ((_) 4)))))\n"
            )
            # A library that only passes the macro on compiles to the same
            # Python whatever the macro expands to.
            (root / "src" / "shapes_all.sld").write_text(
                "(define-library (shapes all)\n"
                "  (export sides)\n"
                "  (import (shapes sides)))\n"
            )
            (root / "src" / "shapes_area.sld").write_text(
                "(define-library (shapes area)\n"
                "  (export perimeter)\n"
                "  (import (scheme base) (shapes all))\n"
                "  (begin (define (perimeter side) (* side (sides)))))\n"
            )
            command = [
                sys.executable, "-c",
                "import ocotillo, shapes_area; print(shapes_area.perimeter(3))",
            ]

            def run():
                return subprocess.check_output(
                    command, cwd=root, env=environment(), text=True
                ).strip()

            def compiled():
                return {
                    file.stem: file.stat().st_mtime_ns
                    for file in (root / ".scheme-build" / ".manifest").glob("*.json")
                }

            self.assertEqual(run(), "12")
            first = compiled()
            self.assertLessEqual({"shapes_sides", "shapes_all", "shapes_area"}, set(first))
            self.assertEqual(run(), "12")
            self.assertEqual(compiled(), first)

            sides.write_text(sides.read_text().replace("((_) 4)", "((_) 3)"))
            self.assertEqual(run(), "9")
            second = compiled()
            changed = {name for name in second if second[name] != first[name]}
            self.assertEqual(changed, {"shapes_sides", "shapes_all", "shapes_area"})
