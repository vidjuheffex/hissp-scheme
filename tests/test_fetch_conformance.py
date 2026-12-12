"""Run the standalone Scheme conformance program in normal CI."""

from pathlib import Path
import subprocess
import sys
import unittest

from fetch_fixture import fetch_server


class PortableFetchTests(unittest.TestCase):
    def test_portable_program(self):
        program = Path(__file__).with_name("fetch_conformance.scm")
        with fetch_server() as (origin, release_body, _):
            release_body()
            result = subprocess.run(
                [sys.executable, "-m", "ocotillo", str(program), origin],
                capture_output=True, text=True, timeout=45,
            )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Portable Fetch checks passed:", result.stdout)
        print(result.stdout.strip())
