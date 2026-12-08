EXPECTED = 599970000


def make_counter(step):
    total = 0

    def counter():
        nonlocal total
        total += step
        return total

    return counter


def run():
    total = 0
    for i in range(20000):
        counter = make_counter(i)
        counter()
        counter()
        total += counter()
    return total
