"""Run the Fetch and futures suites and enforce complete runtime and library coverage."""

import subprocess
import sys
import tempfile
import unittest

import coverage

from ocotillo import libraries, test


def main():
    with tempfile.TemporaryDirectory() as directory:
        # A library that is compiled runs its forms at synthetic filenames.
        # Compile them in another process, so that this one runs the files
        # in the cache, which coverage can trace.
        build = libraries.configure(build_dir=directory).build_dir
        subprocess.run(
            [sys.executable, "-c", "import ocotillo, net_fetch, concurrency_futures"],
            check=True,
        )
        compiled = [build / "net_fetch.py", build / "concurrency_futures.py"]
        runtime_files = sorted(
            (test.PROJECT_ROOT / "ocotillo/runtime").glob("fetch*.py")
        )
        cov = coverage.Coverage(
            branch=True,
            config_file=False,
            data_file=None,
            include=[str(path) for path in compiled + runtime_files],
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
            morfs=[str(path) for path in compiled + runtime_files], show_missing=True
        )
        return int(bool(result) or not passed or percent != 100)


if __name__ == "__main__":
    raise SystemExit(main())
