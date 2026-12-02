"""Build-cache helpers for bundled Scheme libraries."""

from __future__ import annotations

import importlib
import json
import os
import platform
import subprocess
import sys
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import hissp

from hissp_scheme import core_library_files, package_dir
from hissp_scheme.reader import source_dependencies, transpile_scheme_file


PROJECT_ROOT = package_dir().parent
DEFAULT_BUILD_DIR = PROJECT_ROOT / ".scheme-build"
_MANIFEST = ".scheme-build.json"


def ensure_build_path(build_dir: Path | str = DEFAULT_BUILD_DIR) -> Path:
    """Put the generated flat-module directory on `sys.path`."""

    build_path = Path(build_dir).resolve()
    path = str(build_path)
    if path not in sys.path:
        sys.path.insert(0, path)
    return build_path


@contextmanager
def _build_lock(directory):
    """Serialize builders, including cache checks during publication."""
    with (directory / ".scheme-build.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt

            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(lock, fcntl.LOCK_EX)
        yield  # Closing the file releases the lock on both platforms.


def _compiler_signature():
    """Fingerprint code and platform inputs to Scheme macro expansion."""
    config = (
        sys.version, sys.platform, platform.machine(), sys.flags.optimize, core_library_files()
    )
    digest = sha256(repr(config).encode())
    for root in (package_dir(), Path(hissp.__file__).parent):
        for directory, children, files in root.walk():
            children[:] = sorted(
                name for name in children if (directory / name / "__init__.py").is_file()
            )
            for name in sorted(files):
                if name.endswith(".py"):
                    path = directory / name
                    digest.update(str(path).encode())
                    digest.update(sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def _cache_matches(directory, signature):
    try:
        manifest = json.loads((directory / _MANIFEST).read_bytes())
        outputs = manifest["outputs"]
        sources = manifest["sources"]
        modules = core_library_files()
        return (
            manifest["compiler"] == signature
            and outputs.keys() == {path.stem + ".py" for path in modules}
            and all(str(path) in sources for path in modules)
            and all(
                sha256(Path(path).read_text("utf8").encode()).hexdigest() == digest
                for path, digest in sources.items()
            )
            and all(
                sha256((directory / name).read_bytes()).hexdigest() == digest
                for name, digest in outputs.items()
            )
        )
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        return False


def _compile_bundle(directory, signature):
    """Compile in a fresh interpreter so imports use this build's libraries."""
    ensure_build_path(directory)
    sources = {}
    outputs = {}
    token = source_dependencies.set(sources)
    try:
        for module in core_library_files():
            output = transpile_scheme_file(module, output_dir=directory)
            outputs[output.name] = sha256(output.read_bytes()).hexdigest()
    finally:
        source_dependencies.reset(token)
    manifest = {"compiler": signature, "sources": sources, "outputs": outputs}
    (directory / _MANIFEST).write_text(json.dumps(manifest), "utf8")


def _publish_module(source, target):
    if target.exists():
        if source.read_bytes() == target.read_bytes():
            return
        # Python timestamp pycs validate only size and whole seconds. Two
        # same-size edits within one second must still invalidate older pycs.
        previous = int(target.stat().st_mtime)
        if int(source.stat().st_mtime) <= previous:
            os.utime(source, (previous + 1, previous + 1))
    source.replace(target)


def build_core_libraries(build_dir: Path | str = DEFAULT_BUILD_DIR) -> Path:
    """Make current bundled libraries available for import from `build_dir`."""
    build_path = ensure_build_path(build_dir)
    build_path.mkdir(parents=True, exist_ok=True)
    with _build_lock(build_path):
        signature = _compiler_signature()
        if _cache_matches(build_path, signature):
            return build_path
        with TemporaryDirectory(dir=build_path) as temporary:
            staging = Path(temporary)
            optimize = ["-" + "O" * sys.flags.optimize] if sys.flags.optimize else []
            worker = Path(__file__).with_name("_build_worker.py")
            subprocess.run(
                [sys.executable, *optimize, str(worker), temporary, signature],
                cwd=PROJECT_ROOT,
                check=True,
            )
            for module in core_library_files():
                name = module.stem + ".py"
                _publish_module(staging / name, build_path / name)
            (staging / _MANIFEST).replace(build_path / _MANIFEST)
    importlib.invalidate_caches()
    return build_path
