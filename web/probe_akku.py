"""Probe release libraries inside the disposable Chromium/Pyodide test worker."""

import asyncio
import importlib
import sys
from pathlib import Path

from pyodide.http import pyfetch

from ocotillo import names
from ocotillo.lang.module import library_module_name
from ocotillo.source_libraries import _finder, configure_library_path
from scheme_packages import dependency_order, mount_package


async def prepare(base, catalog):
    """Make the catalog's sources available inside the worker's virtual filesystem."""
    global roots
    roots = {}
    sem = asyncio.Semaphore(12)

    async def mount(name, record):
        async with sem:
            response = await pyfetch(f"{base}akku/{record['sha256']}.tgz")
            response.raise_for_status()
            roots[name] = mount_package(Path("/probe"), record, await response.bytes())

    await asyncio.gather(*(mount(n, r) for n, r in catalog.items()))


def probe(package, library, catalog, discover):
    """Import a library and identify the packages and sources selected by expansion."""
    for name in tuple(_finder.sources):
        sys.modules.pop(name, None)
    _finder.sources.clear()
    allowed = sorted(roots) if discover else dependency_order(package, catalog)
    configure_library_path(
        [roots[package], *(roots[n] for n in allowed if n != package)]
    )
    parts = library.removesuffix(".sld").split("/")
    spec = tuple(int(p) if p.isdecimal() else names.munge_symbol(p) for p in parts)
    module = library_module_name(spec)
    if module not in _finder.sources:
        raise ValueError("already supplied by the runtime")
    imported = importlib.import_module(module)
    expected = (roots[package] / library).resolve()
    if Path(imported.__file__) != expected or not hasattr(
        imported, "__scheme_exports__"
    ):
        raise ValueError("did not load the declared source")
    owners = {root.parent: name for name, root in roots.items()}
    required = []
    for loader in _finder.sources.values():
        owner = owners[
            next(parent for parent in loader.path.parents if parent in owners)
        ]
        parts = [
            str(p) if type(p) is int else names.demunge(p) for p in loader.declaration
        ]
        required.append([owner, "/".join(parts) + ".sld"])
    return required
