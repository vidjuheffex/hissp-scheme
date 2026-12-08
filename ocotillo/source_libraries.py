"""Import R7RS source libraries from a Scheme library search path."""

import os
import sys
from hashlib import sha256
from importlib.util import spec_from_file_location
from pathlib import Path

from ocotillo import CORE_LIBRARY_PATHS, names

_BUNDLED = {Path(filename).stem for _, filename in CORE_LIBRARY_PATHS}
# Prefix of the module names that libraries found on the search path get.
SOURCE_LIBRARY_PREFIX = "_ocotillo_library_"


class _SourceLibrary:
    def __init__(self, path, declaration):
        self.path = path
        self.declaration = declaration

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        """Compile once in the module's namespace, keeping includes source-relative."""
        from ocotillo.lang.module import exec_source_library

        exec_source_library(module, self.path, self.declaration)


class _SourceFinder:
    """Expose only Scheme-requested modules under private, collision-free names."""

    def __init__(self):
        self.roots = ()
        self.sources = {}

    def find_spec(self, fullname, path=None, target=None):
        loader = self.sources.get(fullname)
        if loader is not None:
            return spec_from_file_location(fullname, loader.path, loader=loader)
        return None


_finder = _SourceFinder()


def configure_library_path(roots):
    """Set ordered R7RS source roots for this interpreter."""
    _finder.roots = tuple(dict.fromkeys(Path(root).resolve() for root in roots))
    if _finder.roots and _finder not in sys.meta_path:
        sys.meta_path.append(_finder)


def project_library_path(extra=()):
    """Find the activated Akku project or the nearest installed project."""
    roots = list(extra)
    if active := os.environ.get("AKKU_ENV"):
        roots.append(Path(active) / ".akku" / "lib")
    else:
        for project in (Path.cwd(), *Path.cwd().parents):
            libraries = project / ".akku" / "lib"
            if libraries.is_dir():
                roots.append(libraries)
                break
    roots.extend(filter(None, os.environ.get("R7RS_PATH", "").split(os.pathsep)))
    return roots


def source_module_name(declaration, fallback):
    """Resolve a Scheme import without allowing it to shadow bundled libraries."""
    if not _finder.roots or fallback in _BUNDLED:
        return fallback
    parts = tuple(str(p) if type(p) is int else names.demunge(p) for p in declaration)
    if any(
        not p or p in (".", "..") or "/" in p or "\\" in p or "\x00" in p for p in parts
    ):
        return fallback
    for root in _finder.roots:
        path = root.joinpath(*parts[:-1], parts[-1] + ".sld")
        if path.is_file():
            path = path.resolve()
            key = sha256(repr((parts, str(path))).encode()).hexdigest()
            name = SOURCE_LIBRARY_PREFIX + key
            _finder.sources[name] = _SourceLibrary(path, declaration)
            return name
    return fallback
