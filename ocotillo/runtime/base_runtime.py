"""Runtime support for `(scheme base)`: equivalence, numbers, and lists.

Numbers use Python's types: `int` and `fractions.Fraction` are exact,
`float` and `complex` are inexact. Exact results that are whole numbers are
always normalized to `int`. Python's `bool` is a subclass of `int`, but it is
not a Scheme number.

Arithmetic stays generic over Python's operators, so `(+ "a" "b")` still
concatenates, which library code relies on for strings and tuples.
"""

from __future__ import annotations

import cmath
import math
from fractions import Fraction

from ocotillo.runtime.pairs import Pair, py_to_list

from ocotillo.runtime import control_runtime
from ocotillo.runtime.arithmetic import mul
from ocotillo.runtime.exact_complex import ExactComplex
from ocotillo.runtime.printer import write_string
from ocotillo.runtime.numeric_syntax import _normalize
from ocotillo.runtime.symbols import Symbol
from ocotillo.runtime.text import Character, MutableString, string_q

_EXACT_TYPES = (int, Fraction)
_NUMBER_TYPES = (int, Fraction, float, complex, ExactComplex)
_EXACT_NUMBERS = (*_EXACT_TYPES, ExactComplex)


# Equivalence


def number_q(value):
    return isinstance(value, _NUMBER_TYPES) and value.__class__ is not bool


def exact_q(value):
    _check_number(value, "exact?")
    return isinstance(value, _EXACT_NUMBERS)


def eq_q(first, second):
    if first is second:
        return True
    # Small integers and characters are immediate values in most Schemes.
    if first.__class__ is second.__class__ and first.__class__ in (int, str, Character):
        return first == second
    return False


def eqv_q(first, second):
    if first is second:
        return True
    first_type = first.__class__
    second_type = second.__class__
    if first_type is bool or second_type is bool:
        return False
    if isinstance(first, _NUMBER_TYPES) and isinstance(second, _NUMBER_TYPES):
        return (
            isinstance(first, _EXACT_NUMBERS) == isinstance(second, _EXACT_NUMBERS)
            and first == second
        )
    if first_type is second_type and first_type in (str, Character):
        return first == second
    return False


class _Deep(Exception):
    """`_equal_trees` went a long way into its arguments, as it would around a cycle."""


# How many lists and vectors inside one another `_equal_trees` follows.
_EQUAL_DEPTH = 100


def equal_q(first, second):
    """R7RS `equal?`, which returns for circular arguments too.

    Lists and vectors are compared as trees first, which is all that most
    are. A comparison that goes far down, or around a list that never ends,
    is started again by `_equal_graphs`, which keeps track of where it has
    been.
    """
    kind = first.__class__
    if kind is not Pair and kind is not list:
        if eqv_q(first, second):
            return True
        return kind is not Symbol and _equal_atoms(first, second)
    try:
        return _equal_trees(first, second, 0)
    except (_Deep, RecursionError):
        return _equal_graphs(first, second)


def _equal_atoms(first, second):
    """`equal?` of two objects that aren't `eqv?` and aren't both lists or both vectors."""
    if isinstance(first, (Symbol, Pair, bool)) or isinstance(second, (Symbol, Pair, bool)):
        return False
    if string_q(first) and string_q(second):
        return first == second
    if number_q(first) or number_q(second):
        return False
    # Bytevectors and other Python values compare structurally.
    return first.__class__ is second.__class__ and first == second


def _equal_trees(first, second, depth):
    if depth > _EQUAL_DEPTH:
        raise _Deep
    # A pair of the list `first`, a power of two of them back: where a walk
    # along a circular list comes to again.
    mark = None
    steps = 0
    limit = 16
    while True:
        if eqv_q(first, second):
            return True
        if first.__class__ is Pair and second.__class__ is Pair:
            if first is mark:
                raise _Deep
            item = first.car
            other = second.car
            if item is not other and not _equal_trees(item, other, depth + 1):
                return False
            steps += 1
            if steps == limit:
                mark = first
                limit += limit
            first, second = first.cdr, second.cdr
            continue
        if first.__class__ is list and second.__class__ is list:
            if len(first) != len(second):
                return False
            for a, b in zip(first, second):
                if not _equal_trees(a, b, depth + 1):
                    return False
            return True
        return _equal_atoms(first, second)


