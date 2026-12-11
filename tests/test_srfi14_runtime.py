"""Compare the interval implementation against Python sets on small domains."""

import random
import unittest

from ocotillo.runtime import srfi14_runtime as rt
from ocotillo.runtime.text import Character


class IntervalTests(unittest.TestCase):
    def test_randomized_algebra(self):
        rng = random.Random(14)
        universe = list(range(96, 128)) + list(range(0x1F600, 0x1F620))
        for _ in range(250):
            left, right = (set(rng.sample(universe, rng.randrange(len(universe) + 1)))
                           for _ in range(2))
            a, b = (rt.char_set(*(Character(chr(n)) for n in s)) for s in (left, right))
            for operation, expected in (
                (rt.char_set_union, left | right),
                (rt.char_set_intersection, left & right),
                (rt.char_set_difference, left - right),
                (rt.char_set_xor, left ^ right),
            ):
                result = operation(a, b)
                self.assertEqual(set(rt._codes(result)), expected)
                bounds = result.boundaries
                self.assertEqual(len(bounds) % 2, 0)
                self.assertTrue(all(x < y for x, y in zip(bounds, bounds[1:])))
            self.assertEqual(rt.char_set_le(a, b), left <= right)
            self.assertEqual(rt.char_set_eq(a, b), left == right)

    def test_full_and_complement_remain_compact(self):
        self.assertEqual(rt.FULL.boundaries, (0, 0xD800, 0xE000, 0x110000))
        for code in (0, 65, 0xD7FF, 0xE000, 0x10FFFF):
            cs = rt.char_set(Character(chr(code)))
            complement = rt.char_set_complement(cs)
            self.assertEqual(rt.char_set_size(complement), 1112063)
            self.assertFalse(rt.char_set_contains_q(complement, Character(chr(code))))
            self.assertLessEqual(len(complement.boundaries), 6)


if __name__ == "__main__":
    unittest.main()
