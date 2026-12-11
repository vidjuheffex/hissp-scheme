"""Exact API and canonical-binding checks for `(scheme bitwise)`."""

import unittest

from ocotillo import libraries


SRFI151_EXPORTS = frozenset(
    """
    bitwise-not bitwise-and bitwise-ior bitwise-xor bitwise-eqv
    bitwise-nand bitwise-nor bitwise-andc1 bitwise-andc2 bitwise-orc1
    bitwise-orc2 arithmetic-shift bit-count integer-length bitwise-if
    bit-set? copy-bit bit-swap any-bit-set? every-bit-set? first-set-bit
    bit-field bit-field-any? bit-field-every? bit-field-clear bit-field-set
    bit-field-replace bit-field-replace-same bit-field-rotate bit-field-reverse
    bits->list bits->vector list->bits vector->bits bits
    bitwise-fold bitwise-for-each bitwise-unfold make-bitwise-generator
    """.split()
)


class SchemeBitwiseExportsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srfi151 = libraries.load(("srfi", 151))
        cls.scheme_bitwise = libraries.load(("scheme", "bitwise"))

    def test_exact_export_inventory(self):
        self.assertEqual(set(self.srfi151.__scheme_exports__), SRFI151_EXPORTS)
        self.assertEqual(set(self.scheme_bitwise.__scheme_exports__), SRFI151_EXPORTS)
        self.assertEqual(len(SRFI151_EXPORTS), 39)

    def test_every_export_is_the_canonical_srfi_binding(self):
        for name in SRFI151_EXPORTS:
            with self.subTest(name=name):
                self.assertIs(
                    self.srfi151.__scheme_exports__[name],
                    self.scheme_bitwise.__scheme_exports__[name],
                )

    def test_no_unrelated_base_exports_leak(self):
        base = libraries.load(("scheme", "base"))
        for name in set(base.__scheme_exports__) - SRFI151_EXPORTS:
            with self.subTest(name=name):
                self.assertNotIn(name, self.scheme_bitwise.__scheme_exports__)
        for name in (
            "make-vector",
            "vector",
            "string-append",
            "display",
            "+",
            "call/cc",
        ):
            with self.subTest(name=name):
                self.assertNotIn(name, self.scheme_bitwise.__scheme_exports__)


if __name__ == "__main__":
    unittest.main()
