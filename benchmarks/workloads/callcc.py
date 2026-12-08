EXPECTED = 49000


def find_first(wanted, items):
    for item in items:
        if wanted(item):
            return item
    return False


def count_up(n):
    items = []
    for i in range(n):
        items.append(i)
    return items


NUMBERS = count_up(50)


def run():
    total = 0
    for i in range(2000):
        target = i % 50
        total += find_first(lambda x: x == target, NUMBERS)
    return total