def _equal_graphs(first, second):
    """`equal?` of arguments that can be circular, or nested deeper than calls go.

    Two parts that are being compared are put in one class, by `id`, and a
    comparison of two parts of one class is already under way or done, so
    it isn't made again. Every comparison made merges two classes, so there
    are fewer of them than there are pairs and vectors in the arguments.
    """
    classes = {}

    def find(key):
        root = key
        while True:
            parent = classes.get(root)
            if parent is None:
                break
            root = parent
        while key != root:
            classes[key], key = root, classes[key]
        return root

    waiting = [(first, second)]
    while waiting:
        first, second = waiting.pop()
        while True:
            if eqv_q(first, second):
                break
            kind = first.__class__
            if kind is Pair and second.__class__ is Pair:
                one, other = find(id(first)), find(id(second))
                if one == other:
                    break
                classes[one] = other
                waiting.append((first.car, second.car))
                first, second = first.cdr, second.cdr
                continue
            if kind is list and second.__class__ is list:
                if len(first) != len(second):
                    return False
                one, other = find(id(first)), find(id(second))
                if one != other:
                    classes[one] = other
                    waiting.extend(zip(first, second))
                break
            if not _equal_atoms(first, second):
                return False
            break
    return True


# Numbers


def _check_number(value, who):
    if not number_q(value):
        raise TypeError(f"{who}: not a number: {value!r}")


def complex_q(value):
    return number_q(value)


def real_q(value):
    return number_q(value) and not isinstance(value, (complex, ExactComplex))


def rational_q(value):
    if isinstance(value, float):
        return math.isfinite(value)
    return number_q(value) and isinstance(value, _EXACT_TYPES)


def integer_q(value):
    if not number_q(value):
        return False
    if value.__class__ is int:
        return True
    if isinstance(value, float):
        return value.is_integer()
    return False


def inexact_q(value):
    _check_number(value, "inexact?")
    return not isinstance(value, _EXACT_NUMBERS)


def exact_integer_q(value):
    return value.__class__ is int


def nan_q(value):
    if isinstance(value, complex):
        return cmath.isnan(value)
    return isinstance(value, float) and math.isnan(value)


def infinite_q(value):
    if isinstance(value, complex):
        return cmath.isinf(value)
    return isinstance(value, float) and math.isinf(value)


def finite_q(value):
    if isinstance(value, complex):
        return cmath.isfinite(value)
    if isinstance(value, float):
        return math.isfinite(value)
    _check_number(value, "finite?")
    return True


def zero_q(value):
    _check_number(value, "zero?")
    return value == 0


def positive_q(value):
    return value > 0


def negative_q(value):
    return value < 0


def odd_q(value):
    return value % 2 == 1


def even_q(value):
    return value % 2 == 0


def _contagion(result, values):
    for value in values:
        if isinstance(value, float):
            return float(result)
    return result


def max_(first, *rest):
    values = (first, *rest)
    result = max(values)
    # A float result is inexact already. Only another kind of result can
    # still owe its inexactness to one of the other arguments.
    return result if result.__class__ is float else _contagion(result, values)


def min_(first, *rest):
    values = (first, *rest)
    result = min(values)
    return result if result.__class__ is float else _contagion(result, values)


def abs_(value):
    return abs(value)


def _inexact_like(result, *operands):
    if any(isinstance(value, float) for value in operands):
        return float(result)
    return result


def _check_integer(value, who):
    if not integer_q(value):
        raise TypeError(f"{who}: not an integer: {value!r}")


def _division_inexact_like(result, n, m):
    # SRFI 141 permits proving that inexactness cannot affect the result in
    # the exact-zero/inexact-divisor case. Otherwise inexactness is contagious.
    if (isinstance(n, float) or isinstance(m, float)) and not (
        n.__class__ is int and int(n) == 0
    ):
        try:
            return float(result)
        except OverflowError:
            return -math.inf if result < 0 else math.inf
    return result


