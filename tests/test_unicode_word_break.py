"""Default word breaks and title-casing edge cases."""

import unittest

from ocotillo.runtime.unicode_word_break import titlecase, word_boundaries


class UnicodeWordBreakTests(unittest.TestCase):
    def test_word_breaks(self):
        for text, expected in (
            ("", [0]),
            ("a'b", [0, 3]),
            ("a\u0301b", [0, 3]),
            ("\r\n", [0, 2]),
            ("\r\u0301a", [0, 1, 2, 3]),
            ("1,234.5", [0, 7]),
            ("abc_123", [0, 7]),
            ("🇺🇸🇨🇦🇲", [0, 2, 4, 5]),
            ("👩\u200d🚀", [0, 3]),
        ):
            with self.subTest(text=text):
                self.assertEqual(list(word_boundaries(text)), expected)

    def test_full_titlecase(self):
        for source, expected in (
            ("THEY'RE HERE", "They're Here"),
            ("e\u0301LAN", "E\u0301lan"),
            ("123ABC", "123Abc"),
            ("foo_BAR", "Foo_bar"),
            ("ßETA", "Sseta"),
            ("ΞΑΟΣ", "Ξαος"),
            ("İSTANBUL", "İstanbul"),
        ):
            with self.subTest(source=source):
                self.assertEqual(titlecase(source), expected)


if __name__ == "__main__":
    unittest.main()
