"""Check SRFI 48 does not change the basic formatting interface."""

import unittest

from ocotillo import libraries


class FormatExportsTests(unittest.TestCase):
    def test_export_inventory(self):
        basic = libraries.load(("srfi", 28)).__scheme_exports__
        extended = libraries.load(("srfi", 48)).__scheme_exports__
        self.assertEqual(set(basic), {"format"})
        self.assertEqual(set(extended), {"format"})
        self.assertIsNot(basic["format"], extended["format"])


if __name__ == "__main__":
    unittest.main()
