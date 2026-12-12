"""Finding, compiling, and caching Scheme libraries.

A library is compiled the first time something imports it, and the Python it
compiles to is kept in a build directory. A later import, in this process or
another, runs that Python again for as long as compiling the library would
make the same: while the compiler, the source file, every file it includes,
and the libraries it imports are the ones it was compiled with.

`find` says which module and source file an import names. The bundled
libraries come first and can't be replaced. Then come the program's own
directories (`library_path`), whose libraries are modules named for them, as
`(world terrain)` is `world_terrain`, so Python can import them by name.
Last come the directories of installed packages (`package_path`), whose
libraries get private module names, so that no package can take the name of
a Python module.

`discover` works those directories out for a program: from the project
around it, which is the nearest directory above it with a `[tool.ocotillo]`
table in `pyproject.toml`, an `Akku.manifest`, or `.akku`, and from the
environment. A process that never calls it gets the project around its
working directory.

This module is imported with the package and loads none of the compiler, so
that `_compiler_as_written` can check the compiler's files before they run.
"""

from __future__ import annotations

import importlib
import importlib.metadata
import importlib.util
import json
import marshal
import os
import sys
import threading
import time
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from hashlib import sha256
from importlib.machinery import SourceFileLoader
from collections import namedtuple
from pathlib import Path

from ocotillo import names, package_dir



class Error(Exception):
    """Settings that can't be used or a build that can't be made.

    The command reports one without a traceback.
    """


# What the module name of a library from an installed package starts with.
SOURCE_LIBRARY_PREFIX = "_ocotillo_library_"

# ---------------------------------------------------------------------------
# Where libraries are looked for and where they're cached
# ---------------------------------------------------------------------------


# `library_path` has the directories of the program's own libraries, in the
# order searched, and `package_path` those of installed packages, searched
# after them. `build_dir` is where compiled libraries are kept, and None is
# the user's cache directory. `prebuilt` is a directory of libraries that
# were compiled ahead and are used without being checked.
# Source execution is opt-in: don't read or write generated library caches.
Settings = namedtuple(
    "Settings", "library_path package_path build_dir prebuilt source_libraries",
    defaults=(False,),
)


_settings: Settings | None = None
_UNCHANGED = object()
# For each variable `configure` has written: what it wrote, and what was there.
_exported: dict[str, tuple] = {}


def settings():
    """The settings in use, which are the working directory's until some are chosen."""
    if _settings is None:
        discover()
    return _settings


def configure(
    *, library_path=None, package_path=None, build_dir=_UNCHANGED, prebuilt=_UNCHANGED,
    source_libraries=_UNCHANGED,
):
    """Change the settings given, and tell this process's children of them.

    A child process, or another interpreter in this one, that doesn't choose
    settings of its own then finds the same libraries in the same cache.
    """
    global _settings
    current = _settings or Settings((), (), None, None)

    def directories(paths, unchanged):
        if paths is None:
            return unchanged
        return tuple(dict.fromkeys(Path(path).resolve() for path in paths))

    def directory(path, unchanged):
        if path is _UNCHANGED:
            return unchanged
        return None if path is None else Path(path).resolve()

    chosen = Settings(
        directories(library_path, current.library_path),
        directories(package_path, current.package_path),
        directory(build_dir, current.build_dir),
        directory(prebuilt, current.prebuilt),
        current.source_libraries if source_libraries is _UNCHANGED else source_libraries,
    )
    if chosen.source_libraries and chosen.prebuilt is not None:
        raise Error("source library execution cannot be combined with OCOTILLO_PREBUILT")
    _settings = chosen
    exported = {
        "OCOTILLO_LIBRARY_PATH": os.pathsep.join(map(str, chosen.library_path)),
        "OCOTILLO_BUILD_DIR": chosen.build_dir,
        "OCOTILLO_PREBUILT": chosen.prebuilt,
    }
    for name, value in exported.items():
        value = str(value) if value else None
        _exported[name] = (value, _inherited(name))
        if value:
            os.environ[name] = value
        else:
            os.environ.pop(name, None)
    return chosen


