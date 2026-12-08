EXPECTED = 10800000


def range_list(start, stop):
    items = []
    while start != stop:
        items.append(start)
        start += 1
    return items


def sum_list(items):
    total = 0
    for item in items:
        total += item
    return total


def run():
    total = 0
    for i in range(40):
        items = range_list(i, i + 500)
        both = items + items[::-1]
        total += len(both) + sum_list(both)
    return total
