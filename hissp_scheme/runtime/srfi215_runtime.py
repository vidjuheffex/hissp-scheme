"""Startup buffering and writable parameters for SRFI 215."""

from collections import deque
from threading import Lock

from hissp_scheme.runtime.control_runtime import Parameter


class LogParameter(Parameter):
    """Allow direct assignment to the active logging parameter binding."""

    def __call__(self, *args):
        if not args:
            return super().__call__()
        (value,) = args
        if self.converter is not None:
            value = self.converter(value)
        stack = self._stack()
        if stack:
            stack[-1] = value
        else:
            self.value = value


def make_callback_parameter():
    """Create an exchange with a 64-message startup buffer."""

    pending = deque(maxlen=64)
    lock = Lock()

    def buffer(message):
        with lock:
            pending.append(message)

    def install(callback):
        if not callable(callback):
            raise TypeError("expected a log callback")
        if callback is not buffer:
            with lock:
                messages = list(pending)
                pending.clear()
            for message in messages:
                callback(message)
        return callback

    return LogParameter(buffer, install)


make_log_parameter = LogParameter
