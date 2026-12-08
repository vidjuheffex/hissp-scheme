EXPECTED = 109040


def run():
    text = ""
    total = 0
    for i in range(20000):
        piece = str(i) + ","
        text = piece if len(text) > 200 else text + piece
        total += len(piece)
    return total + len(text)