def _inherited(name):
    """An environment variable as this process was given it, before `configure` wrote it."""
    value = os.environ.get(name)
    written = _exported.get(name)
    return written[1] if written is not None and written[0] == value else value


def discover(script=None, *, library_path=(), build_dir=None, prebuilt=None,
             source_libraries=False):
    """Choose the settings for a program, or for the working directory without one.

    Its own libraries are looked for in the directories given, beside the
    program, in the project's `library-path`, and in `OCOTILLO_LIBRARY_PATH`.
    Packages come from Akku, `R7RS_PATH`, and installed Python distributions.
    The cache is the
    directory given, `OCOTILLO_BUILD_DIR`, the project's `.scheme-build`, or
    the user's cache directory.
    """
    roots, packages, project = _search_paths(script, library_path, load_providers=True)
    if build_dir is None:
        build_dir = _inherited("OCOTILLO_BUILD_DIR") or None
    if build_dir is None and project is not None:
        build_dir = project / ".scheme-build"
    return configure(
        library_path=roots,
        package_path=packages,
        build_dir=build_dir,
        prebuilt=prebuilt or _inherited("OCOTILLO_PREBUILT") or None,
        source_libraries=source_libraries,
    )


def _search_paths(script, library_path, *, load_providers):
    start = Path(script).resolve().parent if script is not None else Path.cwd()
    project, table = _project(start)
    roots = [*library_path]
    if script is not None:
        roots.append(start)
    roots += [project / entry for entry in table.get("library-path", ())]
    roots += _paths(_inherited("OCOTILLO_LIBRARY_PATH"))

    packages = []
    if active := os.environ.get("AKKU_ENV"):
        packages.append(Path(active) / ".akku" / "lib")
    else:
        for directory in (start, *start.parents):
            if (installed := directory / ".akku" / "lib").is_dir():
                packages.append(installed)
                break
    packages += _paths(os.environ.get("R7RS_PATH"))

    providers = (importlib.metadata.entry_points(group="ocotillo.library_paths")
                 if load_providers else ())
    for provider in sorted(providers, key=lambda entry: (entry.name, entry.value)):
        try:
            directory = Path(provider.load())
            if not directory.is_absolute() or not directory.is_dir():
                raise ValueError(f"expected an absolute library directory, got {directory}")
        except Exception as exc:
            raise Error(f"invalid library path from {provider.value}: {exc}") from exc
        packages.append(directory)

    return roots, packages, project


def source_settings(script=None, *, library_path=()):
    """Library search paths for an editor, without loading entry-point providers.

    This does not change process-wide library settings or the environment.
    Installed providers that require executing Python must be added explicitly
    to library_path for source-only analysis.
    """
    roots, packages, _ = _search_paths(script, library_path, load_providers=False)
    return Settings(
        tuple(dict.fromkeys(Path(path).resolve() for path in roots)),
        tuple(dict.fromkeys(Path(path).resolve() for path in packages)),
        None, None,
    )


def _paths(value):
    return [path for path in (value or "").split(os.pathsep) if path]


def _project(start):
    """The nearest project directory at or above `start`, and its settings table."""
    for directory in (start, *start.parents):
        table = _project_table(directory / "pyproject.toml")
        if (
            table is not None
            or (directory / "Akku.manifest").is_file()
            or (directory / ".akku").is_dir()
        ):
            return directory, table or {}
    return None, {}


def _project_table(file):
    """The `[tool.ocotillo]` table of a `pyproject.toml`, or None without one."""
    try:
        text = file.read_text("utf8")
    except OSError:
        return None
    import tomllib

    try:
        table = tomllib.loads(text).get("tool", {}).get("ocotillo")
    except tomllib.TOMLDecodeError as error:
        # A file that doesn't mention Ocotillo is somebody else's to fix.
        if "ocotillo" not in text:
            return None
        raise Error(f"{file}: {error}") from None
    if table is None:
        return None
    if unknown := sorted(set(table) - {"library-path"}):
        raise Error(f"{file}: unknown [tool.ocotillo] setting: {', '.join(unknown)}")
    path = table.get("library-path", [])
    if not isinstance(path, list) or not all(isinstance(entry, str) for entry in path):
        raise Error(f"{file}: [tool.ocotillo] library-path must be a list of directories")
    return table


