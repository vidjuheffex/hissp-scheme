"""Read Python API metadata without importing the modules being inspected."""

from __future__ import annotations

import ast
import builtins
import inspect
import math
import os
import sys
import tokenize
from copy import copy
from dataclasses import replace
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


# Never introspect an arbitrary runtime instance or workspace class.
_LITERAL_TYPES = (str, int, float, bool, bytes, bytearray)


def literal_type(value):
    cls = type(value)
    return cls if cls in _LITERAL_TYPES else None


def builtin_method(cls, name):
    if cls not in _LITERAL_TYPES:
        return None
    method = inspect.getattr_static(cls, name, None)
    if not inspect.ismethoddescriptor(method):
        return None
    qualified = cls.__name__ + "." + name
    result = native_binding(qualified, "builtins", method)
    try:
        signature = inspect.signature(method)
        parameters = tuple(signature.parameters.values())
        if parameters and parameters[0].kind in (
                inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD):
            signature = signature.replace(parameters=parameters[1:])
        result.signature = qualified + str(signature)
    except (ValueError, TypeError):
        result.signature = None
    return result


def literal_method(value, name):
    """Only a literal receiver of a known builtin type can be resolved."""
    return builtin_method(literal_type(value), name)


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


def qualified_name(node):
    """A written dotted name, never an evaluated base expression."""
    if isinstance(node, ast.Name):
        return (node.id,)
    if isinstance(node, ast.Attribute):
        parent = qualified_name(node.value)
        return (*parent, node.attr) if parent is not None else None
    return None


def function_signature(node, name, *, drop_receiver=False, returns=True):
    args = node.args
    if drop_receiver and (args.posonlyargs or args.args):
        args = copy(args)
        # Defaults belong to the final N positional parameters.
        if len(args.defaults) == len(args.posonlyargs) + len(args.args):
            args.defaults = args.defaults[1:]
        if args.posonlyargs:
            args.posonlyargs = args.posonlyargs[1:]
        else:
            args.args = args.args[1:]
    signature = name + "(" + ast.unparse(args) + ")"
    if returns and node.returns is not None:
        signature += " -> " + ast.unparse(node.returns)
    return signature


def class_binding(node, module, source, prefix=""):
    """Collect declarations in a class body without running its code."""
    name = prefix + node.name
    members = {}
    constructor = {}
    for child in node.body:
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            decorators = {qualified_name(decorator) for decorator in child.decorator_list}
            # Preserve the property's original getter rather than replacing
            # it with the setter/deleter's signature and documentation.
            if (child.name in members and any(
                    (child.name, accessor) in decorators for accessor in ("setter", "deleter"))):
                continue
            qualified = name + "." + child.name
            property_ = ("property",) in decorators
            signature = None if property_ else function_signature(
                child, qualified, drop_receiver=("classmethod",) in decorators)
            members[child.name] = Binding(
                qualified, "variable" if property_ else "procedure",
                module, "python", source.python_location(child, child.name),
                signature, ast.get_docstring(child),
                instance_signature=(None if property_ else function_signature(
                    child, qualified, drop_receiver=("staticmethod",) not in decorators
                    and child.name != "__new__")),
            )
            if child.name in ("__init__", "__new__") and not property_:
                constructor[child.name] = child
        elif isinstance(child, ast.ClassDef):
            members[child.name] = class_binding(child, module, source, name + ".")
        elif isinstance(child, (ast.Assign, ast.AnnAssign)):
            targets = child.targets if isinstance(child, ast.Assign) else [child.target]
            for target in targets:
                if isinstance(target, ast.Name):
                    members[target.id] = Binding(
                        name + "." + target.id, "variable", module, "python",
                        source.python_location(target),
                    )
                    constructor.pop(target.id, None)
                    if isinstance(child.value, ast.Name):
                        members[target.id].target = members.get(child.value.id)
    initializer = constructor.get("__init__") or constructor.get("__new__")
    return Binding(
        name, "class", module, "python", source.python_location(node, node.name),
        signature=(function_signature(initializer, name, drop_receiver=True, returns=False)
                   if initializer is not None else None),
        documentation=ast.get_docstring(node), members=members,
        bases=tuple(qualified_name(base) for base in node.bases),
    )


