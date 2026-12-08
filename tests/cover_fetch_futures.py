"""Run the Fetch and futures suites and enforce complete runtime and library coverage."""

import subprocess
import sys
import tempfile
import unittest

import coverage

from ocotillo import test
from ocotillo.build import ensure_build_path


def main():
    with tempfile.TemporaryDirectory() as directory:
        # Transpilation evaluates forms at synthetic filenames. Import the built
        # libraries in this fresh interpreter so coverage can trace real files.
        subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys; from ocotillo.build import build_core_libraries; "
                "build_core_libraries(sys.argv[1])",
                directory,
            ],
            check=True,
        )
        build = ensure_build_path(directory)
        libraries = [build / "net_fetch.py", build / "concurrency_futures.py"]
        runtime_files = sorted(
            (test.PROJECT_ROOT / "ocotillo/runtime").glob("fetch*.py")
        )
        cov = coverage.Coverage(
            branch=True,
            config_file=False,
            data_file=None,
            include=[str(path) for path in libraries + runtime_files],
        )
        with cov.collect():
            result = test.run_suites(
                [
                    test.TEST_DIR / "test_futures.scm",
                    test.TEST_DIR / "test_net_fetch.scm",
                ]
            )
            boundary = unittest.defaultTestLoader.discover(
                str(test.TEST_DIR), "test_fetch_transport.py"
            )
            passed = unittest.TextTestRunner().run(boundary).wasSuccessful()
        # A compiled library is Python statements, a line for each Scheme
        # branch, so the report covers it the way it covers the runtime.
        percent = cov.report(
            morfs=[str(path) for path in libraries + runtime_files], show_missing=True
        )
        return int(bool(result) or not passed or percent != 100)


if __name__ == "__main__":
    raise SystemExit(main())
