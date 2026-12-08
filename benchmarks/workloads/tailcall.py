EXPECTED = 44999850000


def sum_to(n):
    i = 0
    total = 0
    while i != n:
        i, total = i + 1, total + i
    return total


def run():
    return sum_to(300000)
