"""Compiling Scheme source into a Python module.

A `Session` compiles successive sources into one module's globals. A source
is read whole, and then each top-level form is expanded, compiled, and run
before the next is expanded, because a form can define the macros, and import
the libraries, that the forms after it are written with.

A module's variables are its Python globals. Its syntax table is its
`_macro_` namespace, which `import` fills from the exporting module's
`__scheme_macros__`. A top-level `define-syntax` compiles to a call that
defines the macro again from its rules when the generated Python is
imported, so a library's macros survive the build cache.

An import shares a library's variable, as R7RS has it. A variable that the
library assigns is read from the library's globals each time. Any other is
copied into the importing module's globals, and `publish` replaces the
copies when the variable gets another value after all (see
`syntax.Binding`).

`ocotillo.libraries` finds the module of a library that's imported, and
compiles its source with `compile_library` when the cache has nothing current.
"""

from __future__ import annotations

import ast
import importlib
import importlib.util
import sys
from functools import partial
from pathlib import Path, PurePath
from types import ModuleType

from ocotillo import libraries, names
from ocotillo.lang import ir
from ocotillo.lang.emit import NO_COLUMN, Emitter
from ocotillo.lang.expand import (
    Expander,
    import_spec,
    source_text,
    written_definitions,
)
from ocotillo.lang.read import SourceReader, read_source
from ocotillo.lang.syntax import (
    EXPORTED_VARIABLES,
    IMPORTED_CONSTANTS,
    IMPORTED_HOMES,
    IMPORTED_VALUES,
    MISSING,
    Binding,
    ModuleEnv,
    list_items,
)
from ocotillo.runtime.pairs import Pair
from ocotillo.runtime.symbols import Symbol

DEFAULT_FILENAME = "<scheme>"


def main_module():
    """Replace `__main__` with a fresh module for Scheme top-level code."""
    module = ModuleType("__main__")
    sys.modules["__main__"] = module
    sys.path.insert(0, "")
    return module


# ---------------------------------------------------------------------------
# Libraries: names, import sets, and exports
# ---------------------------------------------------------------------------
#
# A Scheme library is a Python module that has `__scheme_exports__` (source
# name to value) and `__scheme_macros__` (source name to the attribute of its
# `_macro_` namespace). One that `define-library` made also has its
# `EXPORT_TABLE`. Any other Python module can be imported too: its public
# attributes are bound under their names with `-` for `_`.
#
# Specs are tuples of munged names and integers, as `expand.import_spec`
# makes them from the source.

IMPORT_SET_OPERATORS = {"only", "except", "rename", "prefix"}

# Module global of a library: the `Binding` of each variable it exports, by
# the name an importing module's variable gets.
EXPORT_TABLE = names.PRIVATE + "scheme_export_table"
# Module global of an importing module: its import sets of each library, by
# the library's module name, for `publish` to resolve again.
IMPORT_SETS = names.PRIVATE + "scheme_import_sets"


def _python_name(symbol):
    """The Python spelling of a module or attribute a Scheme name refers to."""
    return names.demunge(symbol).replace("-", "_")


def _public_names(module):
    """The names a bare Python-style import binds."""
    public = getattr(module, "__all__", None)
    if public is None:
        public = [name for name in dir(module) if not name.startswith("_")]
    return list(public)


def _library_module_name(spec):
    """The generated module name of the library `(part ...)`, if `spec` is one."""
    if not isinstance(spec, tuple) or not spec:
        return None
    if isinstance(spec[0], str) and names.restore_keyword(spec[0]) in IMPORT_SET_OPERATORS:
        return None
    return libraries.module_name(spec)


def library_module_name(spec):
    """Python module name for a library name or a bare Python module name."""
    if _library_module_name(spec) is not None:
        return libraries.find(spec).name
    if isinstance(spec, str):
        return _python_name(spec)
    raise SyntaxError("library names must be lists or identifiers")


