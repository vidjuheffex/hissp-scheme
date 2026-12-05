"""Regression tests for interactive Scheme input."""

import subprocess
import sys
import unittest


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
            [sys.executable, "-m", "hissp_scheme.repl", "--no-base"],
            input=source,
            text=True,
            capture_output=True,
            check=True,
        )
        self.assertNotIn("Error", result.stderr)
        self.assertIn("scm> 40\n", result.stdout)
