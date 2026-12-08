"""Host process and wall-clock procedures for Scheme."""

import os
import sys
import time

from ocotillo.runtime.text import string_text


def command_line():
    from ocotillo.runtime.pairs import py_to_list

    return py_to_list(sys.argv)


def environment_variables():
    from ocotillo.runtime.pairs import cons, py_to_list

    return py_to_list(cons(key, value) for key, value in os.environ.items())


def environment_variable(name):
    return os.environ.get(string_text(name, "get-environment-variable"), False)


def _exit_status(value):
    if value is True:
        return 0
    if type(value) is int:
        return value
    return 1


def exit_process(value=True):
    raise SystemExit(_exit_status(value))


def emergency_exit(value=True):
    os._exit(_exit_status(value))


def current_second():
    """Return TAI seconds, approximating with UTC + 37 s when CLOCK_TAI is unavailable."""
    if hasattr(time, "CLOCK_TAI"):
        try:
            return time.clock_gettime(time.CLOCK_TAI)
        except OSError:
            pass
    return time.time() + 37.0
