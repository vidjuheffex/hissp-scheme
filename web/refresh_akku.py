"""Regenerate the browser catalog from Akku's Snow releases and Pyodide imports."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from hashlib import sha256
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.request import urlopen
from zipfile import ZipFile, ZipInfo

from build import WEB, build
from ocotillo.build import build_core_libraries
from ocotillo.lang.read import read
from ocotillo.runtime.ports import EOF
from ocotillo.runtime.printer import write_string
from scheme_packages import archive_files, safe_path

INDEX = "https://archive.akkuscm.org/archive/Akku-index.scm"


def items(value):
    from ocotillo.runtime.pairs import list_to_py

    return list_to_py(value)[0]


def fields(forms):
    return {key.name: values for form in forms for key, *values in [items(form)]}


def releases(index):
    """Read the index as Scheme data. Choose the newest indexed Snow release."""
    from ocotillo.runtime.pairs import Pair

    stream = io.StringIO(index.removeprefix("#!r6rs"))
    while (form := read(stream)) is not EOF:
        tag, *body = items(form)
        if tag.name != "package":
            continue
        package = fields(body)
        name = package["name"][0]
        if not isinstance(name, Pair):
            continue
        version = fields(items(package["versions"][-1]))
        lock = fields(version["lock"])
        url = str(fields(lock["location"])["url"][0]).replace("http://", "https://", 1)
        if url.startswith("https://snow-fort.org/s/"):
            yield (
                write_string(name),
                {
                    "url": url,
                    "version": str(version["version"][0]),
                    "sha256": str(fields(lock["content"])["sha256"][0]),
                },
            )


def describe(record, blob):
    files = archive_files(blob, record["sha256"])
    manifest = min(
        (p for p in files if p.name == "package.scm"), key=lambda p: len(p.parts)
    )
    form = items(read(io.StringIO(files[manifest].decode("utf8"))))
    if form[0].name != "package":
        raise ValueError("invalid Snow package manifest")
    metadata = fields(form[1:])
    # Keep the upstream distribution and its notices intact when mirroring it.
    # Some Snow packages, including SRFI 8, carry the notice in the Scheme source.
    if (
        not metadata.get("license")
        and not any(p.stem.upper() in {"LICENSE", "LICENCE", "COPYING"} for p in files)
        and not any(
            b"permission is hereby granted" in data.lower()
            for p, data in files.items()
            if p.suffix in {".scm", ".sld"}
        )
    ):
        raise ValueError("no distribution license identified")
    libraries = {}
    for field in map(items, form[1:]):
        if field[0].name != "library":
            continue
        library = fields(field[1:])
        relative = safe_path(str(library["path"][0]))
        name = items(library["name"][0])
        parts = [str(p) if type(p) is int else p.name for p in name]
        if any(len(safe_path(p).parts) != 1 for p in parts):
            raise ValueError("invalid library name")
        path = manifest.parent / relative
        if path not in files or path.suffix != ".sld":
            raise ValueError("missing R7RS source")
        libraries["/".join(parts) + ".sld"] = str(path)
    return {**record, "libraries": libraries, "dependencies": []}


def snapshot(directory, catalog, cache):
    """Write a reproducible archive containing the unchanged upstream tarballs."""
    directory.mkdir(parents=True, exist_ok=True)
    with ZipFile(directory / "archives.zip", "w") as out:
        for digest in sorted({record["sha256"] for record in catalog.values()}):
            name = digest + ".tgz"
            out.writestr(ZipInfo(name), (cache / name).read_bytes())
    (directory / "catalog.json").write_text(
        json.dumps(catalog, indent=2, sort_keys=True) + "\n"
    )


def supported_catalog(candidates, probes):
    """Keep only libraries whose observed transitive imports also passed."""
    required = {
        (name, library): {tuple(dep) for dep in imports}
        for name, libs in probes.items()
        for library, imports in libs.items()
    }
    # A Scheme session has one binding per library name regardless of install order.
    providers = {}
    for name, library in required:
        providers.setdefault(library, set()).add(name)
    required = {
        key: deps for key, deps in required.items() if len(providers[key[1]]) == 1
    }
    while missing := [
        key for key, imports in required.items() if imports - required.keys()
    ]:
        for key in missing:
            del required[key]
    tested = {}
    for (name, library), deps in required.items():
        record = tested.setdefault(
            name, {**candidates[name], "libraries": {}, "dependencies": set()}
        )
        record["libraries"][library] = candidates[name]["libraries"][library]
        record["dependencies"].update(owner for owner, _ in deps if owner != name)
    for record in tested.values():
        record["dependencies"] = sorted(record["dependencies"])
    return tested


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def refresh(index, cache):
    cache.mkdir(parents=True, exist_ok=True)

    def candidate(entry):
        name, record = entry
        path = cache / (record["sha256"] + ".tgz")
        try:
            if path.exists():
                blob = path.read_bytes()
            else:
                with urlopen(record["url"], timeout=30) as response:
                    blob = response.read(4 * 1024**2 + 1)
            if sha256(blob).hexdigest() != record["sha256"]:
                raise RuntimeError(f"checksum mismatch for {name}")
            result = describe(record, blob)
            if not path.exists():
                path.write_bytes(blob)
            return name, result
        except HTTPError as error:
            if error.code not in (404, 410):
                raise
            print(f"Skipping {name}: {error}", file=sys.stderr)
        except (ValueError, SyntaxError, KeyError, TypeError, AttributeError) as error:
            print(f"Skipping {name}: {error}", file=sys.stderr)
        return None

    with ThreadPoolExecutor(max_workers=6) as pool:
        catalog = dict(entry for entry in pool.map(candidate, releases(index)) if entry)
    with TemporaryDirectory() as scratch:
        root = Path(scratch)
        snapshot(root / "candidates", catalog, cache)
        build(catalog_dir=root / "candidates", dist=root / "site")
        with ThreadingHTTPServer(
            ("127.0.0.1", 0), partial(QuietHandler, directory=root / "site")
        ) as server:
            Thread(target=server.serve_forever, daemon=True).start()
            try:
                command = [
                    "node",
                    str(WEB / "check_akku.mjs"),
                    f"http://127.0.0.1:{server.server_port}/",
                ]
                probes = subprocess.check_output([*command, "--discover"], text=True)
                tested = supported_catalog(catalog, json.loads(probes))
                if "(srfi 8)" not in tested:
                    raise RuntimeError("the SRFI 8 demo package failed verification")
                # Repeat with only each package's published libraries and dependencies.
                (root / "site" / "akku" / "catalog.json").write_text(json.dumps(tested))
                subprocess.run(command, check=True)
            finally:
                server.shutdown()
        snapshot(root / "tested", tested, cache)
        target = WEB / "akku"
        target.mkdir(exist_ok=True)
        for file in ("archives.zip", "catalog.json"):
            (target / file).write_bytes((root / "tested" / file).read_bytes())
        print(f"Published {len(tested)} import-tested packages to the local catalog.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--index", type=Path, help="use a local Akku-index.scm snapshot"
    )
    parser.add_argument(
        "--cache", type=Path, default=WEB.parent / ".scheme-build" / "akku-cache"
    )
    args = parser.parse_args()
    build_core_libraries()
    if args.index:
        data = args.index.read_text()
    else:
        with urlopen(INDEX, timeout=30) as response:
            data = response.read().decode("utf8")
    refresh(data, args.cache)