def library_available(spec):
    """Whether an import of the library or Python module that `spec` names would find it."""
    if _library_module_name(spec) is not None:
        return libraries.available(spec)
    try:
        return importlib.util.find_spec(library_module_name(spec)) is not None
    except (ImportError, ValueError):
        return False


def _import_tables(spec, only=None, module=None):
    """The values and macros that a Scheme library or Python module provides, and the module.

    A variable of a library that `define-library` made is its `Binding`.
    Anything else is the value itself. `module` is the module where the
    caller has it already.
    """
    if module is not None:
        pass
    elif _library_module_name(spec) is not None:
        module = libraries.load(spec)
        if libraries.loading(module) and not hasattr(module, "__scheme_exports__"):
            raise ImportError(f"cyclic R7RS library import: {spec}")
    else:
        module = importlib.import_module(library_module_name(spec))
    value_exports = getattr(module, "__scheme_exports__", None)
    macro_exports = getattr(module, "__scheme_macros__", None)
    if only is not None and value_exports is None and macro_exports is None:
        # An explicit Python import uses attribute lookup, including private
        # names. Keep the requested spelling as the local Scheme binding.
        selected = {}
        for name in only:
            value = getattr(module, _python_name(name), MISSING)
            if value is not MISSING:
                selected[name] = value
        return selected, {}, module

    if value_exports is None:
        value_exports = {
            names.munge(name.replace("_", "-")): getattr(module, name)
            for name in _public_names(module)
        }
    else:
        table = vars(module).get(EXPORT_TABLE)
        if table is None:
            # A library that Python defines, such as `ocotillo.lang.core`.
            table = {names.munge(name): value for name, value in value_exports.items()}
        value_exports = table

    if macro_exports is None:
        macro_exports = {}
    else:
        macro_exports = {
            names.munge(name): getattr(module._macro_, macro_name)
            for name, macro_name in macro_exports.items()
        }
    return value_exports, macro_exports, module


def _import_bindings(spec, only, module, origins):
    values, macros, library = _import_tables(spec, only, module)
    if origins:
        # Carry the original binding through rename, prefix, and re-export.
        imported = {}
        for name, value in values.items():
            if isinstance(value, Binding):
                home = ModuleEnv.of(value.globals)
                origin = home.origins.get(value.name, (home, value.name))
            else:
                origin = (library, name)
            imported[name] = (value, origin)
        values = imported
    return values, macros, library


