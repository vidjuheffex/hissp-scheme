"""Rectangular Scheme numbers with exact real and imaginary components."""

from __future__ import annotations

import operator
from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True, slots=True)
class ExactComplex:
    real: int | Fraction
    imag: int | Fraction

    def __complex__(self):
        return complex(self.real, self.imag)

    def __neg__(self):
        return ExactComplex(-self.real, -self.imag)

    def __pos__(self):
        return self

    def __abs__(self):
        return abs(complex(self))

    def __eq__(self, other):
        if isinstance(other, (int, Fraction, float, complex, ExactComplex)):
            return self.real == other.real and self.imag == other.imag
        return NotImplemented

    # Equality is numeric, including across exact and inexact representations.
    def __hash__(self):
        import sys

        combined = hash(self.real) + sys.hash_info.imag * hash(self.imag)
        width = sys.hash_info.width
        return (combined + (1 << (width - 1))) % (1 << width) - (1 << (width - 1))

    def _binary(self, other, operation, reverse=False):
        if isinstance(other, (float, complex)):
            left, right = complex(self), other
            return operation(right, left) if reverse else operation(left, right)
        if not isinstance(other, (ExactComplex, int, Fraction)):
            return NotImplemented
        a, b = self.real, self.imag
        c, d = other.real, other.imag
        if reverse:
            a, b, c, d = c, d, a, b
        if operation is operator.add:
            return rectangular(a + c, b + d)
        if operation is operator.sub:
            return rectangular(a - c, b - d)
        if operation is operator.mul:
            return rectangular(a * c - b * d, a * d + b * c)
        norm = c * c + d * d
        return rectangular(Fraction(a * c + b * d, norm), Fraction(b * c - a * d, norm))

    def __add__(self, other):
        return self._binary(other, operator.add)

    __radd__ = __add__

    def __sub__(self, other):
        return self._binary(other, operator.sub)

    def __rsub__(self, other):
        return self._binary(other, operator.sub, True)

    def __mul__(self, other):
        return self._binary(other, operator.mul)

    __rmul__ = __mul__

    def __truediv__(self, other):
        return self._binary(other, operator.truediv)

    def __rtruediv__(self, other):
        return self._binary(other, operator.truediv, True)

    def __pow__(self, exponent):
        if type(exponent) is not int:
            return complex(self) ** exponent
        if exponent < 0:
            return (1 / self) ** (-exponent)
        result, factor = 1, self
        while exponent:
            if exponent & 1:
                result *= factor
            exponent >>= 1
            if exponent:
                factor *= factor
        return result

    def __rpow__(self, base):
        return base ** complex(self)


def rectangular(real, imag):
    """Construct a number, collapsing an exact zero imaginary part."""
    from hissp_scheme.runtime.numeric_syntax import _normalize

    if not isinstance(imag, float) and imag == 0:
        return _normalize(real)
    if isinstance(real, float) or isinstance(imag, float):
        return complex(real, imag)
    return ExactComplex(_normalize(real), _normalize(imag))