def build_dir():
    """The directory that compiled libraries are kept in."""
    chosen = settings().build_dir
    if chosen is not None:
        return chosen
    if sys.platform == "darwin":
        caches = Path.home() / "Library" / "Caches"
    elif os.name == "nt":
        caches = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    else:
        caches = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    # Every installation shares the directory, so each has its own part of it.
    return caches / "ocotillo" / compiler_signature()[:16]


# ---------------------------------------------------------------------------
# Finding a library's source
# ---------------------------------------------------------------------------


# A library is the Python module `name`. `path` is its source file, or None
# for a module that Python has to find. `declaration` is the library name the
# source has to declare, for a file that was found by that name.
Library = namedtuple("Library", "name path declaration")


_bundled: dict[str, Path] | None = None
# The libraries that imports have found in the directories, by module name.
_located: dict[str, Library] = {}


def bundled_libraries():
    """The source files of the libraries in the package, by module name."""
    global _bundled
    if _bundled is None:
        _bundled = {path.stem: path for path in sorted(package_dir().glob("*/*.sld"))}
    return _bundled


def module_name(spec):
    """The module name of the library `(part ...)`: `(srfi 1)` is `srfi1`."""
    parts = [
        str(part) if type(part) is int else names.demunge(part).replace("-", "_")
        for part in spec
    ]
    if spec[0] == "srfi" and len(spec) >= 2:
        return "_".join(("srfi" + parts[1], *parts[2:]))
    return "_".join(parts)


def find(spec, *, configuration=None):
    """The module and source file of the library that `spec` names.

    In a directory, `(world template-cache)` is `world/template-cache.sld`.
    Among the program's own libraries it can also be the file named for its
    module, `world_template_cache.sld`.
    """
    flat = module_name(spec)
    if (source := bundled_libraries().get(flat)) is not None:
        return Library(flat, source, None)
    parts = tuple(str(part) if type(part) is int else names.demunge(part) for part in spec)
    if not any(
        not part or part in (".", "..") or "/" in part or "\\" in part or "\x00" in part
        for part in parts
    ):
        chosen = settings() if configuration is None else configuration
        for private, directories in ((False, chosen.library_path), (True, chosen.package_path)):
            for directory in directories:
                path = directory.joinpath(*parts[:-1], parts[-1] + ".sld")
                declaration = tuple(spec)
                if not path.is_file():
                    path = directory / f"{flat}.sld"
                    declaration = None
                    if private or not path.is_file():
                        continue
                path = path.resolve()
                name = flat
                # A library can be named for one of Python's modules, as
                # `(random)` is, and mustn't be imported in its place.
                if private or not flat.isidentifier() or flat in sys.stdlib_module_names:
                    key = sha256(repr((parts, str(path))).encode()).hexdigest()
                    name = SOURCE_LIBRARY_PREFIX + key
                library = Library(name, path, declaration)
                if configuration is None:
                    _located[name] = library
                return library
    if configuration is None:
        _located.pop(flat, None)
    return Library(flat, None, None)


def available(spec):
    """Whether an import of the library that `spec` names would find it."""
    found = _available(spec)
    record = _recording.get()
    if record is not None:
        record.available.append([list(spec), found])
    return found


def _available(spec):
    library = find(spec)
    if library.path is not None or library.name in sys.modules:
        return True
    try:
        return importlib.util.find_spec(library.name) is not None
    except (ImportError, ValueError):
        return False


def load(spec):
    """The module of the library that `spec` names, loaded if it wasn't."""
    library = find(spec)
    module = importlib.import_module(library.name)
    record = _recording.get()
    # A module that Python found is a library too when it was compiled from
    # one, and its macros are as much a part of what imports it.
    if record is not None and (library.path is not None or _is_library(module)):
        record.imports[library.name] = [list(spec), _key(module)]
    return module