def _import_plan(spec, module=None, *, origins=False, provider=None):
    """The values and macros of one import set, keyed by local variable name, and the module.

    The values are as `_import_tables` has them. A source-analysis client
    may supply a metadata module instead of importing a runtime module.
    """
    def load(spec, only, module):
        if module is None and provider is not None:
            module = provider(spec, only)
            if module is None:
                raise ImportError(f"source unavailable for {spec!r}")
        return _import_bindings(spec, only, module, origins)

    if isinstance(spec, str) or _library_module_name(spec) is not None:
        return load(spec, None, module)

    if not isinstance(spec, tuple) or not spec:
        raise SyntaxError("import spec must be a module name or import set")

    operator = names.restore_keyword(spec[0])
    if operator not in IMPORT_SET_OPERATORS:
        raise SyntaxError(
            f"unknown R7RS library name or import-set operator: {names.demunge(operator)}"
        )
    if len(spec) < 2:
        raise SyntaxError(f"import set {names.demunge(operator)} requires a nested import set")

    if operator == "only" and isinstance(spec[1], str):
        value_exports, macro_exports, module = load(spec[1], spec[2:], module)
    else:
        value_exports, macro_exports, module = _import_plan(
            spec[1], module, origins=origins, provider=provider
        )

    def exported_name(identifier):
        if not isinstance(identifier, str):
            raise SyntaxError(f"{operator} import set takes identifiers, got {identifier!r}")
        source = names.demunge(identifier)
        name = names.munge(source)
        if name not in value_exports and name not in macro_exports:
            raise SyntaxError(f"{operator} import set has no binding for {source}")
        return name

    if operator == "only":
        selected = {exported_name(name) for name in spec[2:]}
        return (
            {name: value for name, value in value_exports.items() if name in selected},
            {name: value for name, value in macro_exports.items() if name in selected},
            module,
        )

    if operator == "except":
        excluded = {exported_name(name) for name in spec[2:]}
        return (
            {name: value for name, value in value_exports.items() if name not in excluded},
            {name: value for name, value in macro_exports.items() if name not in excluded},
            module,
        )

    if operator == "rename":
        replaced = set()
        renamed_values = {}
        renamed_macros = {}
        for clause in spec[2:]:
            if not isinstance(clause, tuple) or len(clause) != 2:
                raise SyntaxError("rename clauses must be (old new) pairs")
            old, new = clause
            old_name = exported_name(old)
            if not isinstance(new, str):
                raise SyntaxError("rename clauses must be (old new) pairs of identifiers")
            new_name = names.munge(names.demunge(new))
            replaced.add(old_name)
            if old_name in value_exports:
                renamed_values[new_name] = value_exports[old_name]
            if old_name in macro_exports:
                renamed_macros[new_name] = macro_exports[old_name]
        return (
            {name: value for name, value in value_exports.items() if name not in replaced}
            | renamed_values,
            {name: macro for name, macro in macro_exports.items() if name not in replaced}
            | renamed_macros,
            module,
        )

    if len(spec) != 3 or not isinstance(spec[2], str):
        raise SyntaxError("prefix import set must be (prefix import-set prefix-id)")
    prefix = names.demunge(spec[2])
    return (
        {
            names.munge(prefix + names.demunge(name)): value
            for name, value in value_exports.items()
        },
        {
            names.munge(prefix + names.demunge(name)): value
            for name, value in macro_exports.items()
        },
        module,
    )


# The module global that holds a module's `InteractionEnvironment`.
INTERACTION_ENVIRONMENT = names.PRIVATE + "scheme_interaction_environment"


class InteractionEnvironment:
    """An opaque Scheme specifier for a module's mutable top-level bindings."""

    def __init__(self, bindings: dict):
        self.bindings = bindings


class InteractionProcedure(partial):
    """A procedure with an implicit interaction environment supplied at import."""

    def bind(self, env):
        """Bind to this importer, including when a library re-exports the procedure."""
        key = INTERACTION_ENVIRONMENT
        environment = env.setdefault(key, InteractionEnvironment(env))
        return type(self)(self.func, environment)


def install_import(env, *specs):
    """Install the bindings of an `import` declaration into a module's globals.

    Every import set is resolved before any binding is installed.
    """
    plans = [(spec, _import_plan(spec, origins=True)) for spec in specs]
    _install_import_plans(env, plans)


def _install_import_plans(env, plans):
    """Install resolved import plans without loading any additional modules."""
    module = ModuleEnv.of(env)
    values = {}
    macros = {}
    libraries_imported = []
    for spec, (value_exports, macro_exports, library) in plans:
        values.update(value_exports)
        macros.update(macro_exports)
        if EXPORT_TABLE in vars(library):
            libraries_imported.append((library.__name__, spec))

    module_macros = module.macros
    imported = env.setdefault(IMPORTED_VALUES, {})
    homes = env.setdefault(IMPORTED_HOMES, {})
    constants = env.setdefault(IMPORTED_CONSTANTS, set())
    for name, (value, origin) in values.items():
        module.origins[name] = origin
        # What an earlier import said of the name no longer holds.
        constant = True
        binding = None
        if value.__class__ is Binding:
            binding = value
            value = binding.globals[binding.name]
            constant = binding.constant
        if binding is not None and binding.assigned:
            homes[name] = binding
        elif homes:
            homes.pop(name, None)
        if constant:
            constants.add(name)
        else:
            constants.discard(name)
        if isinstance(value, InteractionProcedure):
            value = value.bind(env)
        env[name] = value
        imported[name] = value
        # The newest binding of a name is the one it has.
        if name not in macros:
            module_macros.pop(name, None)
    module_macros.update(macros)
    if libraries_imported:
        import_sets = env.setdefault(IMPORT_SETS, {})
        for name, spec in libraries_imported:
            import_sets.setdefault(name, {})[spec] = None


