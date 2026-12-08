"""SRFI 27 random sources backed by Python's Mersenne Twister."""

from fractions import Fraction
from random import Random

from ocotillo.runtime.pairs import vector_q

from ocotillo.runtime.base_runtime import integer_q


class RandomSource:
    """Own the stream shared by every generator derived from a Scheme source."""

    __slots__ = ("generator",)

    def __init__(self):
        # SRFI 27 requires new sources to start in the same state.
        self.generator = Random(0)


def random_source_q(value):
    return isinstance(value, RandomSource)


def _generator(source):
    if not random_source_q(source):
        raise TypeError("expected a SRFI 27 random source")
    return source.generator


def random_source_state_ref(source):
    """Return a Scheme vector that can be written, read, and restored."""
    _, state, _ = _generator(source).getstate()
    return list(state)


def random_source_state_set(source, state):
    generator = _generator(source)
    if not vector_q(state):
        raise ValueError("invalid SRFI 27 Mersenne Twister state vector")
    # Copy the caller's mutable vector before validating and restoring it.
    state = tuple(state)
    if len(state) != 625:
        raise ValueError("invalid SRFI 27 Mersenne Twister state length")
    words = state[:-1]
    index = state[-1]
    if (
        type(index) is not int
        or not 0 <= index <= 624
        or any(type(word) is not int or not 0 <= word < 2**32 for word in words)
        or not any(words)
    ):
        raise ValueError("invalid SRFI 27 Mersenne Twister state")
    generator.setstate((Random.VERSION, state, None))


def random_source_randomize(source):
    _generator(source).seed()


def _integer(value):
    if not integer_q(value):
        raise TypeError("expected an integer for SRFI 27")
    return int(value)


def random_source_pseudo_randomize(source, i, j):
    i, j = _integer(i), _integer(j)
    if i < 0 or j < 0:
        raise ValueError("random stream indices must be non-negative")
    # Cantor pairing gives each ordered pair a distinct, reproducible seed.
    diagonal = i + j
    _generator(source).seed(diagonal * (diagonal + 1) // 2 + j)


def random_source_make_integers(source):
    generator = _generator(source)

    def draw(bound):
        bound = _integer(bound)
        if bound <= 0:
            raise ValueError("random-integer requires a positive bound")
        return generator.randrange(bound)

    return draw


def random_source_make_reals(source, unit=2**-53):
    generator = _generator(source)
    if not isinstance(unit, (float, Fraction)) or not 0 < unit < 1:
        raise ValueError("random-source-make-reals requires a unit between 0 and 1")
    if isinstance(unit, float) and unit >= 2**-53:

        def draw_float():
            result = generator.random()
            while result == 0.0:
                result = generator.random()
            return result

        return draw_float

    # An exact denominator avoids overflow even for subnormal or rational units.
    numerator, denominator = unit.as_integer_ratio()
    steps = max(2**53, (denominator + numerator - 1) // numerator)
    if isinstance(unit, Fraction):
        return lambda: Fraction(generator.randrange(1, steps), steps)

    def draw_fine_float():
        # Rounding a fine grid to binary64 can turn its last point into 1.
        while True:
            result = generator.randrange(1, steps) / steps
            if 0.0 < result < 1.0:
                return result

    return draw_fine_float
