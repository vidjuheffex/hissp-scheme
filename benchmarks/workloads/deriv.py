EXPECTED = 58000


def deriv(a):
    if not isinstance(a, list):
        return 1 if a == "x" else 0
    head = a[0]
    if head == "+":
        return ["+", *map(deriv, a[1:])]
    if head == "-":
        return ["-", *map(deriv, a[1:])]
    if head == "*":
        return ["*", a, ["+", *[["/", deriv(term), term] for term in a[1:]]]]
    top, bottom = a[1], a[2]
    return [
        "-",
        ["/", deriv(top), bottom],
        ["/", top, ["*", bottom, bottom, deriv(bottom)]],
    ]


def count_pairs(tree):
    # One pair for each element of a list, as in the Scheme.
    if not isinstance(tree, list):
        return 0
    total = len(tree)
    for item in tree:
        total += count_pairs(item)
    return total


EXPRESSION = ["+", ["*", 3, "x", "x"], ["*", "a", "x", "x"], ["/", "b", "x"], 5]


def run():
    total = 0
    for _ in range(1000):
        total += count_pairs(deriv(EXPRESSION))
    return total