class PythonSources:
    def __init__(self, entry, *, source_cache=None):
        self.source_cache = source_cache
        self.roots = tuple(dict.fromkeys(
            [Path(entry).resolve().parent, *(Path(path or ".").resolve() for path in sys.path)]
        ))
        self.cache = {}
        self.methods = {}
        self.loading = set()
        self.literal_exports = {}
        self.mros = {}
        self.mro_active = set()
        # Snapshot text, including encoding, for source locations in editors.
        self.sources = {}
        self.stamps = {}

    def method(self, value, name):
        return self.receiver_method(literal_type(value), name)

    def constructor_type(self, module, name):
        """A written class used directly as a constructor, or a known builtin."""
        binding = self._unalias(self.attribute(module, name))
        if binding is None or binding.kind != "class":
            return None
        if binding.members is not None:
            return binding
        if binding.origin == "builtins":
            cls = _NATIVE["builtins"].get(binding.name)
            if cls in _LITERAL_TYPES:
                return cls
        return None

    def receiver_method(self, receiver, name):
        """Bound-method metadata for an explicitly identified receiver type."""
        if receiver is None:
            return None
        key = receiver, name
        if key not in self.methods:
            if receiver in _LITERAL_TYPES:
                item = builtin_method(receiver, name)
            else:
                record = self._namespace(receiver)
                member = record[0].get(name) if record is not None else None
                item = (replace(member, signature=member.instance_signature)
                        if member is not None and member.instance_signature is not None
                        else None)
            self.methods[key] = item
        return self.methods[key]

    def receiver_method_names(self, receiver):
        if receiver is None:
            return ()
        if receiver in _LITERAL_TYPES:
            # These exact types are interpreter-owned; no user hooks run.
            return tuple(dict.fromkeys(name for cls in receiver.__mro__ for name in vars(cls)))
        record = self._namespace(receiver)
        return tuple(record[0]) if record is not None else ()

    def module(self, module):
        """Return (all written bindings, public attribute names) or None."""
        if module not in self.cache:
            if module in self.loading or len(self.loading) >= 32 or len(self.cache) >= 128:
                return None
            self.loading.add(module)
            try:
                self.cache[module] = self._read_module(module)
            finally:
                self.loading.remove(module)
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
                source, table, public, stars = record
                self.sources[str(path)] = source
                return self._exports(module, table, public, stars)
            source = Source(path, text)
            tree = ast.parse(source.text, filename=str(path))
        except (OSError, SyntaxError, UnicodeError):
            return None
        self.sources[str(path)] = source
        table = {}
        public = None
        stars = []
        package = module if path.name.startswith("__init__.") else module.rpartition(".")[0]

        def add(name, kind, node, **metadata):
            table[name] = Binding(name, kind, module, "python",
                                  source.python_location(node), **metadata)

        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                sig = function_signature(node, node.name)
                table[node.name] = Binding(
                    node.name, "procedure", module, "python",
                    source.python_location(node, node.name), sig, ast.get_docstring(node),
                )
            elif isinstance(node, ast.ClassDef):
                table[node.name] = class_binding(node, module, source)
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
            elif isinstance(node, ast.AugAssign):
                if isinstance(node.target, ast.Name) and node.target.id == "__all__":
                    public = None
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
                    if alias.name == "*":
                        stars.append((home, source.python_location(alias)))
                    else:
                        add(alias.asname or alias.name, "alias", alias,
                            python_target=(home, alias.name))
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    name = alias.asname or alias.name.split(".")[0]
                    add(name, "module", alias,
                        python_module=alias.name if alias.asname else name)
        if cache is not None:
            # Cache declarations, not resolved re-exports or inheritance:
            # every snapshot must stamp all the sources it actually follows.
            cache.put(key, text, (source, table, public, stars))
        return self._exports(module, table, public, stars)

    def _exports(self, module, table, public, stars):
        self.literal_exports[module] = public
        if stars:
            table = dict(table)
            for home, span in stars:
                record = self.module(home)
                exports = self.literal_exports.get(home)
                if record is None or exports is None:
                    continue
                for name in exports:
                    if name not in record[0]:
                        continue
                    existing = table.get(name)
                    if existing is None or existing.definition.start < span.start:
                        table[name] = Binding(name, "alias", module, "python", span,
                                              python_target=(home, name))
        if public is None:
            public = tuple(name for name in table if not name.startswith("_"))
        return table, public

    def _unalias(self, binding):
        seen = set()
        while binding is not None:
            if binding in seen or len(seen) >= 64:
                return None
            seen.add(binding)
            if binding.target is not None:
                binding = binding.target
            elif binding.python_target is not None:
                module, name = binding.python_target
                record = self.module(module)
                binding = record[0].get(name) if record is not None else None
            else:
                return binding
        return None

    def _mro(self, binding):
        """C3 order when every written base can be resolved from source."""
        if binding in self.mros:
            return self.mros[binding]
        if binding in self.mro_active or len(self.mro_active) >= 32:
            return None
        self.mro_active.add(binding)
        try:
            order = self._compute_mro(binding)
            self.mros[binding] = order
            return order
        finally:
            self.mro_active.remove(binding)

    def _compute_mro(self, binding):
        if binding.members is None:
            return None
        # A nested class can look up bases in the enclosing class body.
        # We don't model that execution scope.
        if binding.bases and "." in binding.name:
            return None
        bases = []
        sequences = []
        for path in binding.bases:
            if path is None:
                return None
            base = self._unalias(self.attribute(binding.origin, ".".join(path)))
            if path == ("object",) and base is None:
                record = self.module(binding.origin)
                if record is not None and "object" not in record[0]:
                    continue  # implicit builtin root, no inferred members
            if base is None or base in bases:
                return None
            order = self._mro(base)
            if order is None:
                return None
            bases.append(base)
            sequences.append(list(order))
        sequences.append(list(bases))
        result = [binding]
        while sequences := [seq for seq in sequences if seq]:
            candidate = next((seq[0] for seq in sequences
                              if not any(seq[0] in other[1:] for other in sequences)), None)
            if candidate is None:
                return None
            result.append(candidate)
            for seq in sequences:
                if seq[0] is candidate:
                    seq.pop(0)
        return tuple(result)

    def _namespace(self, binding):
        binding = self._unalias(binding)
        if binding is None:
            return None
        if binding.python_module is not None:
            return self.module(binding.python_module)
        if binding.members is None:
            return None
        table = {}
        for cls in reversed(self._mro(binding) or (binding,)):
            table.update(cls.members)
        return table, tuple(name for name in table if not name.startswith("_"))

    def namespace(self, module, path=""):
        """Return source-known module or class members, not instance guesses."""
        record = self.module(module)
        if not path:
            return record
        for part in path.split("."):
            if record is None or not part:
                return None
            record = self._namespace(record[0].get(part))
        return record

    def attribute(self, module, name):
        path, _, attribute = name.rpartition(".")
        record = self.namespace(module, path)
        if record is not None:
            return record[0].get(attribute)
        return None
