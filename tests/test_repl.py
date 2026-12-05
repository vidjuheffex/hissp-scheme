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

    def test_process_exit_cleanup(self):
        for procedure, cleanup in [("exit", True), ("emergency-exit", False)]:
            with self.subTest(procedure=procedure):
                source = f"""(import (scheme process-context) (scheme write))
(dynamic-wind (lambda () #t)
              (lambda () ({procedure} 23))
              (lambda () (display "cleanup ran") (flush-output-port)))
"""
                result = subprocess.run(
                    [sys.executable, "-m", "hissp_scheme.repl"],
                    input=source,
                    text=True,
                    capture_output=True,
                )
                self.assertEqual(result.returncode, 23, result.stderr)
                self.assertEqual("cleanup ran" in result.stdout, cleanup)
