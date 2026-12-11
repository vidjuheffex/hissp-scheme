"""Exact export and canonical-binding checks for SRFI-160 scheme facades."""

import unittest

from ocotillo import libraries


TYPES = (
    "s8",
    "u8",
    "s16",
    "u16",
    "s32",
    "u32",
    "s64",
    "u64",
    "f32",
    "f64",
    "c64",
    "c128",
)


def basic_exports(tag):
    vector = f"{tag}vector"
    return {
        f"{tag}?",
        f"{vector}?",
        f"make-{vector}",
        vector,
        f"{vector}-length",
        f"{vector}-ref",
        f"{vector}-set!",
        f"{vector}->list",
        f"list->{vector}",
    }


TYPED_SUFFIXES = """
unfold unfold-right copy reverse-copy append concatenate append-subvectors
empty? take take-right drop drop-right segment fold fold-right map map! for-each
count cumulate take-while take-while-right drop-while drop-while-right index
index-right skip skip-right any every partition filter remove swap! fill! reverse!
copy! reverse-copy! unfold! unfold-right!
""".split()


def typed_exports(tag):
    vector = f"{tag}vector"
    return (
        basic_exports(tag)
        | {f"{vector}-{suffix}" for suffix in TYPED_SUFFIXES}
        | {
            f"{vector}=",
            f"reverse-{vector}->list",
            f"reverse-list->{vector}",
            f"{vector}->vector",
            f"vector->{vector}",
            f"make-{vector}-generator",
            f"{vector}-comparator",
            f"write-{vector}",
        }
    )


class SchemeVectorExportsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srfi_base = libraries.load(("srfi", 160, "base"))
        cls.scheme_base = libraries.load(("scheme", "vector", "base"))
        cls.srfis = {tag: libraries.load(("srfi", 160, tag)) for tag in TYPES}
        cls.facades = {tag: libraries.load(("scheme", "vector", tag)) for tag in TYPES}

    def test_exact_base_export_inventory(self):
        expected = set().union(*(basic_exports(tag) for tag in TYPES))
        self.assertEqual(set(self.srfi_base.__scheme_exports__), expected)
        self.assertEqual(set(self.scheme_base.__scheme_exports__), expected)
        self.assertEqual(len(expected), 108)

    def test_exact_typed_export_inventories(self):
        for tag in TYPES:
            expected = typed_exports(tag)
            with self.subTest(tag=tag):
                self.assertEqual(set(self.srfis[tag].__scheme_exports__), expected)
                self.assertEqual(set(self.facades[tag].__scheme_exports__), expected)

    def test_every_export_is_the_canonical_srfi_binding(self):
        for name in self.scheme_base.__scheme_exports__:
            with self.subTest(library="base", name=name):
                self.assertIs(
                    self.srfi_base.__scheme_exports__[name],
                    self.scheme_base.__scheme_exports__[name],
                )
        for tag in TYPES:
            for name in self.facades[tag].__scheme_exports__:
                with self.subTest(tag=tag, name=name):
                    self.assertIs(
                        self.srfis[tag].__scheme_exports__[name],
                        self.facades[tag].__scheme_exports__[name],
                    )

    def test_ordinary_vector_is_separate_and_no_unrelated_exports(self):
        ordinary = libraries.load(("scheme", "vector")).__scheme_exports__
        self.assertIn("vector", ordinary)
        self.assertNotIn("u8vector", ordinary)
        for library in (self.scheme_base, *self.facades.values()):
            for name in ("make-vector", "vector", "string-append", "display", "+"):
                with self.subTest(library=library.__name__, name=name):
                    self.assertNotIn(name, library.__scheme_exports__)


if __name__ == "__main__":
    unittest.main()