def install_library_exports(env, specs, assigned=()):
    """Register the exports that end a module's `define-library`.

    Each spec is a source name, or `("rename", internal, external)`.
    `assigned` has the names of the exported variables that the library's
    source assigns.

    A module that has exports already is a library being loaded again, so
    the modules that imported it get its new values.
    """
    module_macros = ModuleEnv.of(env).macros
    homes = env.get(IMPORTED_HOMES, {})
    constants = env.get(IMPORTED_CONSTANTS, ())
    before = env.get("__scheme_exports__") if EXPORT_TABLE in env else None
    value_exports = {}
    macro_exports = {}
    table = {}
    # The variables of the library's own, by name.
    variables = {}
    for spec in specs:
        if isinstance(spec, str):
            internal_source = external_source = names.demunge(spec)
        elif isinstance(spec, tuple) and len(spec) == 3 and spec[0] == "rename":
            internal_source, external_source = names.demunge(spec[1]), names.demunge(spec[2])
        else:
            raise SyntaxError("export specs must be identifiers or (rename internal external)")
        internal_name = names.munge(internal_source)
        if internal_name in module_macros:
            macro_exports[external_source] = internal_name
        elif internal_name in env:
            value_exports[external_source] = env[internal_name]
            # A variable that an import shares is the other library's.
            binding = homes.get(internal_name)
            if binding is None:
                shared = internal_name in assigned
                binding = variables[internal_name] = Binding(
                    env,
                    internal_name,
                    assigned=shared,
                    constant=internal_name in constants and not shared,
                )
            table[names.munge(external_source)] = binding
        else:
            raise NameError(f"cannot export unbound identifier: {internal_source}")
    env["__scheme_macros__"] = macro_exports
    env[EXPORT_TABLE] = table
    env[EXPORTED_VARIABLES] = variables
    if before is None:
        env["__scheme_exports__"] = value_exports
    else:
        # What the importing modules have, for `publish` to replace.
        env["__scheme_exports__"] = {
            name: before.get(name, value) for name, value in value_exports.items()
        }
        publish(env)


def publish(env):
    """Give the modules that import a library the values its variables have now.

    The Python generated for an assignment or a definition calls this where
    importing modules have copies of the variable (see `syntax.Binding`).

    A module that has defined its variable since keeps what it has. A
    library that exports a copy passes the new value on.
    """
    table = env.get(EXPORT_TABLE)
    name = env.get("__name__")
    library = sys.modules.get(name)
    # The modules that import a library are known by its module's name.
    if not table or library is None or vars(library) is not env:
        return
    exports = env["__scheme_exports__"]
    # Each variable with a new value, and the value that importers have.
    changed = {}
    for external_source, old in exports.items():
        binding = table[names.munge(external_source)]
        value = binding.value()
        if value is not old:
            changed[binding] = old
            exports[external_source] = value
    if not changed:
        return
    for importer in list(ModuleEnv.instances):
        globals = importer.globals
        import_sets = globals.get(IMPORT_SETS, {}).get(name)
        if not import_sets:
            continue
        replaced = False
        for spec in import_sets:
            try:
                values = _import_plan(spec, library)[0]
            except SyntaxError:
                # The library no longer exports a name of the import set.
                continue
            for local, binding in values.items():
                old = changed.get(binding, MISSING)
                if old is not MISSING and globals.get(local, MISSING) is old:
                    globals[local] = globals[IMPORTED_VALUES][local] = binding.value()
                    replaced = True
        if replaced:
            publish(globals)


