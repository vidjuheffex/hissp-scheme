import sys

EXPECTED = 1

# Python has no tail calls, so the reference recurses 100,000 frames deep.
sys.setrecursionlimit(max(sys.getrecursionlimit(), 250000))


def even_steps(n):
    return True if n == 0 else odd_steps(n - 1)


def odd_steps(n):
    return False if n == 0 else even_steps(n - 1)


def run():
    return 1 if even_steps(100000) else 0
