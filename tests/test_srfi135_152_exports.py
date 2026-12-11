"""Exact public inventories and separation from R7RS-small bindings."""

import unittest

from ocotillo import libraries


STRINGS = set("""
string-append string-every string-any string-tabulate string-unfold
string-unfold-right string-take string-drop string-take-right string-drop-right
string-pad string-pad-right string-trim string-trim-right string-trim-both
string-replace string-prefix-length string-suffix-length string-prefix? string-suffix?
string-index string-index-right string-skip string-skip-right string-contains
string-contains-right string-concatenate string-concatenate-reverse string-join
string-fold string-fold-right string-map string-count string-filter string-remove
string-replicate string-split string=? string<? string>? string<=? string>=?
string-ci=? string-ci<? string-ci>? string-ci<=? string-ci>=? string-take-while
string-take-while-right string-drop-while string-drop-while-right string-span
string-break string-segment reverse-list->string string-null?
""".split())
TEXTS = set("""
textual-every textual-any text-tabulate text-unfold text-unfold-right textual-take
textual-drop textual-take-right textual-drop-right textual-pad textual-pad-right
textual-trim textual-trim-right textual-trim-both textual-replace
textual-prefix-length textual-suffix-length textual-prefix? textual-suffix?
textual-index textual-index-right textual-skip textual-skip-right textual-contains
textual-contains-right textual-concatenate textual-concatenate-reverse textual-join
textual-fold textual-fold-right textual-map textual-count textual-filter
textual-remove textual-replicate textual-split textual=? textual<? textual>?
textual<=? textual>=? textual-ci=? textual-ci<? textual-ci>? textual-ci<=?
textual-ci>=? reverse-list->text textual-append textual-for-each textual-map-index
textual-for-each-index text? textual? textual-null? make-text text textual->text
textual->string textual->vector textual->list string->text vector->text list->text
text-length textual-length text-ref textual-ref subtext subtextual textual-copy
textual->utf8 utf8->text textual->utf16 utf16->text textual->utf16be utf16be->text
textual->utf16le utf16le->text textual-upcase textual-downcase textual-foldcase
textual-titlecase
""".split())


class TextLibraryExportsTests(unittest.TestCase):
    def test_string_bindings(self):
        srfi = libraries.load(("srfi", 152)).__scheme_exports__
        base = libraries.load(("scheme", "base")).__scheme_exports__
        char = libraries.load(("scheme", "char")).__scheme_exports__
        self.assertEqual(set(srfi), STRINGS)
        self.assertIs(srfi["string-append"], base["string-append"])
        self.assertIsNot(srfi["string-map"], base["string-map"])
        self.assertIsNot(srfi["string=?"], base["string=?"])
        self.assertIsNot(srfi["string-ci=?"], char["string-ci=?"])
        self.assertTrue(srfi["string=?"]())
        with self.assertRaises(TypeError):
            base["string=?"]()

    def test_text_facades(self):
        canonical = libraries.load(("srfi", 135)).__scheme_exports__
        self.assertEqual(set(canonical), TEXTS)
        for name in (("scheme", "text"), ("srfi", 135, "texts")):
            exports = libraries.load(name).__scheme_exports__
            self.assertEqual(set(exports), TEXTS)
            for key in TEXTS:
                with self.subTest(library=name, binding=key):
                    self.assertIs(exports[key], canonical[key])


if __name__ == "__main__":
    unittest.main()
