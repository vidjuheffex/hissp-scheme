from operator import add

EXPECTED = 2666866690000


def count_up(n):
    items = []
    for i in range(n):
        items.append(i)
    return items


def fold(step, total, items):
    for item in items:
        total = step(total, item)
    return total


def compose(f, g):
    return lambda x: f(g(x))


def run():
    numbers = count_up(20000)
    increment_then_double = compose(lambda x: x * 2, lambda x: x + 1)
    doubled = list(map(increment_then_double, numbers))
    return fold(add, 0, doubled) + fold(lambda total, x: total + x * x, 0, numbers)