def _is_library(module):
    return hasattr(module, "__scheme_exports__")


def located():
    """The libraries that imports have found in the directories, by module name."""
    return dict(_located)


def forget():
    """Unload those libraries, so that the next import of one looks for it again."""
    for name in _located:
        sys.modules.pop(name, None)
        _keys.pop(name, None)
    _located.clear()


def loading(module):
    """Whether `module` is a library that is still being loaded."""
    return module.__name__ in _loading


class _Finder:
    """Finds the bundled libraries and those that imports have found.

    It comes before Python's own finders, so these are loaded from the cache
    and checked, also where a directory of `sys.path` has a module of the name.
    """

    def find_spec(self, fullname, path=None, target=None):
        library = _located.get(fullname)
        if library is None:
            source = bundled_libraries().get(fullname)
            if source is None:
                return None
            library = Library(fullname, source, None)
        return _module_spec(library)


class _ProjectFinder:
    """Finds one of the program's own libraries by its module name.

    This is for Python's `import`, which has no library name to look for. It
    comes after Python's own finders, so it's asked only for a module that
    nothing else has.
    """

    def find_spec(self, fullname, path=None, target=None):
        if not fullname.isidentifier() or fullname.startswith("_"):
            return None
        chosen = settings()
        for directory in chosen.library_path:
            declaration = _named(directory, fullname, ())
            if declaration is not None:
                library = find(declaration)
                if library.name == fullname and library.path is not None:
                    return _module_spec(library)
            source = directory / f"{fullname}.sld"
            if source.is_file():
                return _module_spec(Library(fullname, source.resolve(), None))
        if chosen.prebuilt is not None and (chosen.prebuilt / f"{fullname}.py").is_file():
            return _module_spec(Library(fullname, None, None))
        return None


def _named(directory, name, parts):
    """The name of the library under `directory` whose module is `name`, if one is.

    Its file is `world/template-cache.sld` for `world_template_cache`, so
    the name doesn't say where. This looks in each directory whose own name
    the module's name starts with. A file in `directory` itself is left to
    the caller: `world_game.sld` there can as well be `(world game)`.
    """
    try:
        entries = sorted(os.scandir(directory), key=lambda entry: entry.name)
    except OSError:
        return None
    for entry in entries:
        stem, dot, suffix = entry.name.rpartition(".")
        if dot and suffix == "sld":
            spec = (*parts, _part(stem))
            if parts and module_name(spec) == name and entry.is_file():
                return spec
        elif not dot and name.startswith(module_name((*parts, _part(entry.name)))):
            if entry.is_dir() and (spec := _named(entry.path, name, (*parts, _part(entry.name)))):
                return spec
    return None


def _part(text):
    """The part of a library name that a file or directory is named for."""
    return int(text) if text.isdecimal() else names.munge_symbol(text)


class _Loader:
    def __init__(self, library):
        self.library = library

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        _load(module, self.library)


def _module_spec(library):
    chosen = settings()
    if chosen.source_libraries:
        if library.path is None:
            raise ImportError(f"no Scheme source for {library.name}", name=library.name)
        return importlib.util.spec_from_file_location(
            library.name, library.path, loader=_Loader(library),
        )
    prebuilt = chosen.prebuilt
    file = None if prebuilt is None else prebuilt / f"{library.name}.py"
    if file is None or not file.is_file():
        file = build_dir() / f"{library.name}.py"
    return importlib.util.spec_from_file_location(library.name, file, loader=_Loader(library))


def install():
    """Let Python's `import` find Scheme libraries."""
    # Listing them imports modules, which the finder can't be asked for yet.
    bundled_libraries()
    sys.meta_path.insert(0, _Finder())
    sys.meta_path.append(_ProjectFinder())


# ---------------------------------------------------------------------------
# Loading a library: from the cache, or by compiling it
# ---------------------------------------------------------------------------


