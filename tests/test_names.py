"""How Scheme names are spelled in Python (`ocotillo.names`)."""

import itertools
import keyword
import random
import unittest

from ocotillo import names


SPELLINGS = {
    "x": "x",
    "double_sided": "double_sided",
    "__file__": "__file__",
    "Entity": "Entity",
    "count-down": "count__down",
    "call-with-current-continuation": "call__with__current__continuation",
    "list->vector": "list_Zto_vector",
    "null?": "null_Zq_",
    "set-car!": "set__car_Zbang_",
    "string<=?": "string_Zle__Zq_",
    "call/cc": "call_Zslash_cc",
    "*": "_Zstar_",
    "-": "_Zminus_",
    "-x": "_Zminus_x",
    "x-": "x_Zminus_",
    "1+": "_Zx31__Zplus_",
    "a,b": "a_Zx2c_b",
    "": "_Zempty_",
    "if": "_Z_kw_if",
    "a.b": "a_Zdot_b",
    "...": "_Zdot__Zdot__Zdot_",
    # Written with a spelling in them.
    "count__down": "count_Zu__Zu_down",
    "null_Zq_": "null_Zu_Zq_Zu_",
    "a_-b": "a_Zu__Zminus_b",
    "_Z_kw_if": "_Zu_Z_Zu_kw_Zu_if",
}

# What spellings are made of, and what's around them.
PIECES = [
    "_", "__", "Z", "_Z", "-", "--", ".", "q", "u", "x", "2", "d", "?", "!", "a",
    "->", "<=", "_Zq_", "_Zu_", "_Zdot_", "_Zx2d_", "_Z_", "_Z_kw_", "if", "empty",
    "_Zempty_", "minus", "to", "x3f", " ", "\n", "\u00e9", "e\u0301", "\ufb01", "\u03bb",
    "\u00b2", "\u0661", "\U0001f600",
]


class SpellingTests(unittest.TestCase):
    def check(self, source, seen):
        text = names.munge_symbol(source)
        name = names.munge(source)
        self.assertTrue(name.isidentifier(), (source, name))
        self.assertFalse(keyword.iskeyword(name), (source, name))
        self.assertEqual(names.demunge_symbol(text), source)
        self.assertEqual(names.demunge(name), source)
        self.assertEqual(names.restore_keyword(name), text)
        if not keyword.iskeyword(text):
            self.assertFalse(name.startswith(names.PRIVATE), (source, name))
        # No two names have one spelling.
        self.assertEqual(seen.setdefault(name, source), source, name)

    def test_names_are_spelled_as_documented(self):
        for source, name in SPELLINGS.items():
            with self.subTest(source):
                self.assertEqual(names.munge(source), name)
                self.assertEqual(names.demunge(name), source)

    def test_a_python_name_is_itself(self):
        for name in ("x", "snake_case", "CamelCase", "_private", "__dunder__", "T_float", "x1"):
            self.assertEqual(names.munge(name), name)

    def test_every_short_name_reads_back_and_no_two_are_spelled_alike(self):
        seen = {}
        alphabet = ["_", "Z", "-", ".", "q", "u", "x", "3", "?"]
        for length in range(5):
            for characters in itertools.product(alphabet, repeat=length):
                self.check("".join(characters), seen)

    def test_names_made_of_spellings_read_back(self):
        seen = {}
        choose = random.Random(177)
        for _ in range(20000):
            self.check("".join(choose.choices(PIECES, k=choose.randint(0, 8))), seen)

    def test_the_words_are_words(self):
        for word in names._TEXTS:
            self.assertRegex(word, "^[a-z][a-z0-9]*$")
            # A word that starts with `x` and goes on in hexadecimal is a code point.
            self.assertNotRegex(word, "^x[0-9a-f]+$")


if __name__ == "__main__":
    unittest.main()
