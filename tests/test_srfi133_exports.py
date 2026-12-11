"""Independent SRFI-133 inventories, binding identity and isolated imports.

Original local tests based on the final spec (errata through 2024-01-26),
not an imported upstream harness or a claim to have run the upstream suite.
"""

import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import types
import unittest

from ocotillo import libraries
from ocotillo.lang.module import Session
from ocotillo.lang.read import read_source
from ocotillo.runtime import eval_runtime, pairs, string_runtime
from ocotillo.runtime.control_runtime import values
from ocotillo.runtime.symbols import string_to_symbol


# Full procedure index, independently stated rather than derived from the .sld.
EXPORTS = frozenset(
    """
make-vector vector vector-unfold vector-unfold-right vector-copy
vector-reverse-copy vector-append vector-concatenate vector-append-subvectors
vector? vector-empty? vector= vector-ref vector-length vector-fold
vector-fold-right vector-map vector-map! vector-for-each vector-count
vector-cumulate vector-index vector-index-right vector-skip vector-skip-right
vector-binary-search vector-any vector-every vector-partition vector-set!
vector-swap! vector-fill! vector-reverse! vector-copy! vector-reverse-copy!
vector-unfold! vector-unfold-right! vector->list reverse-vector->list
list->vector reverse-list->vector vector->string string->vector
""".split()
)
BASE_SHARED = frozenset(
    """
make-vector vector vector-copy vector-append vector? vector-ref vector-length
vector-map vector-for-each vector-set! vector-fill! vector-copy!
vector->list list->vector vector->string string->vector
""".split()
)