# ---------------------------------------------------------------------------
# Compiling
# ---------------------------------------------------------------------------


class Unit:
    """One compiled top-level form: its Python source and code object."""

    __slots__ = ("tree", "code", "_python")

    def __init__(self, tree, code):
        self.tree = tree
        self.code = code
        self._python = None

    @property
    def python(self):
        if self._python is None:
            self._python = "" if self.tree is None else ast.unparse(self.tree)
        return self._python


class Session:
    """A compiler for successive sources evaluated in one module's globals."""

    def __init__(self, env=None, *, filename=None, qualname=None, source_locations=False):
        if env is None:
            env = {"__name__": qualname or "__main__"}
        self.env = env
        self.filename = filename
        self.source_locations = source_locations
        self.module = ModuleEnv.of(env)
        self._emitter = Emitter(self.module)
        self._evaluation_emitter = Emitter(self.module, immediate=True)

    def bootstrap(self, *, import_base=True):
        """Give the module the syntax a source file starts with."""
        if import_base:
            self.run("(import (scheme base))", "<scheme-imports>")

    def run(self, source, filename=None):
        """Compile a source text, evaluating each form before compiling the next.

        Returns the Python it compiled to.
        """
        if filename is not None:
            self.filename = str(filename)
            self.env["__file__"] = str(filename)
        return _execute(self.units(source), self.env)

    def execute(self, source, filename=None):
        """Evaluate a source text, reading each form after running the one before.

        That's `load`: the forms before a read error take effect.
        """
        if filename is not None:
            self.filename = str(filename)
        reader = SourceReader(source, self.filename)
        for unit in self._compile(reader, reader):
            exec(unit.code, self.env)

    def evaluate(self, datum):
        """Evaluate a datum as a top-level form and return its value.

        The datum is what the reader makes of source text, so this is `eval`.
        A definition has no value.
        """
        emitter = self._emitter
        emitter.locate = None
        filename = self.filename or "<eval>"

        def value(node):
            return self._value(node, filename)

        expander = Expander(self.module, filename=self.filename, evaluate=value)
        result = None
        for node in expander.toplevel(datum):
            if node.__class__ in _DECLARATIONS:
                self._run(emitter.statements(node), filename, emitter)
                result = None
            else:
                result = value(node)
        return result

    def _run(self, statements, filename, emitter):
        try:
            code = _code(ast.Module(statements, []), filename, "exec", 1)
        except BaseException:
            emitter.discard()
            raise
        exec(code, self.env)

    def _value(self, node, filename):
        """Evaluate a node while compiling, as a macro's procedure is."""
        statements, expression = self._evaluation_emitter.expression(node)
        # The definitions the expression needs: its constants and procedures.
        self._run(statements, filename, self._evaluation_emitter)
        return eval(_code(ast.Expression(expression), filename, "eval", 1), self.env)

    def units(self, source, filename=None, mode="exec", name=None):
        """Yield each top-level form compiled. The caller runs one before the next.

        The whole text is read first, so incomplete input raises before any
        form has had an effect.
        """
        if filename is not None:
            self.filename = str(filename)
        reader = SourceReader(source, self.filename)
        return self._compile(list(reader), reader, mode, name)

    def _compile(self, forms, reader, mode="exec", name=None):
        emitter = self._emitter
        emitter.locate = reader.position
        module = self.module
        filename = self.filename or DEFAULT_FILENAME
        evaluate = lambda node: self._value(node, filename)
        if self.source_locations:
            from ocotillo.lang.debug_source import SourceExpander

            expander = SourceExpander(
                module, reader, filename=self.filename, evaluate=evaluate,
            )
        else:
            expander = Expander(
                module, filename=self.filename, positions=reader.positions, evaluate=evaluate,
            )
        outer = module.upcoming
        whole = forms.__class__ is list
        if whole:
            module.upcoming = written_definitions(forms, dict(outer))
        try:
            for form in forms:
                location = reader.location(form) if form.__class__ is Pair else None
                line = location[0] if location else 1
                expander.offset = None
                # Whether the form's last node so far left a value to echo.
                value = False
                try:
                    for node in expander.toplevel(form):
                        unit_filename, unit_line = filename, line
                        if self.source_locations:
                            unit_reader, offset = expander.resolve(node.pos)
                            unit_filename = unit_reader.filename or filename
                            if offset is not None:
                                unit_line = unit_reader.position(offset)[0]
                            emitter.locate = partial(expander.locate, unit_reader)
                        statements = emitter.statements(node)
                        tree = ast.Module(statements, [])
                        value = (
                            mode == "single"
                            and bool(statements)
                            and statements[-1].__class__ is ast.Expr
                        )
                        if value:
                            # A form echoes one value, its last node's, and
                            # that isn't known until the nodes before it ran.
                            kept = ast.Assign(
                                [ast.Name(_ECHO, ast.Store())], statements[-1].value
                            )
                            run = ast.Module([*statements[:-1], ast.copy_location(kept, statements[-1])], [])
                        else:
                            run = tree
                        try:
                            code = _code(run, name or unit_filename, "exec", unit_line)
                        except BaseException:
                            emitter.discard()
                            raise
                        yield Unit(tree, code)
                    if value:
                        yield Unit(None, _ECHO_CODE)
                except SyntaxError as error:
                    if error.lineno is None and self.filename:
                        offset = expander.offset
                        error_reader = reader
                        if self.source_locations:
                            error_reader, offset = expander.resolve(offset)
                        where = error_reader.position(offset) if offset is not None else location
                        if where:
                            error.filename = error_reader.filename or self.filename
                            error.lineno, error.offset = where
                            error.text = error_reader.line(where[0])
                    raise
                finally:
                    # A recorded position is good while its list is alive.
                    if not whole:
                        reader.forget()
                        if self.source_locations:
                            expander.forget_includes()
        finally:
            module.upcoming = outer
            reader.forget()
            if self.source_locations:
                expander.forget_includes()
                emitter.locate = reader.position


