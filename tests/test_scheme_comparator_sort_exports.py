"""Exact API and canonical-binding checks for standard comparator/sort facades."""

import unittest

from ocotillo import libraries


COMPARATOR_PROCEDURE_EXPORTS = frozenset(
    """
    comparator? comparator-ordered? comparator-hashable? make-comparator
    make-pair-comparator make-list-comparator make-vector-comparator
    make-eq-comparator make-eqv-comparator make-equal-comparator
    boolean-hash char-hash char-ci-hash string-hash string-ci-hash symbol-hash
    number-hash make-default-comparator default-hash comparator-register-default!
    comparator-type-test-predicate comparator-equality-predicate
    comparator-ordering-predicate comparator-hash-function comparator-test-type
    comparator-check-type comparator-hash =? <? >? <=? >=?
    """.split()
)

SORT_EXPORTS = frozenset(
    """
    list-sorted? vector-sorted? list-sort list-stable-sort list-sort!
    list-stable-sort! vector-sort vector-stable-sort vector-sort!
    vector-stable-sort! list-merge list-merge! vector-merge vector-merge!
    list-delete-neighbor-dups list-delete-neighbor-dups!
    vector-delete-neighbor-dups vector-delete-neighbor-dups!
    vector-find-median vector-find-median! vector-select! vector-separate!
    """.split()
)


class SchemeComparatorSortExportsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srfi128 = libraries.load(("srfi", 128))
        cls.scheme_comparator = libraries.load(("scheme", "comparator"))
        cls.srfi132 = libraries.load(("srfi", 132))
        cls.scheme_sort = libraries.load(("scheme", "sort"))

    def test_exact_effective_procedure_exports(self):
        self.assertEqual(
            set(self.srfi128.__scheme_exports__), COMPARATOR_PROCEDURE_EXPORTS
        )
        self.assertEqual(
            set(self.scheme_comparator.__scheme_exports__), COMPARATOR_PROCEDURE_EXPORTS
        )
        self.assertEqual(len(COMPARATOR_PROCEDURE_EXPORTS), 32)
        self.assertEqual(set(self.srfi132.__scheme_exports__), SORT_EXPORTS)
        self.assertEqual(set(self.scheme_sort.__scheme_exports__), SORT_EXPORTS)
        self.assertEqual(len(SORT_EXPORTS), 22)

    def test_every_procedure_export_is_the_canonical_binding(self):
        for srfi, facade in (
            (self.srfi128, self.scheme_comparator),
            (self.srfi132, self.scheme_sort),
        ):
            for name in srfi.__scheme_exports__:
                with self.subTest(library=facade.__name__, name=name):
                    self.assertIs(
                        srfi.__scheme_exports__[name], facade.__scheme_exports__[name]
                    )

    def test_facades_do_not_export_unrelated_base_bindings(self):
        for facade in (self.scheme_comparator, self.scheme_sort):
            for name in ("make-vector", "display", "string-append", "+", "call/cc"):
                with self.subTest(library=facade.__name__, name=name):
                    self.assertNotIn(name, facade.__scheme_exports__)


if __name__ == "__main__":
    unittest.main()
