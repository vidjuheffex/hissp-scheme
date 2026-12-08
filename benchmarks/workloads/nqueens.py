EXPECTED = 92


def ok(row, distance, placed):
    # `placed` has the most recent queen last, where the Scheme has it first.
    for column in reversed(placed):
        if column == row + distance or column == row - distance:
            return False
        distance += 1
    return True


def try_row(candidates, skipped, placed):
    if not candidates:
        return 0 if skipped else 1
    first, rest = candidates[0], candidates[1:]
    count = 0
    if ok(first, 1, placed):
        count = try_row(rest + skipped, [], placed + [first])
    return count + try_row(rest, [first] + skipped, placed)


def run():
    return try_row(list(range(1, 9)), [], [])