# Where an interactive form's value is kept until the form has finished, and
# the code that echoes it then.
_ECHO = names.PRIVATE + "scheme_echo"
_ECHO_CODE = compile(
    f"__import__('sys').displayhook(__import__('builtins').globals().pop({_ECHO!r}))",
    "<scheme-echo>",
    "exec",
)

# Top-level nodes that are run for their effect on the module.
_DECLARATIONS = frozenset({ir.Define, ir.DefineSyntax, ir.Import, ir.Exports})


def _execute(units, env):
    """Run each compiled form before the next is compiled. Returns their Python."""
    python = []
    for unit in units:
        exec(unit.code, env)
        python.append(unit.python)
    return "\n\n".join(python) + "\n" if python else ""


def _code(tree, filename, mode, line):
    """Compile a syntax tree. A node without a source line of its own gets `line`."""
    for node in [tree.body] if mode == "eval" else tree.body:
        if not hasattr(node, "lineno"):
            node.lineno = node.end_lineno = line
            node.col_offset = node.end_col_offset = NO_COLUMN
    ast.fix_missing_locations(tree)
    return compile(tree, filename, mode)


def transpile_scheme_file(path, package=None, output_dir=None):
    """Compile one Scheme source file to a Python module next to it or in `output_dir`.

    Compilation evaluates the file's top-level forms, since its macros and
    imports affect the forms after them, so a module should define a procedure
    to run rather than run at top level.

    The forms are evaluated in the module of that name in `sys.modules`, which
    is created if there is none. So the compiled module can be imported right
    away, and compiling a module again replaces its definitions in place.
    """
    path = Path(path).resolve(strict=True)
    qualname = f"{package or ''}{'.' if package else ''}{PurePath(path.name).stem}"
    module = ModuleType(qualname)
    module.__package__ = qualname.rpartition(".")[0]
    if qualname != "__main__":
        module = sys.modules.setdefault(qualname, module)
    env = vars(module)
    # While it's compiled, the module's `__file__` is the source, which
    # `include` resolves against.
    env["__file__"] = str(path)
    session = Session(env, filename=str(path), qualname=qualname)
    # What an earlier compilation defined isn't known to be what this one will.
    session.module.defined.clear()
    with libraries.recording() as record:
        python = session.run(source_text(path))
    if output_dir is None:
        py = path.with_suffix(".py")
    else:
        py = Path(output_dir).resolve() / f"{path.stem}.py"
    # In the build directory, this is the library's cache entry from now on.
    libraries.note_transpiled(qualname, py, path, python, record)
    env["__file__"] = str(py)
    # A finder may have listed the directory before the module was in it.
    importlib.invalidate_caches()
    return py