class Srfi133ExportsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = libraries.load(("srfi", 133)).__scheme_exports__
        cls.facade = libraries.load(("scheme", "vector")).__scheme_exports__
        cls.base = libraries.load(("scheme", "base")).__scheme_exports__

    def test_exact_inventories_and_every_identity(self):
        self.assertEqual(len(EXPORTS), 43)
        self.assertEqual(set(self.source), EXPORTS)
        self.assertEqual(set(self.facade), EXPORTS)
        self.assertEqual(EXPORTS & self.base.keys(), BASE_SHARED)
        for name in EXPORTS:
            with self.subTest(name=name):
                self.assertIs(self.source[name], self.facade[name])
        for name in BASE_SHARED:
            with self.subTest(base=name):
                self.assertIs(self.source[name], self.base[name])
        self.assertIs(self.source["vector-ref"], pairs.vector_ref)
        self.assertIs(self.source["vector-set!"], pairs.vector_set_bang)
        self.assertIs(self.source["vector->string"], string_runtime.vector_to_string)
        self.assertIs(self.source["string->vector"], string_runtime.string_to_vector)

    def test_isolated_imports_and_modifiers(self):
        for library in ("(srfi 133)", "(scheme vector)"):
            cases = (
                (
                    library,
                    "vector-fold",
                    self.source["vector-fold"],
                    ("+", "lambda", "u8vector"),
                ),
                (
                    f"(only {library} vector-ref)",
                    "vector-ref",
                    pairs.vector_ref,
                    ("vector", "vector-set!"),
                ),
                (
                    f"(prefix (only {library} vector) v:)",
                    "v:vector",
                    pairs.scheme_vector,
                    ("vector",),
                ),
                (
                    f"(rename (only {library} vector) (vector make))",
                    "make",
                    pairs.scheme_vector,
                    ("vector",),
                ),
                (
                    f"(except {library} vector)",
                    "vector-fold",
                    self.source["vector-fold"],
                    ("vector",),
                ),
            )
            for spec_text, name, expected, absent in cases:
                with self.subTest(library=library, spec=spec_text):
                    (spec,) = read_source(spec_text)
                    env = eval_runtime.environment(spec)
                    self.assertIs(
                        eval_runtime.eval(string_to_symbol(name), env), expected
                    )
                    for missing in absent:
                        with self.assertRaises(NameError):
                            eval_runtime.eval(string_to_symbol(missing), env)

    def test_unfold_all_seed_counts_in_both_mutating_directions(self):
        for name in ("vector-unfold!", "vector-unfold-right!"):
            for count in (0, 1, 2):
                seen = []

                def step(index, *seeds):
                    seen.append((index, seeds))
                    return values(index, *(seed + 1 for seed in seeds))

                target = ["edge"] * 6
                self.source[name](step, target, 2, 5, *range(count))
                self.assertEqual(target, ["edge", "edge", 2, 3, 4, "edge"])
                order = [2, 3, 4] if name == "vector-unfold!" else [4, 3, 2]
                self.assertEqual([index for index, _ in seen], order)
                self.assertEqual(
                    [seeds for _, seeds in seen],
                    [tuple(seed + i for seed in range(count)) for i in range(3)],
                )
                self.source[name](step, target, 6, 6, *range(count))
                self.assertEqual(len(seen), 3)
        for name in ("vector-unfold", "vector-unfold-right"):
            for count in (0, 1, 2):
                with self.subTest(name=name, count=count):

                    def step(index, *seeds):
                        return values(index, *(seed + 1 for seed in seeds))

                    self.assertEqual(
                        self.source[name](step, 3, *range(count)), [0, 1, 2]
                    )
                    self.assertEqual(self.source[name](step, 0, *range(count)), [])
                    with self.assertRaises(ValueError):
                        self.source[name](lambda *args: values(), 1, *range(count))
                    with self.assertRaises(ValueError):
                        self.source[name](
                            lambda *args: values(1, 2, 3, 4), 1, *range(count)
                        )

    def test_scheme_truth_and_short_circuit_order(self):
        for truth in (0, "", (), [], None):
            with self.subTest(truth=truth):
                self.assertIs(self.source["vector-any"](lambda x: truth, [1]), truth)
                self.assertIs(
                    self.source["vector-every"](lambda x: truth, [1, 2]), truth
                )
                self.assertEqual(
                    self.source["vector-count"](lambda x: truth, [1, 2]), 2
                )
                self.assertEqual(self.source["vector-index"](lambda x: truth, [1]), 0)
                self.assertIs(self.source["vector-skip"](lambda x: truth, [1]), False)
                self.assertIs(
                    self.source["vector="](lambda a, b: truth, [1], [2]), True
                )
        for name, answers, expected, visits in (
            ("vector-any", [False, 0, 3], 0, [0, 1]),
            ("vector-every", [0, False, 3], False, [0, 1]),
            ("vector-index-right", [0, False, False], 0, [2, 1, 0]),
            ("vector-skip-right", [0, False, 0], 1, [2, 1]),
        ):
            seen = []

            def predicate(index):
                seen.append(index)
                return answers[index]

            self.assertEqual(self.source[name](predicate, [0, 1, 2]), expected)
            self.assertEqual(seen, visits)
        v = [float("nan")]
        self.assertIs(self.source["vector="](lambda a, b: a == b, v, v), False)

    def test_shallow_results_and_partition_identity(self):
        a, b, c = object(), object(), object()
        original = [a, b, c]
        for name, args, order in (
            ("vector-copy", (original,), [a, b, c]),
            ("vector-reverse-copy", (original,), [c, b, a]),
            ("vector-append", (original,), [a, b, c]),
            ("vector-concatenate", (pairs.scheme_list(original),), [a, b, c]),
            ("vector-append-subvectors", (original, 0, 3), [a, b, c]),
            ("reverse-list->vector", (pairs.scheme_list(a, b, c),), [c, b, a]),
        ):
            result = self.source[name](*args)
            self.assertIsNot(result, original)
            for x, y in zip(result, order, strict=True):
                self.assertIs(x, y)
        result, count = self.source["vector-partition"](
            lambda x: x is not b, original
        ).items
        self.assertEqual(count, 2)
        self.assertIsNot(result, original)
        for x, y in zip(result, [a, c, b], strict=True):
            self.assertIs(x, y)
        self.assertEqual(original, [a, b, c])

    def test_range_errors_are_checked_before_copy_mutation(self):
        for name in ("vector-copy!", "vector-reverse-copy!"):
            for at, start, end in (
                (1, 0, 3),
                (-1, 0, 1),
                (0, -1, 1),
                (0, 2, 1),
                (0, 0, 4),
                (True, 0, 1),
            ):
                target = ["x"] * 3
                with self.subTest(name=name, bounds=(at, start, end)):
                    with self.assertRaises(IndexError):
                        self.source[name](target, at, [0, 1, 2], start, end)
                    self.assertEqual(target, ["x"] * 3)
            target = [0, 1, 2]
            self.source[name](target, 3, target, 3, 3)
            self.assertEqual(target, [0, 1, 2])
        for name in ("vector-reverse-copy", "reverse-vector->list", "vector-reverse!"):
            for bounds in ((-1, 2), (2, 1), (0, 4), (False, 2)):
                with self.assertRaises(IndexError):
                    self.source[name]([0, 1, 2], *bounds)
        for name in ("vector-unfold", "vector-unfold-right"):
            for length in (-1, True, 1.5):
                with self.assertRaises(ValueError):
                    self.source[name](lambda i: i, length)
        for name in ("vector-index-right", "vector-skip-right"):
            with self.assertRaises(ValueError):
                self.source[name](lambda *args: True, [1], [1, 2])
        for name in ("vector-fold", "vector-count", "vector-any", "vector-every"):
            with self.assertRaises(TypeError):
                args = (
                    (lambda *args: True, 0)
                    if name == "vector-fold"
                    else (lambda *args: True,)
                )
                self.source[name](*args)
        with self.assertRaises(TypeError):
            self.source["vector-concatenate"]([[1], [2]])  # vector is not a Pair list
        with self.assertRaises(TypeError):
            self.source["reverse-list->vector"](pairs.Pair(1, 2))
        with self.assertRaises(TypeError):
            self.source["vector-append-subvectors"]([1], 0)

    def test_evaluated_and_emitted_library_keep_binding_origins(self):
        text = """(define-library (test-vector133)
          (export vector-ref vector-fold)
          (import (scheme vector)))"""
        module = types.ModuleType("test_vector133")
        session = Session(module.__dict__)
        emitted = session.run(text)
        fresh = types.ModuleType("test_vector133_emitted")
        exec(compile(emitted, "<vector133 emitted>", "exec"), fresh.__dict__)
        for result in (module, fresh):
            for name in ("vector-ref", "vector-fold"):
                self.assertIs(result.__scheme_exports__[name], self.source[name])

    def test_fresh_process_cached_loading(self):
        code = """
import sys
from ocotillo import libraries
if sys.argv[1] == 'cached':
    def reject_compile(*args):
        raise AssertionError('second process must load cached libraries')
    libraries._compile = reject_compile
source = libraries.load(('srfi', 133)).__scheme_exports__
facade = libraries.load(('scheme', 'vector')).__scheme_exports__
base = libraries.load(('scheme', 'base')).__scheme_exports__
assert source.keys() == facade.keys()
assert all(source[k] is facade[k] for k in source)
assert facade['vector-ref'] is base['vector-ref']
assert facade['vector-fold'](lambda a, b: a + b, 0, [1, 2, 3]) == 6
print('ok')
"""
        with TemporaryDirectory() as directory:
            env = {
                key: val
                for key, val in os.environ.items()
                if not key.startswith("OCOTILLO_")
                and key not in ("AKKU_ENV", "R7RS_PATH", "XDG_CACHE_HOME")
            }
            env["HOME"] = env["LOCALAPPDATA"] = directory
            root = Path(__file__).resolve().parents[1]
            for mode in ("compile", "cached"):
                completed = subprocess.run(
                    [sys.executable, "-c", code, mode],
                    cwd=root,
                    env=env,
                    text=True,
                    capture_output=True,
                )
                self.assertEqual(completed.returncode, 0, completed.stderr)
                self.assertEqual(completed.stdout.strip(), "ok")


if __name__ == "__main__":
    unittest.main()
