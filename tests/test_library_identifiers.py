"""Identifiers a library exports that Python would spell another way.

Those with dots, across libraries with `dot-syntax` and without, and those
written with one of the compiler's spellings in them.
"""

import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


PLAIN = """
(define-library (plain names)
  (export point.x set-point.x! quoted.name .hidden a...)
  (import (scheme base))
  (begin
    (define point.x 1)
    (define .hidden 2)
    (define a... 3)
    (define (set-point.x! value) (set! point.x value) point.x)
    (define-syntax quoted.name
      (syntax-rules () ((_ part.one) '(part.one template.name))))))
"""

DOTTED = """
(define-library (dotted user)
  (export shout upper-of lower-of renamed-point)
  (import (scheme base)
          (only (scheme python) dot-syntax)
          (only ocotillo.lang.core er-macro-transformer)
          (rename (only (plain names) point.x) (point.x renamed-point)))
  (begin
    (define (shout text) (.upper text))
    (define-syntax upper-of
      (syntax-rules () ((_ text) (.upper text))))
    (define-syntax lower-of
      (er-macro-transformer
        (lambda (form rename compare) (list (rename '.lower) (cadr form)))))))
"""

ESCAPED = """
(define-library (escaped names)
  (export foo__bar foo-bar (rename plain x__y) done_Zq_ done?)
  (import (scheme base))
  (begin
    (define foo__bar 1)
    (define foo-bar 2)
    (define plain 4)
    (define done_Zq_ 5)
    (define done? 6)))
"""


def run(lib, program):
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("AKKU_ENV", "R7RS_PATH") and not k.startswith("OCOTILLO_")
    }
    return subprocess.run(
        [sys.executable, "-m", "ocotillo.repl", "--no-base", "--library-path", str(lib),
         "--build-dir", str(lib / "build")],
        env=env,
        text=True,
        capture_output=True,
        check=True,
        input=program,
    )


class DotSyntaxTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.lib = Path(temporary.name)
        (self.lib / "plain").mkdir()
        (self.lib / "plain/names.sld").write_text(PLAIN)
        (self.lib / "dotted").mkdir()
        (self.lib / "dotted/user.sld").write_text(DOTTED)
        (self.lib / "escaped").mkdir()
        (self.lib / "escaped/names.sld").write_text(ESCAPED)

    def test_a_library_exports_dotted_names(self):
        result = run(
            self.lib,
            "(import (scheme base) (plain names))\n"
            "(list point.x .hidden a...)\n"
            "(set-point.x! 8)\n"
            "(quoted.name my.name)\n",
        )
        self.assertIn("scm> (1 2 3)\n", result.stdout, result.stderr)
        self.assertIn("scm> 8\n", result.stdout, result.stderr)
        self.assertIn("scm> (my.name template.name)\n", result.stdout, result.stderr)

    def test_the_dot_syntax_belongs_to_the_module_that_wrote_the_name(self):
        result = run(
            self.lib,
            "(import (scheme base) (dotted user))\n"
            '(shout "ab")\n'
            '(upper-of "cd")\n'
            '(lower-of "GH")\n'
            "renamed-point\n"
            # This module doesn't have the dot syntax, so `.upper` is a
            # variable, and it has none of that name.
            '(.upper "ef")\n'
            "(define .upper 5)\n"
            ".upper\n",
        )
        self.assertIn('scm> "AB"\n', result.stdout, result.stderr)
        self.assertIn('scm> "CD"\n', result.stdout, result.stderr)
        self.assertIn("scm> 1\n", result.stdout, result.stderr)
        self.assertIn('scm> "gh"\n', result.stdout, result.stderr)
        self.assertNotIn("EF", result.stdout)
        self.assertIn("NameError", result.stderr)
        self.assertIn("scm> 5\n", result.stdout, result.stderr)

    def test_importing_the_dot_syntax_at_the_repl_turns_it_on(self):
        result = run(
            self.lib,
            "(import (scheme base))\n"
            "(define text.value 1)\n"
            "text.value\n"
            "(import (scheme python))\n"
            '(.upper "ab")\n'
            "math..pi\n",
        )
        self.assertIn("scm> 1\n", result.stdout, result.stderr)
        self.assertIn('scm> "AB"\n', result.stdout, result.stderr)
        self.assertIn("scm> 3.14159", result.stdout, result.stderr)

    def test_a_library_exports_names_written_with_an_escape(self):
        result = run(
            self.lib,
            "(import (scheme base) (escaped names))\n"
            "(list foo__bar foo-bar x__y done_Zq_ done?)\n"
            "(import (prefix (only (escaped names) foo__bar foo-bar) p-))\n"
            "(list p-foo__bar p-foo-bar)\n"
            "(import (rename (only (escaped names) foo__bar) (foo__bar y__z)))\n"
            "(+ y__z 10)\n",
        )
        self.assertIn("scm> (1 2 4 5 6)\n", result.stdout, result.stderr)
        self.assertIn("scm> (1 2)\n", result.stdout, result.stderr)
        self.assertIn("scm> 11\n", result.stdout, result.stderr)


if __name__ == "__main__":
    unittest.main()