def evaluate_scheme_file(path, env):
    """Read, compile, and execute successive forms in the given Scheme globals."""
    path = Path(path).resolve(strict=True)
    Session(env).execute(source_text(path), str(path))


def compile_library(module, path, declaration=None, *, source_locations=False):
    """Compile a library's source in `module`'s namespace. Returns the Python it makes.

    While it's compiled, the module's `__file__` is the source, which
    `include` resolves against. `declaration` is the library name the source
    has to declare, for a file that was found by that name.
    """
    env = vars(module)
    env["__file__"] = str(path)
    session = Session(
        env, filename=str(path), qualname=module.__name__, source_locations=source_locations,
    )
    reader = SourceReader(source_text(path), str(path))
    forms = list(reader)
    if declaration is not None:
        declared = None
        if len(forms) == 1 and forms[0].__class__ is Pair:
            try:
                head, name, *_ = list_items(forms[0])
                if getattr(head, "name", None) == "define-library":
                    declared = import_spec(name)
            except (SyntaxError, ValueError):
                pass
        if declared is None or declared != tuple(declaration):
            raise ImportError(f"{path} must declare the requested R7RS library")
    return _execute(session._compile(forms, reader), env)


def entry_libraries(path):
    """Yield `(spec, declared)` for each library that a source file names.

    `declared` is true for a library the file defines and false for one it
    imports. The file is read and not evaluated, so this finds the import
    declarations of a program and of a `define-library`, and not an import
    that a macro or a `begin` would make.
    """

    def imported(sets):
        for spec in map(import_spec, sets):
            while (
                isinstance(spec, tuple)
                and len(spec) > 1
                and isinstance(spec[0], str)
                and names.restore_keyword(spec[0]) in IMPORT_SET_OPERATORS
            ):
                spec = spec[1]
            if _library_module_name(spec) is not None:
                yield spec, False

    # The ids of the `cond-expand` declarations being read, each in the one before.
    inside = set()

    def declared(declarations):
        for declaration in declarations:
            if declaration.__class__ is Pair and declaration.car.__class__ is Symbol:
                body = list_items(declaration.cdr)
                if declaration.car.name == "import":
                    yield from imported(body)
                elif declaration.car.name == "cond-expand":
                    if id(declaration) in inside:
                        raise SyntaxError("a cond-expand declaration can't be a part of itself")
                    inside.add(id(declaration))
                    for clause in body:
                        if clause.__class__ is Pair:
                            yield from declared(list_items(clause.cdr))
                    inside.discard(id(declaration))

    for form in read_source(Path(path).read_text("utf8"), str(path)):
        if form.__class__ is Pair and form.car.__class__ is Symbol:
            body = list_items(form.cdr)
            if form.car.name == "import":
                yield from imported(body)
            elif form.car.name == "define-library" and body:
                yield import_spec(body[0]), True
                yield from declared(body[1:])