class _Record:
    """What compiling one module read: its sources' digests and its libraries' keys."""

    __slots__ = ("sources", "imports", "available")

    def __init__(self):
        self.sources = {}
        self.imports = {}
        # What `cond-expand` was told of each library it asked about.
        self.available = []


# The record of the module being compiled.
_recording: ContextVar[_Record | None] = ContextVar("recording", default=None)
# The names of the modules being loaded.
_loading: set[str] = set()
# The key of each module loaded: a digest of its Python and of its libraries'
# keys. A library with a macro from one of them compiles as it did for as
# long as the key is the same.
_keys: dict[str, str] = {}


@contextmanager
def recording(record=_UNCHANGED):
    """Note the files read and the libraries imported while a module is compiled."""
    record = _Record() if record is _UNCHANGED else record
    token = _recording.set(record)
    try:
        yield record
    finally:
        _recording.reset(token)


def note_source(path, text):
    """Note that the module being compiled read a source file."""
    record = _recording.get()
    if record is not None:
        record.sources[str(Path(path).absolute())] = _text_digest(text)


def _text_digest(text):
    return sha256(text.encode("utf8")).hexdigest()


def _manifest(file):
    """Where the record of what `file` was compiled from is kept."""
    return file.parent / ".manifest" / f"{file.stem}.json"


def _load(module, library):
    """Run a library in its module: its cached Python, or its source compiled now."""
    name = module.__name__
    file = Path(module.__spec__.origin)
    _loading.add(name)
    try:
        if settings().source_libraries:
            _keys[name] = _compile(module, library, file, write_cache=False)
            return
        if file.parent == settings().prebuilt:
            _run(module, file)
            return
        if library.path is None:
            raise ImportError(f"{name} is no longer in {file.parent}", name=name)
        key = _current(library, file)
        if key is None:
            with _build_lock(file):
                # Another process may have compiled it while this one waited.
                key = _current(library, file)
                if key is None:
                    _keys[name] = _compile(module, library, file)
                    return
        _run(module, file)
        _keys[name] = key
    finally:
        _loading.discard(name)


def _run(module, file):
    code = SourceFileLoader(module.__name__, str(file)).get_code(module.__name__)
    # What the module reads as it runs is none of the business of a module
    # that is being compiled and imports it.
    with recording(None):
        exec(code, vars(module))


def _current(library, file):
    """The key of a library's cached Python, if compiling it now would make the same."""
    try:
        entry = json.loads(_manifest(file).read_bytes())
        if entry["compiler"] != compiler_signature() or entry["source"] != str(library.path):
            return None
        for path, digest in entry["sources"].items():
            if _text_digest(Path(path).read_text("utf8")) != digest:
                return None
        if sha256(file.read_bytes()).hexdigest() != entry["output"]:
            return None
        for spec, found in entry["available"]:
            if _available(tuple(spec)) != found:
                return None
        for name, (spec, key) in entry["imports"].items():
            if key is None or find(tuple(spec)).name != name:
                return None
            if _key(importlib.import_module(name)) != key:
                return None
        return entry["key"]
    except Exception:
        # An unreadable entry, or a library of its that no longer loads:
        # compiling it again says what's wrong.
        return None


def _key(module):
    """The key of a loaded module, or None for one whose Python can't be read.

    A module that this loader didn't compile or check has the key that the
    cache has for its file, where Python loaded it from there itself. One
    that was compiled ahead has a digest of its file for a key.
    """
    key = _keys.get(module.__name__)
    if key is None:
        with suppress(Exception):
            file = Path(module.__file__)
            key = sha256(file.read_bytes()).hexdigest()
            entry = json.loads(_manifest(file).read_bytes())
            if entry["output"] == key:
                key = entry["key"]
    return key


def _compile(module, library, file, *, write_cache=True):
    # This comes first: it has to see the compiler's files before they're loaded.
    cache = write_cache and _compiler_as_written()
    from ocotillo.lang.module import compile_library

    with recording() as record:
        python = compile_library(
            module, library.path, library.declaration, source_locations=not write_cache,
        )
    if cache:
        # Where the cache can't be written, the library is compiled on each run.
        with suppress(OSError):
            store(file, library.path, python, record, manifest=True)
    vars(module)["__file__"] = str(file)
    return _module_key(python, record)


