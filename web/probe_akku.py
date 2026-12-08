"""Probe release libraries inside the disposable Chromium/Pyodide test worker."""

import asyncio
import importlib
from pathlib import Path
from tempfile import TemporaryDirectory

from pyodide.http import pyfetch

from ocotillo import libraries, names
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
    libraries.forget()
    allowed = sorted(roots) if discover else dependency_order(package, catalog)
    # Each probe compiles what it imports, so that it looks for all of it.
    with TemporaryDirectory() as cache:
        libraries.configure(
            package_path=[roots[package], *(roots[n] for n in allowed if n != package)],
            build_dir=cache,
        )
        parts = library.removesuffix(".sld").split("/")
        spec = tuple(int(p) if p.isdecimal() else names.munge_symbol(p) for p in parts)
        found = libraries.find(spec)
        if found.name not in libraries.located():
            raise ValueError("already supplied by the runtime")
        imported = importlib.import_module(found.name)
        expected = (roots[package] / library).resolve()
        if found.path != expected or not hasattr(imported, "__scheme_exports__"):
            raise ValueError("did not load the declared source")
    owners = {root.parent: name for name, root in roots.items()}
    required = []
    for source in libraries.located().values():
        owner = owners[
            next(parent for parent in source.path.parents if parent in owners)
        ]
        parts = [
            str(p) if type(p) is int else names.demunge(p) for p in source.declaration
        ]
        required.append([owner, "/".join(parts) + ".sld"])
    return required
