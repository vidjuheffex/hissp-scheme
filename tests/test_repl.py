"""Regression tests for interactive Scheme input."""

from importlib.metadata import version
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import ocotillo


class VersionTests(unittest.TestCase):
    def test_the_repl_prints_the_installed_version(self):
        result = subprocess.run(
            [sys.executable, "-m", "ocotillo.repl", "--version"],
            text=True, capture_output=True, check=True,
        )
        self.assertEqual(result.stdout, f"Ocotillo {version('ocotillo-scheme')}\n")

    def test_features_name_the_version(self):
        source = "(import (scheme write))\n(write (and (memq 'ocotillo (features)) #t))\n"
        source += f"(cond-expand (ocotillo-{ocotillo.__version__} (write 'this-version)))\n"
        result = subprocess.run(
            [sys.executable, "-m", "ocotillo.repl"],
            input=source, text=True, capture_output=True, check=True,
        )
        self.assertNotIn("Error", result.stderr)
        self.assertIn("scm> #t", result.stdout)
        self.assertIn("this-version", result.stdout)

    def test_the_changelog_describes_this_version(self):
        changelog = (Path(__file__).parents[1] / "CHANGELOG.md").read_text()
        self.assertIn(f"\n## [{ocotillo.__version__}] - ", changelog)


class SchemeREPLTests(unittest.TestCase):
    def test_pasted_library_expands_its_macros(self):
        source = """(define-library (example composed)
  (export answer)
  (import (scheme base))
  (begin
    (define-syntax twice (syntax-rules () ((_ x) (+ x x))))
    (define-syntax four-times (syntax-rules () ((_ x) (twice (twice x)))))
    (define answer (four-times 10))))
answer
"""
        result = subprocess.run(
            [sys.executable, "-m", "ocotillo.repl", "--no-base"],
            input=source,
            text=True,
            capture_output=True,
            check=True,
        )
        self.assertNotIn("Error", result.stderr)
        self.assertIn("scm> 40\n", result.stdout)

    def test_quote_requires_a_binding_in_no_base_mode(self):
        source = """(import (rename (only (scheme base) quote) (quote q)))
'42
(quote 42)
(q 43)
"""
        result = subprocess.run(
            [sys.executable, "-m", "ocotillo.repl", "--no-base"],
            input=source, text=True, capture_output=True, check=True,
        )
        self.assertEqual(result.stderr.count("NameError:"), 2, result.stderr)
        self.assertIn("43", result.stdout)

    def test_definition_of_a_syntax_name_prints_nothing(self):
        source = """(define (when . items) items)
(define unless 2)
(when unless)
"""
        result = subprocess.run(
            [sys.executable, "-m", "ocotillo.repl"],
            input=source, text=True, capture_output=True, check=True,
        )
        self.assertNotIn("#f", result.stdout)
        self.assertIn("scm> (2)\n", result.stdout, result.stderr)

    def test_only_the_input_can_be_incomplete(self):
        source = """(import (scheme read))
(read (open-input-string "(1 2"))
(+ 1
   2)
(import (only (scheme base) (car first)))
(+ 3 4)
"""
        result = subprocess.run(
            [sys.executable, "-m", "ocotillo.repl"],
            input=source, text=True, capture_output=True, check=True,
        )
        self.assertIn("SyntaxError: read: end of file inside list", result.stderr)
        self.assertIn("SyntaxError: only import set takes identifiers", result.stderr)
        self.assertIn("... 3\n", result.stdout, result.stderr)
        self.assertIn("scm> 7\n", result.stdout, result.stderr)

    def test_a_form_echoes_one_value(self):
        source = """(begin 'first 'second)
(begin 'unseen (define defined-last 1))
(define-syntax both (syntax-rules () ((_ a b) (begin a b))))
(both 'third 'fourth)
(begin)
"""
        result = subprocess.run(
            [sys.executable, "-m", "ocotillo.repl"],
            input=source, text=True, capture_output=True, check=True,
        )
        self.assertEqual(
            result.stdout.partition("scm> ")[2],
            "second\nscm> scm> scm> fourth\nscm> scm> ",
            result.stderr,
        )

    def test_library_exports_named_like_syntax(self):
        words = """(define-library (probe words)
  (export if raise None and (rename or either) add-twice shout names)
  (import (except (scheme base) if raise and or))
  (begin
    (define (if a b) (+ a b))
    (define (raise x) (list 'raised x))
    (define None 'none)
    (define and 7)
    (define (or . items) items)
    (define-syntax add-twice (syntax-rules () ((_ a b) (if (if a b) (if a b)))))
    (define-syntax shout (syntax-rules () ((_ x) (list (raise x) None and (or 1 2)))))
    (define-syntax name-of (syntax-rules () ((_ x) 'x)))
    (define-syntax names
      (syntax-rules () ((_) (list (name-of if) (name-of car) (name-of None)))))))
"""
        prefixed = """(define-library (probe prefixed)
  (export (rename b:begin begin) (rename b:when when) collect b:if)
  (import (prefix (scheme base) b:))
  (begin
    (b:define (b:begin . items) items)
    (b:define-syntax b:when (b:syntax-rules () ((_ x) (b:quote (mine x)))))
    (b:define (collect b:cond)
      (b:define (b:let . items) items)
      (b:let (b:cond 1 2) (b:begin 3)))))
"""
        source = """(import (only (scheme base) list quote define) (probe words))
(list (if 1 2) (raise 3) None and (either 1 2))
(list (add-twice 1 2) (shout 4) (names))
(define (local if) (add-twice 1 2))
(local list)
(import (prefix (probe prefixed) p:))
(list (p:begin 1 2) (p:when 5) (p:collect list) (p:b:if #t 1 2))
"""
        with TemporaryDirectory() as directory:
            library = Path(directory) / "probe"
            library.mkdir()
            (library / "words.sld").write_text(words)
            (library / "prefixed.sld").write_text(prefixed)
            # The second run reads the libraries the first one compiled.
            for run in ("compiled", "cached"):
                with self.subTest(run=run):
                    result = subprocess.run(
                        [sys.executable, "-m", "ocotillo.repl", "--no-base",
                         "--library-path", directory, "--build-dir", directory + "/build"],
                        input=source, text=True, capture_output=True, check=True,
                    )
                    self.assertNotIn("Error", result.stderr)
                    for line in (
                        "scm> (3 (raised 3) none 7 (1 2))\n",
                        "scm> (6 ((raised 4) none 7 (1 2)) (if car None))\n",
                        "scm> 6\n",
                        "scm> ((1 2) (mine 5) ((1 2) (3)) 1)\n",
                    ):
                        self.assertIn(line, result.stdout, result.stderr)

    def test_process_exit_cleanup(self):
        for procedure, cleanup in [("exit", True), ("emergency-exit", False)]:
            with self.subTest(procedure=procedure):
                source = f"""(import (scheme process-context) (scheme write))
(dynamic-wind (lambda () #t)
              (lambda () ({procedure} 23))
              (lambda () (display "cleanup ran") (flush-output-port)))
"""
                result = subprocess.run(
                    [sys.executable, "-m", "ocotillo.repl"],
                    input=source,
                    text=True,
                    capture_output=True,
                )
                self.assertEqual(result.returncode, 23, result.stderr)
                self.assertEqual("cleanup ran" in result.stdout, cleanup)