def _module_key(python, record):
    output = sha256(python.encode("utf8")).hexdigest()
    return sha256(json.dumps([output, record.imports, record.available]).encode()).hexdigest()


def store(file, source, python, record, *, manifest):
    """Write a module's Python to `file`, and with `manifest` what it was compiled from.

    Returns the module's key.
    """
    data = python.encode("utf8")
    key = _module_key(python, record)
    _replace(file, data)
    if manifest and _compiler_as_written():
        entry = {
            "compiler": compiler_signature(),
            "source": str(source),
            "sources": record.sources,
            "output": sha256(data).hexdigest(),
            "imports": record.imports,
            "available": record.available,
            "key": key,
        }
        _replace(_manifest(file), json.dumps(entry).encode())
    return key


def note_transpiled(name, file, source, python, record):
    """Write the Python of a module that was compiled outside an import."""
    _keys[name] = store(file, source, python, record, manifest=file.parent == build_dir())


def _replace(file, data):
    """Put `data` in `file` all at once, so that nothing reads a part of it."""
    try:
        if file.read_bytes() == data:
            return
        previous = int(file.stat().st_mtime)
    except OSError:
        previous = None
    file.parent.mkdir(parents=True, exist_ok=True)
    staged = file.with_name(f".{file.name}.{os.getpid()}.{threading.get_ident()}")
    try:
        staged.write_bytes(data)
        # Python takes a compiled file for current when its source has the
        # size and the date, in whole seconds, that it was compiled from. Two
        # edits of one size in one second still have to differ.
        if previous is not None and int(staged.stat().st_mtime) <= previous:
            os.utime(staged, (previous + 1, previous + 1))
        staged.replace(file)
    except BaseException:
        staged.unlink(missing_ok=True)
        raise


# How many seconds to wait for another process that is compiling a library.
_LOCK_WAIT = 60


@contextmanager
def _build_lock(file):
    """Wait for another process that is compiling the library of `file`.

    Whoever gets the lock looks again for what the other compiled. The lock
    saves work and isn't needed to be right, since files are replaced whole
    and checked when read. So the wait ends after a while, as it must when
    the other process is itself waiting for this one, and a platform without
    locks does without.
    """
    try:
        _manifest(file).parent.mkdir(parents=True, exist_ok=True)
        lock = _manifest(file).with_suffix(".lock").open("a+b")
    except OSError:
        yield
        return
    with lock:  # Closing the file releases the lock.
        try:
            if os.name == "nt":
                import msvcrt

                def acquire():
                    lock.seek(0)
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                def acquire():
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except ImportError:
            acquire = None
        deadline = time.monotonic() + _LOCK_WAIT
        while acquire is not None:
            try:
                acquire()
                break
            except OSError as error:
                busy = isinstance(error, (BlockingIOError, PermissionError))
                if not busy or time.monotonic() > deadline:
                    break
            time.sleep(0.01)
        yield


# ---------------------------------------------------------------------------
# The compiler's identity
# ---------------------------------------------------------------------------

_signature: str | None = None
_as_written: bool | None = None


def _compiler_files():
    for directory, children, files in package_dir().walk():
        children[:] = sorted(
            name for name in children if (directory / name / "__init__.py").is_file()
        )
        for name in sorted(files):
            if name.endswith(".py"):
                yield directory / name


def compiler_signature():
    """A fingerprint of the compiler, the runtime, and the Python they run on."""
    global _signature
    if _signature is None:
        import platform

        config = (sys.version, sys.platform, platform.machine(), sys.flags.optimize)
        digest = sha256(repr(config).encode())
        for path in _compiler_files():
            digest.update(str(path).encode())
            digest.update(sha256(path.read_bytes()).digest())
        _signature = digest.hexdigest()
    return _signature


