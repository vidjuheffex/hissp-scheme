from math import isqrt

EXPECTED = 4999950000


def run():
    total = 0
    for i in range(100000):
        total += isqrt(i * i)
    return total
