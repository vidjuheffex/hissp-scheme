"""Export and canonical-binding checks for adopted box/division libraries."""

import unittest

from ocotillo import libraries


BOX_EXPORTS = frozenset({"box", "box?", "unbox", "set-box!"})
DIVISION_EXPORTS = frozenset(
    f"{family}{suffix}"
    for family in ("floor", "ceiling", "truncate", "round", "euclidean", "balanced")
    for suffix in ("/", "-quotient", "-remainder")
)


class SchemeBoxDivisionExportsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = libraries.load(("scheme", "base")).__scheme_exports__
        cls.box = libraries.load(("scheme", "box")).__scheme_exports__
        cls.division = libraries.load(("scheme", "division")).__scheme_exports__

    def test_exact_export_inventories(self):
        self.assertEqual(set(self.box), BOX_EXPORTS)
        self.assertEqual(set(self.division), DIVISION_EXPORTS)
        self.assertEqual(len(DIVISION_EXPORTS), 18)

    def test_floor_and_truncate_are_canonical_base_bindings(self):
        for name in (
            "floor/",
            "floor-quotient",
            "floor-remainder",
            "truncate/",
            "truncate-quotient",
            "truncate-remainder",
        ):
            with self.subTest(name=name):
                self.assertIs(self.division[name], self.base[name])

    def test_facades_do_not_export_unrelated_base_bindings(self):
        for facade in (self.box, self.division):
            for name in ("make-vector", "+", "list", "call/cc"):
                with self.subTest(name=name):
                    self.assertNotIn(name, facade)


if __name__ == "__main__":
    unittest.main()
