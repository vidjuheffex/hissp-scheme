"""Run the Fetch and futures suites and enforce complete runtime and library coverage."""

import dis
import subprocess
import sys
import tempfile
import types
import unittest

import coverage

from hissp_scheme import test
from hissp_scheme.build import ensure_build_path


def _code_objects(code):
    yield code
    for constant in code.co_consts:
        if isinstance(constant, types.CodeType):
            yield from _code_objects(constant)


def check_compiled_library(path, data):
    """Check executable lines and conditional jumps inside compiled Scheme lambdas.

    Hissp emits a whole library as two Python expression statements. The
    ordinary statement report folds all the lambdas into those two lines.
    The trace retains individual line events inside the generated functions.
    """
    lines, branches = set(), set()
    for code in _code_objects(compile(path.read_text(), str(path), "exec")):
        # CPython 3.14 inserts a tracing marker on the fall-through edge.
        ops = [op for op in dis.get_instructions(code) if op.opname != "NOT_TAKEN"]
        locations = {op.offset: op.positions.lineno for op in ops}
        lines.update(
            op.positions.lineno
            for op in ops
            if op.opname != "RESUME" and op.positions.lineno
        )
        for op, following in zip(ops, ops[1:]):
            if "JUMP" in op.opname and "IF" in op.opname:
                start = op.positions.lineno
                branches.add((start, following.positions.lineno))
                branches.add((start, locations[op.argval]))
    missing_lines = lines.difference(data.lines(str(path)) or ())
    missing_branches = branches.difference(data.arcs(str(path)) or ())
    print(
        f"{path.stem}: {len(lines) - len(missing_lines)}/{len(lines)} executable lines, "
        f"{len(branches) - len(missing_branches)}/{len(branches)} branch outcomes"
    )
    if missing_lines or missing_branches:
        print(
            "Missing lines",
            sorted(missing_lines),
            "Missing branches",
            sorted(missing_branches),
        )
        return False
    return True


def main():
    with tempfile.TemporaryDirectory() as directory:
        # Transpilation evaluates forms at synthetic filenames. Import the built
        # libraries in this fresh interpreter so coverage can trace real files.
        subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys; from hissp_scheme.build import build_core_libraries; "
                "build_core_libraries(sys.argv[1])",
                directory,
            ],
            check=True,
        )
        build = ensure_build_path(directory)
        libraries = [build / "net_fetch.py", build / "concurrency_futures.py"]
        runtime_files = sorted(
            (test.PROJECT_ROOT / "hissp_scheme/runtime").glob("fetch*.py")
        )
        cov = coverage.Coverage(
            branch=True,
            timid=True,  # Record line transitions inside expressions on every supported CPython.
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
        percent = cov.report(
            morfs=[str(path) for path in runtime_files], show_missing=True
        )
        compiled = [check_compiled_library(path, cov.get_data()) for path in libraries]
        return int(bool(result) or not passed or percent != 100 or not all(compiled))


if __name__ == "__main__":
    raise SystemExit(main())
