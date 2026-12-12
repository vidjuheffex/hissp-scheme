"""The `ocotillo` command: running a program, and compiling its libraries ahead."""

import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

GREETING = """
(define-library (greeting)
  (export greet)
  (import (scheme base) (words))
  (begin (define (greet name) (string-append hello ", " name))))
"""
WORDS = """
(define-library (words)
  (export hello)
  (import (scheme base))
  (begin (define hello "Hello")))
"""
PROGRAM = """
(import (scheme base) (scheme write) (scheme process-context) (greeting)
        (only beside loud))
(display (loud (greet (cadr (command-line)))))
(newline)
(write (cddr (command-line)))
(exit 3)
"""


class CommandTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.env = {
            name: value
            for name, value in os.environ.items()
            if name not in ("AKKU_ENV", "R7RS_PATH", "XDG_CACHE_HOME")
            and not name.startswith("OCOTILLO_")
        }
        self.env["HOME"] = self.env["LOCALAPPDATA"] = str(self.root / "home")
        self.project = self.root / "project"
        self.write("project/pyproject.toml", '[tool.ocotillo]\nlibrary-path = ["lib"]\n')
        self.write("project/lib/greeting.sld", GREETING)
        self.write("project/lib/words.sld", WORDS)
        self.write("project/app/beside.py", "def loud(text):\n    return text.upper()\n")
        self.program = self.write("project/app/main.scm", PROGRAM)

    def write(self, path, text):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
        return file

    def ocotillo(self, *args, cwd=None, input=None, **env):
        return subprocess.run(
            [sys.executable, "-m", "ocotillo", *map(str, args)],
            cwd=cwd or self.root,
            env={**self.env, **env},
            input=input,
            text=True,
            capture_output=True,
        )

    def compiled(self, directory):
        return {
            file.name: file.stat().st_mtime_ns
            for file in directory.rglob("*")
            if file.suffix in (".py", ".json")
        }

    def test_a_program_runs_with_its_command_line(self):
        result = self.ocotillo(self.program, "World", "--no-base", "-x")
        self.assertEqual(result.stdout, 'HELLO, WORLD\n("--no-base" "-x")', result.stderr)
        self.assertEqual(result.returncode, 3)
        cache = self.project / ".scheme-build"
        first = self.compiled(cache)
        self.assertLessEqual({"greeting.py", "words.py", "scheme_base.py"}, set(first))

        # The second run compiles nothing.
        result = self.ocotillo(self.program, "again")
        self.assertEqual(result.stdout, "HELLO, AGAIN\n()", result.stderr)
        self.assertEqual(self.compiled(cache), first)
        self.assertFalse((self.root / "home").exists())

    def test_source_libraries_leave_the_normal_cache_alone(self):
        cache = self.project / ".scheme-build"
        result = self.ocotillo("--source-libraries", self.program, "World")
        self.assertEqual((result.returncode, result.stdout), (3, "HELLO, WORLD\n()"),
                         result.stderr)
        self.assertFalse(cache.exists())

        result = self.ocotillo(self.program, "World")
        self.assertEqual(result.returncode, 3, result.stderr)
        first = self.compiled(cache)
        self.assertIn("greeting.py", first)
        result = self.ocotillo("--source-libraries", self.program, "again", "-x")
        self.assertEqual((result.returncode, result.stdout), (3, 'HELLO, AGAIN\n("-x")'),
                         result.stderr)
        self.assertEqual(self.compiled(cache), first)
        result = self.ocotillo(self.program, "again")
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertEqual(self.compiled(cache), first)

    def test_source_libraries_require_sources(self):
        result = self.ocotillo("--source-libraries", self.program,
                               OCOTILLO_PREBUILT=str(self.root / "out"))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("cannot be combined with OCOTILLO_PREBUILT", result.stderr)
        result = self.ocotillo("--source-libraries")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("requires a program", result.stderr)

    def test_an_error_in_the_program_is_reported(self):
        program = self.write("broken.scm", '(import (scheme base))\n(car "x")\n')
        result = self.ocotillo(program)
        self.assertEqual(result.returncode, 1)
        self.assertIn(f'File "{program}", line 2', result.stderr)

    def test_what_cannot_be_run(self):
        for args, message in [
            (["missing.scm"], "can't open missing.scm"),
            (["--no-base", self.program], "are for the REPL"),
            (["build", self.program], "-o"),
            (["build", "missing.scm", "-o", "out"], "can't open missing.scm"),
            # A library is compiled as the one an import of it finds.
            (["build", self.write("stray/greeting.sld", GREETING), "-o", "out",
              "--library-path", self.project / "lib"], "isn't where an import"),
        ]:
            with self.subTest(args=args):
                result = self.ocotillo(*args)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(message, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
        self.write("project/pyproject.toml", "[tool.ocotillo]\nlibraries = []\n")
        result = self.ocotillo(self.program)
        self.assertEqual(result.returncode, 2)
        self.assertIn("unknown [tool.ocotillo] setting: libraries", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_libraries_compiled_ahead_are_loaded_as_they_are(self):
        output = self.root / "out"
        extra = self.write(
            "project/lib/extra.sld",
            "(define-library (extra) (export more) (import (scheme base) (srfi 1))"
            " (begin (define more (iota 3))))",
        )
        result = self.ocotillo("build", self.program, extra, "-o", output)
        self.assertEqual((result.returncode, result.stdout), (0, ""), result.stderr)
        self.assertEqual(
            sorted(file.name for file in output.iterdir()),
            # With `(scheme cxr)`, which `(srfi 1)` imports.
            ["extra.py", "greeting.py", "scheme_base.py", "scheme_cxr.py",
             "scheme_process_context.py", "scheme_write.py", "srfi1.py", "words.py"],
        )

        # Neither the sources nor a cache is needed to run from them, and a
        # source that is there isn't read.
        (self.project / "lib/greeting.sld").unlink()
        (self.project / "lib/words.sld").write_text("(")
        cache = self.project / ".scheme-build"
        for file in cache.rglob("*"):
            if file.is_file():
                file.unlink()
        result = self.ocotillo(self.program, "World", OCOTILLO_PREBUILT=str(output))
        self.assertEqual(result.stdout, "HELLO, WORLD\n()", result.stderr)
        self.assertEqual(self.compiled(cache), {})
        self.assertFalse((self.root / "home").exists())

        # Python finds them there by name as well.
        result = subprocess.run(
            [sys.executable, "-c", "import ocotillo, extra; print(extra.more, extra.__file__)"],
            cwd=self.root,
            env={**self.env, "OCOTILLO_PREBUILT": str(output)},
            text=True,
            capture_output=True,
        )
        self.assertEqual(result.stdout, f"(0 1 2) {output / 'extra.py'}\n", result.stderr)

    def test_a_package_library_is_compiled_where_the_program_runs(self):
        self.write(
            "packed/.akku/lib/packed/thing.sld",
            "(define-library (packed thing) (export thing) (import (scheme base) (scheme char))"
            " (begin (define thing (char-upcase #\\a))))",
        )
        program = self.write(
            "packed/main.scm",
            "(import (scheme base) (scheme write) (packed thing))\n(write thing)\n",
        )
        output = self.root / "out"
        result = self.ocotillo("build", program, "-o", output)
        self.assertEqual(result.returncode, 0, result.stderr)
        # What the package's library imports is there, and it isn't.
        self.assertEqual(
            sorted(file.name for file in output.iterdir()),
            ["scheme_base.py", "scheme_char.py", "scheme_write.py"],
        )
        cache = self.root / "packed/.scheme-build"
        for file in cache.rglob("*"):
            if file.is_file():
                file.unlink()
        result = self.ocotillo(program, OCOTILLO_PREBUILT=str(output))
        self.assertEqual(result.stdout, "#\\A", result.stderr)
        compiled = [name for name in self.compiled(cache) if name.endswith(".py")]
        self.assertEqual(len(compiled), 1, compiled)
        self.assertTrue(compiled[0].startswith("_ocotillo_library_"))

    def test_the_repl_finds_libraries_in_the_working_directory(self):
        self.write("here/place.sld", WORDS.replace("(words)", "(place)"))
        result = self.ocotillo(cwd=self.root / "here", input="(import (place))\nhello\n")
        self.assertIn('scm> "Hello"\n', result.stdout, result.stderr)

    def test_the_functions_behind_the_command(self):
        code = (
            "import sys, ocotillo\n"
            "assert callable(ocotillo.repl)\n"
            "try:\n"
            "    ocotillo.run(sys.argv[1], ['Python'])\n"
            "except SystemExit as stop:\n"
            "    print('; exit', stop.code, sys.argv, sys.modules['__main__'].__file__)\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", code, str(self.program)],
            cwd=self.root, env=self.env, text=True, capture_output=True,
        )
        self.assertEqual(
            result.stdout,
            f"HELLO, PYTHON\n(); exit 3 {[str(self.program), 'Python']} {self.program}\n",
            result.stderr,
        )
