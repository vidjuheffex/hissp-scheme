"""The coroutine generators a browser has, on a Python that has threads.

`tests/switching_emulation.py` says how. It changes the runtime for the
whole process, so it has one of its own.
"""

import subprocess
import sys
import unittest
from pathlib import Path

EMULATION = Path(__file__).with_name("switching_emulation.py")


class SwitchingGeneratorTests(unittest.TestCase):
    def test_the_suites_pass_on_the_browser_s_backend(self):
        result = subprocess.run(
            [sys.executable, str(EMULATION)],
            capture_output=True,
            text=True,
            timeout=300,
        )
        output = result.stdout + result.stderr
        self.assertIn(" 0 failed,", output, output[-4000:])
        self.assertNotIn("FAIL", output, output[-4000:])
        self.assertEqual(result.returncode, 0, output[-4000:])


if __name__ == "__main__":
    unittest.main()
