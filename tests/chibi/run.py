"""Run the pinned Chibi R7RS overlap through the Scheme compiler and SRFI-64."""

from __future__ import annotations

import argparse
import contextlib
import io
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
import warnings

import hissp.repl

from hissp_scheme.build import DEFAULT_BUILD_DIR, build_core_libraries
from hissp_scheme.reader import SchemeFragmentLissp, SchemeLissp

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "r7rs-tests.scm"

# Inclusive line ranges in the pinned source. Keep upstream code and comments intact.
OMIT = {
    (1, 42): "replace upstream imports and outer test group with the local adapter",
    (277, 329): "(scheme lazy)",
    (357, 393): "(scheme case-lambda)",
    (603, 621): "upstream block-commented examples",
    (1047, 1057): "(scheme complex)",
    (1228, 1228): "characters are one-character Python strings",
    (1322, 1322): "characters are one-character Python strings",
    (1339, 1344): "immutable strings",
    (1475, 1497): "immutable strings",
    (1789, 1805): "continuation re-entry after dynamic extent",
    (1959, 1974): "(scheme eval) and (scheme r5rs)",
    (2164, 2176): "write-simple and write-shared",
    (2465, 2465): "3e1 is a valid hexadecimal denominator",
    (2502, 2523): "(scheme process-context) and (scheme time)",
    (2537, 2537): "outer test group",
}

# Each expected failure covers one upstream example, including setup if needed.
# An unexpected success fails the suite so the marker can be removed.
GAPS = {}


def run(*, strict: bool = False) -> int:
    """Run each selected source range in order, preserving top-level bindings."""
    build_core_libraries(DEFAULT_BUILD_DIR)
    import srfi64

    text = SOURCE.read_text(encoding="utf-8")
    if (
        sha256(text.encode()).hexdigest()
        != "1d712e27d81f7a04c2efefb004d786db512c4855bc6028100990501564810be5"
    ):
        raise ValueError(
            "Review the Chibi line ranges before changing the upstream pin"
        )
    source = text.splitlines(keepends=True)
    env = hissp.repl.force_main().__dict__
    reader = SchemeLissp(env=env, evaluate=True, filename=str(HERE / "adapter.scm"))
    reader.compile((HERE / "adapter.scm").read_text(encoding="utf-8"))
    fragment = SchemeFragmentLissp(env=env, evaluate=False, filename=str(SOURCE))

    def check(start, end):
        output = io.StringIO()
        before = srfi64.testQzH_failQzH_count
        with contextlib.redirect_stdout(output):
            code = "".join(source[start - 1 : end]).expandtabs()
            for form in fragment.reads(code):
                python = fragment.compiler.compile([form])
                exec(
                    compile(
                        python, f"<Chibi L{start}-{end}, generated Python>", "exec"
                    ),
                    env,
                )
        if srfi64.testQzH_failQzH_count != before:
            raise AssertionError(output.getvalue())

    def case(start, end, reason=None):
        def example():
            with warnings.catch_warnings():
                if reason:
                    warnings.simplefilter("ignore", SyntaxWarning)
                check(start, end)

        test = unittest.FunctionTestCase(
            example, description=f"Chibi L{start}-{end} {reason or ''}"
        )
        return unittest.expectedFailure(test) if reason and not strict else test

    suite = unittest.TestSuite()
    boundaries = {
        **dict.fromkeys(OMIT),
        **{span: reason for reason, spans in GAPS.items() for span in spans},
    }
    cursor = 1
    for (start, end), reason in sorted(boundaries.items()):
        if start < cursor:
            raise ValueError(f"Overlapping Chibi selections at line {start}")
        if start > cursor:
            suite.addTest(case(cursor, start - 1))
        if reason:
            suite.addTest(case(start, end, reason))
        cursor = end + 1
    if cursor <= len(source):
        suite.addTest(case(cursor, len(source)))

    # Upstream checks file errors using a literal missing filename.
    with tempfile.TemporaryDirectory() as directory, contextlib.chdir(directory):
        result = unittest.TextTestRunner(verbosity=0).run(suite)
    print(f"Chibi: {srfi64.testQzH_passQzH_count} assertions passed")
    return int(not result.wasSuccessful())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--strict", action="store_true", help="report known differences as failures"
    )
    raise SystemExit(run(strict=parser.parse_args().strict))
