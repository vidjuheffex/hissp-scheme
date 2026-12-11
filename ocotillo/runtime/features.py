"""R7RS feature identifiers for `features` and `cond-expand`."""

from __future__ import annotations

import os
import platform
import sys

from ocotillo import __version__

_IMPLEMENTATION = (
    "r7rs",
    "exact-closed",
    "exact-complex",
    "ieee-float",
    "full-unicode",
    "ratios",
    "ocotillo",
    f"ocotillo-{__version__}",
    "python",
)

_SRFIS = tuple(f"srfi-{n}" for n in (
    1, 14, 18, 27, 28, 48, 64, 69, 128, 132, 135, 139, 151, 152, 158, 160, 170, 177, 180, 190, 192, 215, 275,
))


def _platform_features():
    found = ["posix" if os.name == "posix" else "windows"]
    system = platform.system().lower()
    if system == "darwin":
        found += ["darwin", "macosx", "unix"]
    elif system == "linux":
        found += ["linux", "unix"]
    elif system:
        found.append(system)
    machine = platform.machine().lower().replace("_", "-")
    if machine in {"amd64", "x86-64"}:
        machine = "x86-64"
    if machine:
        found.append(machine)
    found.append(f"{sys.byteorder}-endian")
    return found


FEATURES = tuple(dict.fromkeys((*_IMPLEMENTATION, *_SRFIS, *_platform_features())))


def feature_q(name):
    return name in FEATURES


def library_available_q(spec):
    from ocotillo.lang.module import library_available

    return library_available(spec)


def features():
    from ocotillo.runtime.pairs import py_to_list

    from ocotillo.runtime.symbols import string_to_symbol

    return py_to_list([string_to_symbol(name) for name in FEATURES])
