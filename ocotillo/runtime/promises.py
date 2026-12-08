"""Memoized Scheme promises with iterative delay-force chaining."""


class Promise:
    def __init__(self, payload, ready=False):
        self.payload = payload
        self.ready = ready
        self.parent = None

    def root(self):
        """Find the shared state of promises joined by delay-force."""
        node = self
        while node.parent is not None:
            if node.parent.parent is not None:
                node.parent = node.parent.parent
            node = node.parent
        return node


def promise_q(value):
    return isinstance(value, Promise)


def make_promise(value):
    return value if promise_q(value) else Promise(value, ready=True)


def force(value):
    if not promise_q(value):
        return value
    node = value.root()
    while not node.ready:
        result = node.payload()
        # A recursive force may already have resolved or joined this promise.
        node = node.root()
        if not node.ready:
            target = result.root()
            if target is not node:
                node.payload, node.ready = target.payload, target.ready
                target.parent = node
                target.payload = None
    return node.payload