def floor_quotient(n, m):
    _check_integer(n, "floor-quotient")
    _check_integer(m, "floor-quotient")
    return _division_inexact_like(int(n) // int(m), n, m)


def floor_remainder(n, m):
    _check_integer(n, "floor-remainder")
    _check_integer(m, "floor-remainder")
    return _division_inexact_like(int(n) % int(m), n, m)


def floor_slash(n, m):
    return control_runtime.values(floor_quotient(n, m), floor_remainder(n, m))


def truncate_quotient(n, m):
    _check_integer(n, "truncate-quotient")
    _check_integer(m, "truncate-quotient")
    n_int, m_int = int(n), int(m)
    quotient = abs(n_int) // abs(m_int)
    if (n_int < 0) != (m_int < 0):
        quotient = -quotient
    return _division_inexact_like(quotient, n, m)


def truncate_remainder(n, m):
    quotient = truncate_quotient(int(n), int(m))
    return _division_inexact_like(int(n) - int(m) * quotient, n, m)


def truncate_slash(n, m):
    return control_runtime.values(truncate_quotient(n, m), truncate_remainder(n, m))


def _division_operands(n, m, who):
    _check_integer(n, who)
    _check_integer(m, who)
    n_int, m_int = int(n), int(m)
    if m_int == 0:
        raise ZeroDivisionError(f"{who}: division by zero")
    return n_int, m_int


def ceiling_quotient(n, m):
    n_int, m_int = _division_operands(n, m, "ceiling-quotient")
    return _division_inexact_like(-((-n_int) // m_int), n, m)


def ceiling_remainder(n, m):
    quotient = ceiling_quotient(n, m)
    return _division_inexact_like(int(n) - int(m) * int(quotient), n, m)


def ceiling_slash(n, m):
    return control_runtime.values(ceiling_quotient(n, m), ceiling_remainder(n, m))


def round_quotient(n, m):
    n_int, m_int = _division_operands(n, m, "round-quotient")
    magnitude, remainder = divmod(abs(n_int), abs(m_int))
    twice = 2 * remainder
    if twice > abs(m_int) or (twice == abs(m_int) and magnitude % 2):
        magnitude += 1
    quotient = -magnitude if (n_int < 0) != (m_int < 0) else magnitude
    return _division_inexact_like(quotient, n, m)


def round_remainder(n, m):
    quotient = round_quotient(n, m)
    return _division_inexact_like(int(n) - int(m) * int(quotient), n, m)


def round_slash(n, m):
    return control_runtime.values(round_quotient(n, m), round_remainder(n, m))


def euclidean_quotient(n, m):
    n_int, m_int = _division_operands(n, m, "euclidean-quotient")
    magnitude = abs(m_int)
    quotient = n_int // magnitude
    if m_int < 0:
        quotient = -quotient
    return _division_inexact_like(quotient, n, m)


def euclidean_remainder(n, m):
    quotient = euclidean_quotient(n, m)
    return _division_inexact_like(int(n) - int(m) * int(quotient), n, m)


def euclidean_slash(n, m):
    return control_runtime.values(euclidean_quotient(n, m), euclidean_remainder(n, m))


def balanced_quotient(n, m):
    n_int, m_int = _division_operands(n, m, "balanced-quotient")
    # Choose a quotient that puts the remainder in SRFI 141's half-open
    # balanced interval, not the ties-to-even rule of `round/`.
    magnitude, remainder = divmod(abs(n_int), abs(m_int))
    twice = 2 * remainder
    quotient_negative = (n_int < 0) != (m_int < 0)
    if twice > abs(m_int) or (
        twice == abs(m_int) and quotient_negative == (m_int < 0)
    ):
        magnitude += 1
    quotient = -magnitude if quotient_negative else magnitude
    return _division_inexact_like(quotient, n, m)


def balanced_remainder(n, m):
    quotient = balanced_quotient(n, m)
    return _division_inexact_like(int(n) - int(m) * int(quotient), n, m)


def balanced_slash(n, m):
    return control_runtime.values(balanced_quotient(n, m), balanced_remainder(n, m))


def gcd(*args):
    for value in args:
        _check_integer(value, "gcd")
    return _inexact_like(math.gcd(*(int(value) for value in args)), *args)


def lcm(*args):
    for value in args:
        _check_integer(value, "lcm")
    return _inexact_like(abs(math.lcm(*(int(value) for value in args))), *args)


def numerator(value):
    if isinstance(value, float):
        return float(Fraction(value).numerator)
    return Fraction(value).numerator


def denominator(value):
    if isinstance(value, float):
        return float(Fraction(value).denominator)
    return Fraction(value).denominator


def _rounder(function):
    def round_number(value):
        if isinstance(value, float):
            if not math.isfinite(value):
                return value
            return float(function(value))
        return function(value)

    return round_number


floor = _rounder(math.floor)
ceiling = _rounder(math.ceil)
truncate = _rounder(math.trunc)
round_ = _rounder(round)


def inexact(value):
    _check_number(value, "inexact")
    if isinstance(value, (complex, ExactComplex)):
        return complex(value)
    return float(value)


def _simplest_between(low, high):
    """Simplest rational in the closed interval [low, high], with 0 <= low."""

    floor = math.floor(low)
    if floor == low:
        return Fraction(floor)
    if floor < math.floor(high):
        return Fraction(floor + 1)
    rest = _simplest_between(1 / (high - floor), 1 / (low - floor))
    return floor + 1 / rest


def rationalize(x, y):
    """The simplest rational number differing from `x` by no more than `y`."""

    for value in (x, y):
        if not real_q(value):
            raise TypeError(f"rationalize expected real numbers, got {value!r}")
    inexact_result = isinstance(x, float) or isinstance(y, float)
    if inexact_result and (math.isnan(x) or math.isnan(y)):
        return math.nan
    if isinstance(y, float) and math.isinf(y):
        return math.nan if isinstance(x, float) and math.isinf(x) else 0.0
    if isinstance(x, float) and math.isinf(x):
        return x
    low, high = Fraction(x) - abs(Fraction(y)), Fraction(x) + abs(Fraction(y))
    if low <= 0 <= high:
        result = Fraction(0)
    elif high < 0:
        result = -_simplest_between(-high, -low)
    else:
        result = _simplest_between(low, high)
    if inexact_result:
        return float(result)
    return result.numerator if result.denominator == 1 else result


def square(value):
    return mul(value, value)


def _exact_sqrt(value):
    if value.__class__ is int:
        root = math.isqrt(value)
        return root if root * root == value else None
    numerator_root = _exact_sqrt(value.numerator)
    denominator_root = _exact_sqrt(value.denominator)
    if numerator_root is None or denominator_root is None:
        return None
    return _normalize(Fraction(numerator_root, denominator_root))


def sqrt(value):
    if isinstance(value, _EXACT_TYPES) and value >= 0:
        root = _exact_sqrt(value)
        if root is not None:
            return root
    if isinstance(value, (complex, ExactComplex)) or value < 0:
        # Follow the principal root on the negative real axis.
        if isinstance(value, complex) and value.imag == 0 and value.real < 0:
            value = complex(value.real, 0.0)
        result = cmath.sqrt(value)
        if isinstance(value, _EXACT_TYPES) and result.real == 0:
            root = _exact_sqrt(-value)
            if root is not None:
                return complex(0, root)
        return result
    return math.sqrt(value)


def magnitude(value):
    if isinstance(value, ExactComplex):
        return sqrt(value.real**2 + value.imag**2)
    return abs(value)


def exact_integer_sqrt(value):
    if value.__class__ is not int or value < 0:
        raise ValueError(
            f"exact-integer-sqrt: not a non-negative exact integer: {value!r}"
        )
    root = math.isqrt(value)
    return control_runtime.values(root, value - root * root)


def expt(base, exponent):
    if exponent.__class__ is int and isinstance(base, _EXACT_TYPES):
        if exponent < 0 and base == 0:
            raise ZeroDivisionError("expt: zero to a negative power")
        return _normalize(Fraction(base) ** exponent)
    result = base**exponent
    return _normalize(result) if result.__class__ is Fraction else result


def exp(value):
    return cmath.exp(value) if isinstance(value, (complex, ExactComplex)) else math.exp(value)


def _real_or_complex(real_function, complex_function):
    def function(value):
        if isinstance(value, (complex, ExactComplex)):
            return complex_function(value)
        try:
            return real_function(value)
        except ValueError:
            return complex_function(value)

    function.__name__ = real_function.__name__
    return function


sin = _real_or_complex(math.sin, cmath.sin)
cos = _real_or_complex(math.cos, cmath.cos)
tan = _real_or_complex(math.tan, cmath.tan)
asin = _real_or_complex(math.asin, cmath.asin)
acos = _real_or_complex(math.acos, cmath.acos)


def atan(y, x=None):
    if x is None:
        return cmath.atan(y) if isinstance(y, (complex, ExactComplex)) else math.atan(y)
    return math.atan2(y, x)


def log(value, base=None):
    if base is None:
        if isinstance(value, (complex, ExactComplex)) or value < 0:
            return cmath.log(value)
        return math.log(value)
    return log(value) / log(base)


_DIGITS = "0123456789abcdefghijklmnopqrstuvwxyz"


def _int_to_string(value, radix):
    if radix == 10:
        return str(value)
    if value == 0:
        return "0"
    sign = "-" if value < 0 else ""
    value = abs(value)
    digits = []
    while value:
        value, digit = divmod(value, radix)
        digits.append(_DIGITS[digit])
    return sign + "".join(reversed(digits))


def number_to_string(value, radix=10):
    return MutableString(_number_text(value, radix))


def _number_text(value, radix):
    _check_number(value, "number->string")
    if value.__class__ is int:
        return _int_to_string(value, radix)
    if isinstance(value, Fraction):
        return (
            f"{_int_to_string(value.numerator, radix)}"
            f"/{_int_to_string(value.denominator, radix)}"
        )
    if isinstance(value, ExactComplex):
        real = _number_text(value.real, radix)
        imag = _number_text(abs(value.imag), radix)
        return real + ("-" if value.imag < 0 else "+") + imag + "i"
    if radix != 10:
        raise ValueError("number->string: inexact numbers only support radix 10")
    return write_string(value)


# Lists


def list_q(value):
    seen = set()
    while value.__class__ is Pair:
        if id(value) in seen:
            return False
        seen.add(id(value))
        value = value.cdr
    return value == ()


def make_list(count, fill=False):
    return py_to_list([fill] * count)


def list_tail(values, k):
    for _ in range(k):
        values = values.cdr
    return values


def list_set_bang(values, k, value):
    list_tail(values, k).car = value


def list_copy(values):
    if values.__class__ is not Pair:
        return values
    items = []
    while values.__class__ is Pair:
        items.append(values.car)
        values = values.cdr
    result = values
    for item in reversed(items):
        result = Pair(item, result)
    return result


def _member(value, values, same):
    while values.__class__ is Pair:
        if same(value, values.car) is not False:
            return values
        values = values.cdr
    return False


def memq(value, values):
    return _member(value, values, eq_q)


def memv(value, values):
    return _member(value, values, eqv_q)


def member(value, values, same=None):
    return _member(value, values, equal_q if same is None else same)


def _assoc(key, alist, same):
    while alist.__class__ is Pair:
        entry = alist.car
        if same(key, entry.car) is not False:
            return entry
        alist = alist.cdr
    return False


def assq(key, alist):
    return _assoc(key, alist, eq_q)


def assv(key, alist):
    return _assoc(key, alist, eqv_q)


def assoc(key, alist, same=None):
    return _assoc(key, alist, equal_q if same is None else same)


def _cars(lists):
    for values in lists:
        if values.__class__ is not Pair:
            return None
    return [values.car for values in lists]


def map_(procedure, values, *more):
    results = []
    if not more:
        while values.__class__ is Pair:
            results.append(procedure(values.car))
            values = values.cdr
        return py_to_list(results)
    lists = [values, *more]
    while (cars := _cars(lists)) is not None:
        results.append(procedure(*cars))
        lists = [values.cdr for values in lists]
    return py_to_list(results)


def for_each(procedure, values, *more):
    if not more:
        while values.__class__ is Pair:
            procedure(values.car)
            values = values.cdr
        return None
    lists = [values, *more]
    while (cars := _cars(lists)) is not None:
        procedure(*cars)
        lists = [values.cdr for values in lists]
    return None


def vector_map(procedure, vector, *more):
    return [procedure(*items) for items in zip(vector, *more)]


def vector_for_each(procedure, vector, *more):
    for items in zip(vector, *more):
        procedure(*items)
