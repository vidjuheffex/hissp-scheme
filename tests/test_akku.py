"""Exercise the native REPL against the R7RS layout produced by Akku."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile
from io import BytesIO


ROOT = Path(__file__).resolve().parents[1]


class AkkuProjectTests(unittest.TestCase):
    def test_project_and_activated_environment(self):
        with TemporaryDirectory() as temporary:
            project = Path(temporary) / "example"
            lib = project / ".akku/lib"
            (lib / "srfi").mkdir(parents=True)
            # Use the published SRFI 8 library with the source-relative include
            # and the same source symlink layout as Akku's native R7RS installer.
            releases = ROOT / "web/akku"
            record = json.loads((releases / "catalog.json").read_text())["(srfi 8)"]
            with ZipFile(releases / "archives.zip") as bundle:
                blob = bundle.read(record["sha256"] + ".tgz")
            with tarfile.open(fileobj=BytesIO(blob)) as archive:
                archive.extractall(project / ".akku/src", filter="data")
            source = project / ".akku/src" / record["libraries"]["srfi/8.sld"]
            (lib / "srfi/8.sld").symlink_to(source)
            (lib / "nested.sld").write_text("""
(define-library (nested)
  (import (scheme base) (srfi 8))
  (export answer)
  (begin (define answer (receive (a b) (values 19 23) (+ a b)))))
""")
            child = project / "app"
            child.mkdir()
            env = {
                k: v
                for k, v in os.environ.items()
                if k not in ("AKKU_ENV", "R7RS_PATH", "XDG_CACHE_HOME")
                and not k.startswith("OCOTILLO_")
            }
            # Outside a project the libraries are compiled into the user's cache.
            env["HOME"] = env["LOCALAPPDATA"] = temporary
            for cwd, active, args in [
                (child, {}, []),
                (Path(temporary), {"AKKU_ENV": str(project)}, []),
                (Path(temporary), {}, ["--library-path", str(lib)]),
            ]:
                with self.subTest(cwd=cwd, args=args):
                    result = subprocess.run(
                        [sys.executable, "-m", "ocotillo.repl", *args],
                        cwd=cwd,
                        env={**env, **active},
                        text=True,
                        capture_output=True,
                        check=True,
                        input="(cond-expand ((library (nested)) 77) (else 0))\n(import (nested))\nanswer\n",
                    )
                    self.assertIn("scm> 77\n", result.stdout)
                    self.assertIn("scm> 42\n", result.stdout, result.stderr)

    def test_failed_import_can_be_fixed_and_retried(self):
        from ocotillo import libraries, names
        from ocotillo.lang.module import install_import

        with TemporaryDirectory() as directory:
            file = Path(directory) / "retry.sld"
            file.write_text("(define-library (wrong) (export))")
            before = libraries.settings()
            libraries.configure(package_path=[directory], build_dir=Path(directory) / "build")
            self.addCleanup(
                libraries.configure, package_path=before.package_path, build_dir=before.build_dir
            )
            with self.assertRaisesRegex(ImportError, "must declare"):
                install_import({}, ("retry",))
            file.write_text(
                '(define-library (retry) (import (scheme base)) (begin (error "failed")))'
            )
            with self.assertRaisesRegex(Exception, "failed"):
                install_import({}, ("retry",))
            file.write_text(
                "(define-library (retry) (import (scheme base)) (export ok?) (begin (define ok? #t)))"
            )
            env = {}
            install_import(env, ("retry",))
            self.assertIs(env[names.munge("ok?")], True)
