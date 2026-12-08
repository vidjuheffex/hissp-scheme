"""Assemble the self-contained GitHub Pages site in web/dist."""

from importlib.metadata import distribution
from hashlib import sha256
import json
import sys
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from ocotillo import core_library_files, package_dir
from ocotillo.build import build_core_libraries
from ocotillo.lang.module import transpile_scheme_file


WEB = Path(__file__).resolve().parent
DIST = WEB / "dist"


def build(*, catalog_dir=WEB / "akku", dist=DIST):
    """Bundle Python sources so the browser can import the prebuilt libraries."""
    version = json.loads((WEB / "package.json").read_bytes())["dependencies"]["pyodide"]
    installed = WEB / "node_modules" / "pyodide"
    lock = json.loads((installed / "pyodide-lock.json").read_bytes())
    if lock["info"]["version"] != version:
        raise ValueError("Installed Pyodide differs from package.json. Run npm ci --prefix web.")
    python = ".".join(map(str, sys.version_info[:2]))
    if not lock["info"]["python"].startswith(python + "."):
        raise ValueError(f"Build with Python {lock['info']['python']} (same major/minor required)")
    release = dist / f"pyodide-{version}"
    generated = build_core_libraries(WEB.parent / ".scheme-build" / release.name)
    runtime = release / "pyodide"
    runtime.mkdir(parents=True, exist_ok=True)
    for name in (
        "pyodide.js",
        "pyodide.asm.js",
        "pyodide.asm.wasm",
        "python_stdlib.zip",
    ):
        copyfile(installed / name, runtime / name)

    # This loader resolves optional wheels against indexURL along with local WASM.
    for record in lock["packages"].values():
        record["file_name"] = f"https://cdn.jsdelivr.net/pyodide/v{version}/full/{record['file_name']}"
    (runtime / "pyodide-lock.json").write_text(json.dumps(lock))

    catalog = (catalog_dir / "catalog.json").read_bytes()
    packages = dist / "akku"
    packages.mkdir(exist_ok=True)
    current = set()
    with ZipFile(catalog_dir / "archives.zip") as releases:
        for record in json.loads(catalog).values():
            digest = record["sha256"]
            blob = releases.read(digest + ".tgz")
            if sha256(blob).hexdigest() != digest:
                raise ValueError(f"Akku release checksum mismatch for {record['url']}")
            (packages / (digest + ".tgz")).write_bytes(blob)
            current.add(digest)
    (packages / "catalog.json").write_bytes(catalog)
    for previous in packages.glob("*.tgz"):
        if previous.stem not in current:
            previous.unlink()

    with ZipFile(release / "scheme.zip", "w", ZIP_DEFLATED) as archive:
        with TemporaryDirectory() as temporary:
            module = transpile_scheme_file(WEB / "web_repl.sld", output_dir=temporary)
            archive.write(module, module.name)
        archive.write(WEB / "browser_console.py", "browser_console.py")
        archive.write(WEB / "scheme_packages.py", "scheme_packages.py")
        archive.writestr("akku-catalog.json", catalog)
        archive.write(WEB / "web_repl.sld", "web_repl.sld")
        package = package_dir()
        for source in sorted(package.rglob("*")):
            if source.suffix in {".py", ".sld", ".scm"}:
                archive.write(source, source.relative_to(package.parent))
        for library in core_library_files():
            name = library.with_suffix(".py").name
            archive.write(generated / name, name)
        dependency = distribution("urllib3")
        for entry in dependency.files:
            if ".." not in entry.parts and "__pycache__" not in entry.parts:
                archive.write(dependency.locate_file(entry), str(entry))

    font = WEB / "node_modules" / "@fontsource-variable" / "lexend-deca"
    copyfile(font / "files" / "lexend-deca-latin-wght-normal.woff2", dist / "lexend-deca.woff2")
    copyfile(font / "LICENSE", dist / "lexend-deca-LICENSE.txt")
    for name in ("favicon.png", "logo.png", "style.css"):
        copyfile(WEB / name, dist / name)

    for name in ("repl.js", "demos.js", "worker.js"):
        copyfile(WEB / name, release / name)
    html = (WEB / "index.html").read_text().replace("./repl.js", f"./{release.name}/repl.js")
    (dist / "index.html").write_text(html)


if __name__ == "__main__":
    build()
