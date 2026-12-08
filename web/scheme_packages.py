"""Session-local installation of the browser's tested Akku/Snow libraries."""

import gzip
import hashlib
import io
import json
import os
import tarfile
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory

from ocotillo.source_libraries import configure_library_path


def safe_path(name):
    """Return a relative archive path, rejecting traversal and device paths."""
    path = PurePosixPath(name)
    if (
        not path.parts
        or path.is_absolute()
        or ".." in path.parts
        or "\\" in name
        or ":" in name
    ):
        raise ValueError(f"invalid package path: {name}")
    return path


def archive_files(blob, digest):
    """Read regular files from a pinned release without following archive links."""
    if len(blob) > 4 * 1024**2 or hashlib.sha256(blob).hexdigest() != digest:
        raise ValueError("package checksum or download size mismatch")
    with gzip.GzipFile(fileobj=io.BytesIO(blob)) as stream:
        raw = stream.read(24 * 1024**2 + 1)
    if len(raw) > 24 * 1024**2:
        raise ValueError("package is too large to unpack")
    files = {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as archive:
        for member in archive:
            if member.isdir():
                continue
            path = safe_path(member.name)
            if not member.isfile() or path in files or member.sparse:
                raise ValueError(f"unsupported archive entry: {member.name}")
            files[path] = archive.extractfile(member).read()
    return files


def mount_package(cache, record, blob):
    """Publish a verified source tree and its canonical library paths together."""
    target = cache / record["sha256"]
    if not target.exists():
        files = archive_files(blob, record["sha256"])
        cache.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=cache) as staging:
            tree = Path(staging) / "package"
            for path, data in files.items():
                source = tree / "src" / path
                source.parent.mkdir(parents=True, exist_ok=True)
                source.write_bytes(data)
            for library, name in record["libraries"].items():
                source = safe_path(name)
                if source not in files:
                    raise ValueError(f"missing library source: {name}")
                alias = tree / "lib" / safe_path(library)
                alias.parent.mkdir(parents=True, exist_ok=True)
                alias.symlink_to(os.path.relpath(tree / "src" / source, alias.parent))
            tree.rename(target)
    return target / "lib"


def dependency_order(name, catalog):
    """Collect the pinned transitive closure, including mutually dependent packages."""
    if name not in catalog:
        raise ValueError(
            f"{name} is outside the tested catalog; see (available-scheme-packages)"
        )
    seen = set()
    result = []

    def visit(package):
        if package not in seen:
            seen.add(package)
            for other in catalog[package]["dependencies"]:
                visit(other)
            result.append(package)

    visit(name)
    return result


class PackageSession:
    """Expose installed sources to Scheme only after the entire request succeeds."""

    def __init__(self):
        self.catalog = json.loads(
            Path(__file__).with_name("akku-catalog.json").read_text()
        )
        self.cache = Path("/tmp/ocotillo-packages")
        self.installed = {}

    async def install(self, name):
        from pyodide.http import pyfetch

        added = {}
        for package in dependency_order(name, self.catalog):
            if package in self.installed:
                continue
            record = self.catalog[package]
            digest = record["sha256"]
            response = await pyfetch(f"../akku/{digest}.tgz")
            response.raise_for_status()
            added[package] = mount_package(self.cache, record, await response.bytes())
        self.installed.update(added)
        configure_library_path(self.installed.values())