def _compiler_as_written():
    """Whether this process runs the compiler that its source files hold.

    Python runs a file's compiled copy when the source still has the size
    and the date, to the second, that the copy was made from. After an edit
    that keeps both, the old compiler would run, and what it compiled would
    be cached as the work of the new one. So before the first library is
    cached, each compiled copy that is older than its source is compared with
    the source. A stale one is deleted, and if its module was already
    loaded, this process caches nothing.
    """
    global _as_written
    if _as_written is None:
        _as_written = True
        package = package_dir()
        for path in _compiler_files():
            try:
                copy = Path(importlib.util.cache_from_source(str(path)))
                compiled = copy.read_bytes()
                source = path.stat()
                if max(source.st_mtime_ns, source.st_ctime_ns) < copy.stat().st_mtime_ns:
                    continue
                text = path.read_bytes()
            except (OSError, NotImplementedError):
                continue
            if compiled[:4] != importlib.util.MAGIC_NUMBER:
                continue
            if int.from_bytes(compiled[4:8], "little") & 1:
                same = compiled[8:16] == importlib.util.source_hash(text)
            elif (
                int.from_bytes(compiled[8:12], "little") != int(source.st_mtime) & 0xFFFFFFFF
                or int.from_bytes(compiled[12:16], "little") != source.st_size & 0xFFFFFFFF
            ):
                continue  # Python doesn't take this copy for current either.
            else:
                try:
                    code = marshal.loads(compiled[16:])
                except (EOFError, ValueError, TypeError):
                    code = None
                same = code == compile(text, str(path), "exec", dont_inherit=True)
            with suppress(OSError):
                if same:
                    os.utime(copy)  # It needn't be compared again.
                else:
                    copy.unlink()
            parts = path.relative_to(package.parent).with_suffix("").parts
            if not same and ".".join(parts).removesuffix(".__init__") in sys.modules:
                _as_written = False
    return _as_written


# ---------------------------------------------------------------------------
# Compiling ahead
# ---------------------------------------------------------------------------


def build(entries, output):
    """Compile into `output` every library that the entries need.

    An entry is a program, whose imports are followed without running it, or
    a library's source file. A run that has `output` as its prebuilt
    directory loads the libraries from it without their sources. Returns the
    files written.

    A library from an installed package isn't written. Its module is named
    for where its source is, so it's compiled where the program runs.
    """
    from ocotillo.lang.module import entry_libraries

    pending = []
    for entry in entries:
        entry = Path(entry).resolve(strict=True)
        for spec, declared in entry_libraries(entry):
            if declared and find(spec).path != entry:
                raise Error(
                    f"{entry} isn't where an import of the library it defines would find it"
                )
            pending.append(spec)

    cache = build_dir()
    output = Path(output).resolve()
    seen = set()
    written = []
    while pending:
        spec = tuple(pending.pop())
        library = find(spec)
        # A module that Python finds has no source to compile.
        if library.path is None or library.name in seen:
            continue
        seen.add(library.name)
        load(spec)
        file = cache / f"{library.name}.py"
        try:
            entry = json.loads(_manifest(file).read_bytes())
            data = file.read_bytes()
        except OSError:
            raise Error(f"{library.path} couldn't be compiled into {cache}") from None
        pending.extend(spec for spec, key in entry["imports"].values())
        if not library.name.startswith(SOURCE_LIBRARY_PREFIX):
            written.append(output / file.name)
            _replace(written[-1], data)
    return sorted(written)


def bundled_in_dependency_order():
    """The bundled libraries' sources, each after the bundled libraries it imports."""
    from ocotillo.lang.module import entry_libraries

    bundled = bundled_libraries()
    ordered = {}

    def visit(name):
        if name not in ordered and name in bundled:
            ordered[name] = None  # A library that imports itself ends here.
            for spec, declared in entry_libraries(bundled[name]):
                if not declared:
                    visit(module_name(spec))
            del ordered[name]
            ordered[name] = bundled[name]

    for name in bundled:
        visit(name)
    return tuple(ordered.values())
