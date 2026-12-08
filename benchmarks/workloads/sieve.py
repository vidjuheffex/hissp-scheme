EXPECTED = 3245


def count_primes(limit):
    is_prime = [None] * (limit + 1)
    i = 0
    while i <= limit:
        is_prime[i] = True
        i += 1
    count = 0
    i = 2
    while i <= limit:
        if is_prime[i]:
            j = i * i
            while j <= limit:
                is_prime[j] = False
                j += i
            count += 1
        i += 1
    return count


def run():
    return count_primes(30000)
