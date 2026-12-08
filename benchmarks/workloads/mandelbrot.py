EXPECTED = 41771


def escape_time(cr, ci, limit):
    zr = 0.0
    zi = 0.0
    i = 0
    while i != limit:
        zr2 = zr * zr
        zi2 = zi * zi
        if zr2 + zi2 > 4.0:
            return i
        zr, zi, i = zr2 - zi2 + cr, 2.0 * (zr * zi) + ci, i + 1
    return i


def row_total(ci, width, limit):
    total = 0
    for x in range(width):
        total += escape_time(x * 0.05 - 2.0, ci, limit)
    return total


def run():
    total = 0
    for y in range(40):
        total += row_total(y * 0.05 - 1.0, 60, 50)
    return total
