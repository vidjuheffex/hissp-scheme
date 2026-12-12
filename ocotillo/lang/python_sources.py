"""Read Python API metadata without importing the modules being inspected."""

from __future__ import annotations

import ast
import builtins
import inspect
import math
import os
import sys
import tokenize
from pathlib import Path

from ocotillo import package_dir
from ocotillo.lang.source_cache import file_stamp
from ocotillo.lang.source_info import Binding, Source

# These modules are already used by the interpreter. Never import a project
# module, execute its decorators, or call its dynamic attribute hooks.
_NATIVE = {"builtins": vars(builtins), "math": vars(math)}


def native_binding(name, origin, value):
    kind = "class" if isinstance(value, type) else "procedure" if callable(value) else "variable"
    signature = None
    if kind != "variable":
        try:
            signature = name + str(inspect.signature(value))
        except (ValueError, TypeError):
            pass
    doc = inspect.getdoc(value) if kind != "variable" else None
    return Binding(name, kind, origin, "python", signature=signature, documentation=doc)


def literal_method(value, name):
    """Only a literal receiver of a known builtin type can be resolved."""
    cls = type(value)
    if cls not in (str, int, float, bool, bytes, bytearray):
        return None
    method = inspect.getattr_static(cls, name, None)
    if not inspect.ismethoddescriptor(method):
        return None
    return native_binding(name, "builtins." + cls.__name__, method)


def module_source(module, roots):
    """Locate ordinary source packages and namespace packages on disk.

    This is deliberately a filesystem lookup: no find_spec calls (a dotted
    find_spec can import its parent), path hooks, or importlib execution.
    """
    parts = module.split(".")
    if not all(part.isidentifier() for part in parts):
        return None
    search = roots
    for i, part in enumerate(parts):
        last = i == len(parts) - 1
        namespaces = []
        for root in search:
            directory = root / part
            package = next((directory / filename for filename in ("__init__.py", "__init__.pyi")
                            if (directory / filename).is_file()), None)
            if package is not None:
                if last:
                    return package.resolve()
                search = [directory]
                break
            file = next((root / (part + suffix) for suffix in (".py", ".pyi")
                         if (root / (part + suffix)).is_file()), None)
            if file is not None:
                return file.resolve() if last else None
            if directory.is_dir():
                namespaces.append(directory)
        else:
            if last or not namespaces:
                return None
            search = namespaces
    return None


class PythonSources:
    def __init__(self, entry, *, source_cache=None):
        self.source_cache = source_cache
        self.roots = tuple(dict.fromkeys(
            [Path(entry).resolve().parent, *(Path(path or ".").resolve() for path in sys.path)]
        ))
        self.cache = {}
        self.methods = {}
        # Snapshot text, including encoding, for source locations in editors.
        self.sources = {}
        self.stamps = {}

    def method(self, value, name):
        key = type(value), name
        if key not in self.methods:
            self.methods[key] = literal_method(value, name)
        return self.methods[key]

    def module(self, module):
        """Return (all written bindings, public attribute names) or None."""
        if module not in self.cache:
            self.cache[module] = self._read_module(module)
        return self.cache[module]

    def _read_module(self, module):
        cache = self.source_cache
        if module in _NATIVE:
            key = ("native", module)
            if cache is not None and (record := cache.get(key, "")) is not None:
                return record
            table = {name: native_binding(name, module, value)
                     for name, value in _NATIVE[module].items()}
            record = table, tuple(name for name in table if not name.startswith("_"))
            if cache is not None:
                cache.put(key, "", record)
            return record
        # os.path is a standard, platform-dependent module alias.
        # Editable installations can expose Ocotillo via a meta-path finder
        # rather than a directory on sys.path. Its package is already loaded;
        # use the actual installed source tree, not a workspace lookalike.
        roots = ((package_dir().resolve().parent,) if
                 module == "ocotillo" or module.startswith("ocotillo.") else self.roots)
        path = module_source(os.path.__name__ if module == "os.path" else module, roots)
        if path is None:
            return None
        before = file_stamp(path)
        if before is None or before[-1] > 2_000_000:
            return None
        try:
            with tokenize.open(path) as stream:
                text = stream.read(2_000_001)
            if len(text) > 2_000_000 or file_stamp(path) != before:
                return None
            key = ("python", module, str(path))
            self.stamps[str(path)] = before
            if cache is not None and (record := cache.get(key, text)) is not None:
                source, table, public = record
                self.sources[str(path)] = source
                return table, public
            source = Source(path, text)
            tree = ast.parse(source.text, filename=str(path))
        except (OSError, SyntaxError, UnicodeError):
            return None
        self.sources[str(path)] = source
        table = {}
        public = None
        package = module if path.name.startswith("__init__.") else module.rpartition(".")[0]

        def add(name, kind, node, **metadata):
            table[name] = Binding(name, kind, module, "python",
                                  source.python_location(node), **metadata)

        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                sig = node.name + "(" + ast.unparse(node.args) + ")"
                if node.returns is not None:
                    sig += " -> " + ast.unparse(node.returns)
                table[node.name] = Binding(
                    node.name, "procedure", module, "python",
                    source.python_location(node, node.name), sig, ast.get_docstring(node),
                )
            elif isinstance(node, ast.ClassDef):
                table[node.name] = Binding(
                    node.name, "class", module, "python",
                    source.python_location(node, node.name), documentation=ast.get_docstring(node),
                )
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for target in targets:
                    if not isinstance(target, ast.Name):
                        continue
                    if target.id == "__all__":
                        value = node.value
                        if (isinstance(value, (ast.List, ast.Tuple))
                                and all(isinstance(item, ast.Constant)
                                        and type(item.value) is str for item in value.elts)):
                            public = tuple(item.value for item in value.elts)
                        else:
                            public = None
                    add(target.id, "variable", target)
                    if isinstance(node.value, ast.Name):
                        table[target.id].target = table.get(node.value.id)
            elif isinstance(node, ast.ImportFrom):
                parts = package.split(".") if package else []
                if node.level:
                    if node.level > len(parts):
                        continue
                    parts = parts[:len(parts) - node.level + 1]
                    home = ".".join([*parts, *([node.module] if node.module else [])])
                else:
                    home = node.module or ""
                for alias in node.names:
                    if alias.name != "*":
                        add(alias.asname or alias.name, "alias", alias,
                            python_target=(home, alias.name))
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    add(alias.asname or alias.name.split(".")[0], "module", alias)
        if public is None:
            public = tuple(name for name in table if not name.startswith("_"))
        if cache is not None:
            cache.put(key, text, (source, table, public))
        return table, public

    def attribute(self, module, name):
        record = self.module(module)
        if record is not None:
            return record[0].get(name)
        return None
