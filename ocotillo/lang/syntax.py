"""Identifiers and the compile-time environments that give them meaning.

An identifier is a `Symbol` as the reader made it, or an `Alias` that a macro
expansion introduced. Hygiene is renaming with explicit environments (the
syntactic-closure approach): each expansion has a `Mark` that remembers the
environment the macro was defined in, and every symbol the macro's template
inserts becomes an `Alias` of that symbol under that mark.

- A binding form that binds an alias binds that alias, so it can't capture a
  variable the macro's caller wrote with the same spelling.
- An alias that nothing binds means what its symbol means where the macro was
  defined, whatever the caller has bound to that spelling.
- Where an identifier is data (`quote`, a `case` label, a keyword name), the
  alias is stripped, leaving the symbol as written.

An environment is a chain of `Env` frames ending in a `ModuleEnv`, which
stands for a Python module: its globals are the variables, and its `_macro_`
namespace is the syntax table that `import` fills.

An identifier can have dots in it. In a module that imports `dot-syntax` from
`(scheme python)`, three spellings reach into Python:

    module.path..name.attribute   a name in a Python module
    (.method object argument ...) a method call
    object.attribute              an attribute of a variable

The choice belongs to the module whose source has the name (`written_in`), so
a macro's template keeps it wherever the macro is used.
"""

from __future__ import annotations

import itertools
import math
import sys
import weakref
from dataclasses import dataclass
from types import SimpleNamespace

from ocotillo import names
from ocotillo.runtime.pairs import Pair
from ocotillo.runtime.symbols import Symbol, intern
from ocotillo.runtime.text import Character, MutableString

MISSING = object()

# ---------------------------------------------------------------------------
# Identifiers
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SourceSpan:
    """A written identifier's half-open range, in Unicode code points."""

    file: str | None
    start: int
    end: int
    line: int
    column: int


@dataclass(frozen=True, slots=True, eq=False)
class WrittenIdentifier:
    """Optional compiler-only syntax, never a Scheme runtime Symbol.

    Equality and hashing match the interned spelling, not the source span.
    Hygiene still belongs to Alias and Mark; this object adds no scope rules.
    """

    symbol: Symbol
    span: SourceSpan

    @property
    def name(self):
        return self.symbol.name

    def __str__(self):
        return str(self.symbol)

    def __hash__(self):
        return hash(self.symbol)

    def __eq__(self, other):
        if type(other) is WrittenIdentifier:
            other = other.symbol
        if isinstance(other, str):
            return self.symbol == other
        return NotImplemented


def plain_identifier_q(datum):
    kind = type(datum)
    return kind is Symbol or kind is WrittenIdentifier


def identifier_span(identifier):
    """The written occurrence under any hygienic aliases, if retained."""
    while type(identifier) is Alias:
        identifier = identifier.symbol
    return identifier.span if type(identifier) is WrittenIdentifier else None


def occurrence_key(identifier):
    """Cache by occurrence when annotated; otherwise use the old binding key.

    The caches retain the Alias and its input for their entire lifetime, so
    the identity cannot be reused while the entry is live.
    """
    if type(identifier) is not Symbol and identifier_span(identifier) is not None:
        return (WrittenIdentifier, id(identifier))
    return identifier


class Mark:
    """Lexical context plus the identity of the expansion introducing a name.

    Marks with the same color introduce matching binders, even when their
    syntax templates were written in different lexical environments. A neutral
    mark (color None) records only the lexical context of written syntax.
    """

    __slots__ = ("env", "color")

    def __init__(self, env, color=MISSING):
        self.env = env
        self.color = object() if color is MISSING else color


class Alias:
    """`symbol` as a macro expansion introduced it.

    Two aliases of one symbol from one expansion are the same identifier.
    """

    __slots__ = ("symbol", "mark", "binding_key", "_hash")

    def __init__(self, symbol, mark):
        self.symbol = symbol
        self.mark = mark
        kind = type(symbol)
        key = (symbol.binding_key if kind is Alias else
               symbol.symbol if kind is WrittenIdentifier else symbol)
        self.binding_key = key if mark.color is None else (key, mark.color)
        self._hash = hash(self.binding_key)

    def __eq__(self, other):
        return other.__class__ is Alias and self.binding_key == other.binding_key

    def __hash__(self):
        return self._hash

    def __repr__(self):
        return f"#<alias {root(self).name}>"


def identifier_q(datum):
    kind = datum.__class__
    return kind is Symbol or kind is Alias or kind is WrittenIdentifier


def root(identifier):
    """The symbol an identifier was written as."""
    while identifier.__class__ is Alias:
        identifier = identifier.symbol
    return identifier.symbol if type(identifier) is WrittenIdentifier else identifier


class Shared(Exception):
    """A walk of a datum as a tree came to one of its pairs or vectors again.

    A literal can have a part more than once, and can have itself as a part
    (R7RS 2.4), so a walk that follows every pair has to notice. It keeps
    the ids of the pairs and vectors it has been to and raises this at one
    it meets twice, for its caller to start over with `copy_graph`.
    """


def copy_graph(datum, leaf, copies=None, known=None):
    """A copy of `datum` with `leaf(part)` for each part that isn't a pair or a vector.

    The copy has the shape of `datum`: a part that `datum` has twice is one
    object in the copy too, and a cycle is a cycle. `copies` gets
    `(copy, original)` under the id of each pair and vector copied.
    `known(part)` can return what stands for a pair or a vector, or None for
    it to be copied.
    """
    if copies is None:
        copies = {}

    def copy(node):
        kind = node.__class__
        if kind is Pair:
            first = last = None
            while node.__class__ is Pair:
                made = copies.get(id(node))
                if made is not None:
                    made = made[0]
                    found = True
                else:
                    made = known(node) if known is not None else None
                    found = made is not None
                    if not found:
                        made = Pair(None, ())
                    copies[id(node)] = (made, node)
                if last is None:
                    first = made
                else:
                    last.cdr = made
                if found:
                    return first
                last = made
                made.car = copy(node.car)
                node = node.cdr
            last.cdr = copy(node)
            return first
        if kind is list:
            made = copies.get(id(node))
            if made is not None:
                return made[0]
            made = known(node) if known is not None else None
            if made is not None:
                copies[id(node)] = (made, node)
                return made
            made = []
            copies[id(node)] = (made, node)
            for item in node:
                made.append(copy(item))
            return made
        return leaf(node)

    return copy(datum)


def shared_parts(datum):
    """`(index, part)` for each pair and vector that `datum` has more than once, by id.

    They are the parts that `write-shared` would give a datum label.
    """
    seen = set()
    shared = {}
    stack = [datum]
    while stack:
        node = stack.pop()
        kind = node.__class__
        if kind is Pair or kind is list:
            key = id(node)
            if key in seen:
                if key not in shared:
                    shared[key] = (len(shared), node)
            else:
                seen.add(key)
                if kind is Pair:
                    stack.append(node.cdr)
                    stack.append(node.car)
                else:
                    stack.extend(node)
    return shared


def cyclic_q(datum):
    """Whether `datum` has itself as a part of one of its parts."""
    active = set()
    done = set()

    def visit(node):
        walked = []
        try:
            while node.__class__ is Pair or node.__class__ is list:
                key = id(node)
                if key in active:
                    return True
                if key in done:
                    break
                active.add(key)
                walked.append(key)
                if node.__class__ is list:
                    return any(visit(item) for item in node)
                if visit(node.car):
                    return True
                node = node.cdr
            return False
        finally:
            active.difference_update(walked)
            done.update(walked)

    return visit(datum)


def part_of_itself_q(datum):
    """Whether the pair or vector `datum` is a part of one of its own parts."""
    seen = set()
    stack = [datum.car, datum.cdr] if datum.__class__ is Pair else list(datum)
    while stack:
        node = stack.pop()
        kind = node.__class__
        if kind is Pair or kind is list:
            if node is datum:
                return True
            if id(node) not in seen:
                seen.add(id(node))
                if kind is Pair:
                    stack.append(node.car)
                    stack.append(node.cdr)
                else:
                    stack.extend(node)
    return False


def strip(datum):
    """`datum` as data: remove lexical context and written source spans."""
    kind = datum.__class__
    if kind is Alias or kind is WrittenIdentifier:
        return root(datum)
    if kind is Pair or kind is list:
        try:
            return _strip(datum, set())
        except Shared:
            return copy_graph(datum, _strip_leaf)
    return datum


def _strip_leaf(datum):
    return root(datum) if identifier_q(datum) else datum


def _strip(datum, seen):
    """`strip` for a datum that no pair or vector is in twice, which `seen` tells."""
    kind = datum.__class__
    if kind is Alias or kind is WrittenIdentifier:
        return root(datum)
    if kind is Pair:
        items = []
        changed = False
        node = datum
        while node.__class__ is Pair:
            if id(node) in seen:
                raise Shared
            seen.add(id(node))
            item = _strip(node.car, seen)
            changed = changed or item is not node.car
            items.append(item)
            node = node.cdr
        tail = _strip(node, seen)
        if not changed and tail is node:
            return datum
        for item in reversed(items):
            tail = Pair(item, tail)
        return tail
    if kind is list:
        if id(datum) in seen:
            raise Shared
        seen.add(id(datum))
        items = [_strip(item, seen) for item in datum]
        if all(new is old for new, old in zip(items, datum)):
            return datum
        return items
    return datum


def source(datum):
    """`datum` in source notation, for messages."""
    from ocotillo.runtime.printer import write_string

    return write_string(strip(datum))


def list_items(datum, what="form"):
    """The elements of a proper list. A circular list isn't one."""
    items = []
    # A pair of the list, a power of two of them back: where a walk along a
    # circular list comes to again. Only a literal can be circular (R7RS
    # 2.4), and what's read here is the program.
    mark = None
    limit = 32
    while datum.__class__ is Pair:
        items.append(datum.car)
        datum = datum.cdr
        if datum is mark:
            raise SyntaxError(f"{what} can't be a circular list")
        if len(items) == limit:
            mark = datum
            limit += limit
    if not (datum.__class__ is tuple and not datum):
        raise SyntaxError(f"{what} must be a proper list")
    return items


def list_parts(datum, what="form"):
    """The elements of a list that needn't be a proper one, and what it ends with.

    `(a b . c)` gives `[a, b]` and `c`, and a proper list gives `()` for its
    end. A circular list is a syntax error, as in `list_items`.
    """
    items = []
    mark = None
    limit = 32
    while datum.__class__ is Pair:
        items.append(datum.car)
        datum = datum.cdr
        if datum is mark:
            raise SyntaxError(f"{what} can't be a circular list")
        if len(items) == limit:
            mark = datum
            limit += limit
    return items, datum


def scheme_list(items, tail=()):
    for item in reversed(items):
        tail = Pair(item, tail)
    return tail


def null_q(datum):
    return datum.__class__ is tuple and not datum


# ---------------------------------------------------------------------------
# Python interop spellings
# ---------------------------------------------------------------------------


def interop(spelling):
    """How an identifier's spelling reaches Python under the dot syntax, if it does.

    Returns `("python", module, [attribute, ...])` for `module..attribute`,
    `("method", name)` for `.name`, `("attribute", base, [attribute, ...])`
    for `base.attribute`, or None.
    """
    if "." not in spelling or not spelling.strip("."):
        return None
    if ".." in spelling:
        module, _, path = spelling.partition("..")
        attributes = path.split(".")
        if module and not module.startswith(".") and all(attributes):
            return "python", module, attributes
        return None
    if spelling[0] == ".":
        return ("method", spelling[1:]) if "." not in spelling[1:] else None
    base, *attributes = spelling.split(".")
    if base and all(attributes):
        return "attribute", base, attributes
    return None


# ---------------------------------------------------------------------------
# Environments
# ---------------------------------------------------------------------------


class Global:
    """A variable of a module: one of its Python globals."""

    __slots__ = ("module", "name")

    def __init__(self, module, name):
        self.module = module
        self.name = name

    def value(self):
        """The variable's value now, during compilation, or `MISSING`."""
        return self.module.globals.get(self.name, MISSING)


class Env:
    """One lexical frame: identifiers bound to variables or local macros.

    A frame that isn't `local` only has macros (`let-syntax`, or a `begin`
    outside any body), so definitions in it belong to the scope around it.

    `parameters` is None, or what a `syntax-parameterize` form gave its body:
    the transformer each syntax parameter it adjusts has there.
    """

    __slots__ = ("parent", "bindings", "local", "parameters", "definitions")

    def __init__(self, parent, local=True):
        self.parent = parent
        self.bindings = {}
        self.local = local
        self.parameters = None
        self.definitions = None

    def define_macro(self, identifier, macro, spec, recursive):
        self.bind(identifier, macro)
        if self.definitions is None:
            self.definitions = []
        self.definitions.append((identifier, spec, recursive))

    def get(self, identifier):
        return self.bindings.get(identifier)

    def bind(self, identifier, binding):
        self.bindings[identifier] = binding


def module_of(env):
    """The module environment that `env` is in."""
    while env.__class__ is Env:
        env = env.parent
    return env


def written_in(identifier, module):
    """The environment of the module whose source has `identifier`.

    That's `module`, where the form being expanded is, unless a macro's
    template wrote the identifier.
    """
    env = None
    while identifier.__class__ is Alias:
        env = identifier.mark.env
        identifier = identifier.symbol
    return module_of(env) or module


def module_level(env):
    """Whether a definition in `env` defines a module variable."""
    while env.__class__ is Env:
        if env.local:
            return False
        env = env.parent
    return True


class Binding:
    """A variable that a library exports: `name` in the globals of its module.

    R7RS has an import share the library's binding. What that takes depends
    on who can assign the variable:

    - `assigned`: the library's own source does, with `set!`. A module that
      imports the variable reads the library's each time.
    - `constant`: nobody can. An import gave the library the value from
      Python, so it's no Scheme variable anywhere. Only a call of one of
      these can compile to a Python operator.
    - Neither: the library defines it and doesn't assign it. An importing
      module has a copy, which `module.publish` replaces after one of the
      assignments that are left: by a use of a macro in another module, by
      source evaluated in the library's module later, or by loading the
      library again.
    """

    __slots__ = ("globals", "name", "assigned", "constant")

    def __init__(self, globals, name, assigned=False, constant=False):
        self.globals = globals
        self.name = name
        self.assigned = assigned
        self.constant = constant

    @property
    def module(self):
        """The name of the module that has the variable."""
        return self.globals["__name__"]

    def value(self):
        """The variable's value now, or `MISSING`."""
        return self.globals.get(self.name, MISSING)


ENVIRONMENT = names.PRIVATE + "scheme_environment"
MACROS = "_macro_"
# Module globals recording what imports installed. The first has each name's
# value, so the compiler can tell an imported binding from a definition. The
# second has the `Binding` of each name that is a variable its library
# assigns. The third has the names whose values came from Python.
IMPORTED_VALUES = names.PRIVATE + "scheme_imported"
IMPORTED_HOMES = names.PRIVATE + "scheme_imported_homes"
IMPORTED_CONSTANTS = names.PRIVATE + "scheme_imported_constants"
# Module global of a library: the `Binding` of each variable of its own that
# it exports, by the variable's name.
EXPORTED_VARIABLES = names.PRIVATE + "scheme_exported_variables"


class ModuleEnv:
    """The top-level environment of one Python module.

    A symbol always has a meaning here: the macro or core form the module's
    syntax table has for it, else the module's variable of that name, bound
    or not. `boot` is the syntax every module starts with (`import` and
    `define-library`), which a module's own bindings shadow.
    """

    parent = None
    local = False
    boot: dict = {}
    # Every module environment there is, for `module.publish` to go through.
    instances = weakref.WeakSet()

    def __init__(self, globals):
        self.globals = globals
        self.instances.add(self)
        # The module's variables that its source assigns with `set!`, and
        # whether a `define-library` of the module is being compiled.
        self.assigned = set()
        self.declaring = False
        # Original bindings of imported variables, including renamed imports.
        self.origins = {}
        # Top-level definitions of identifiers that a macro introduced. Each
        # has a variable of its own, under a fresh name.
        self.aliases = {}
        self.introduced = {}
        # How many top-level forms have been compiled, and which of them made
        # each top-level definition.
        self.form = 0
        self.defined = {}
        # How many definitions of each name the rest of the source being
        # compiled has, as far as its text shows.
        self.upcoming = {}
        self.serial = itertools.count(1)

    @classmethod
    def of(cls, globals):
        """The environment of the module with these globals."""
        env = globals.get(ENVIRONMENT)
        if env is None:
            env = globals[ENVIRONMENT] = cls(globals)
        if MACROS not in globals:
            globals[MACROS] = SimpleNamespace()
        return env

    @property
    def name(self):
        return self.globals.get("__name__", "__main__")

    @property
    def macros(self):
        return vars(self.globals[MACROS])

    def get(self, identifier):
        if identifier.__class__ is Alias:
            name = self.aliases.get(identifier)
            if name is None:
                return None
            return self.macros.get(name) or Global(self, name)
        name = names.rename_keyword(str(identifier))
        macro = self.macros.get(name)
        if macro is not None:
            return macro
        if identifier in self.boot and name not in self.globals:
            return self.boot[identifier]
        return Global(self, name)

    def binds(self, syntax):
        """Whether the module has `syntax`, under any name."""
        return syntax in self.macros.values()

    def introduce(self, alias):
        """The module variable for a macro-introduced identifier defined at top level."""
        name = self.aliases.get(alias)
        if name is None:
            stem = names.rename_keyword(str(root(alias)))
            while True:
                name = f"{names.INTRODUCED_PREFIX}{next(self.serial)}_{stem}"
                if name not in self.globals and name not in self.introduced:
                    break
            self.aliases[alias] = name
            self.introduced[name] = alias
        return name

    def known_value(self, name):
        """The value the variable `name` is sure to have, or `MISSING`.

        That's the value it has now, during compilation, if a Scheme `import`
        gave it or an earlier top-level form of this source defined it: each
        top-level form is evaluated before the next is compiled. Any other
        name may yet be defined, or is being redefined by this form. So may
        one that a later form of the source defines, such as a program's own
        `even?` after it imported the library's.
        """
        value = self.globals.get(name, MISSING)
        if value is MISSING or name in self.upcoming:
            return MISSING
        form = self.defined.get(name)
        if form is not None:
            return value if form < self.form else MISSING
        if self.globals.get(IMPORTED_VALUES, {}).get(name, MISSING) is value:
            # A variable that its library assigns has no sure value.
            return MISSING if self.home(name) is not None else value
        return MISSING

    def home(self, name):
        """The library's variable that the module's variable `name` is, or None.

        It's one where an import gave the module a variable that the library
        assigns, and the module hasn't defined the name since.
        """
        homes = self.globals.get(IMPORTED_HOMES)
        return homes.get(name) if homes else None

    def constant(self, name):
        """Whether no Scheme code can change the value of the variable `name`.

        None can where an import gave the module a value from Python under
        the name, which R7RS doesn't let the module assign, and the module
        hasn't defined or assigned the name anyway.
        """
        return name in self.globals.get(IMPORTED_CONSTANTS, ()) and name not in self.assigned

    def own(self, name):
        """Note that the module defines the variable `name` itself.

        The name is no longer a macro, a variable that an import shared with
        a library, or a value from Python. Returns whether it was one.
        """
        globals = self.globals
        self.origins.pop(name, None)
        found = self.macros.pop(name, None) is not None
        homes = globals.get(IMPORTED_HOMES)
        if homes and homes.pop(name, None) is not None:
            found = True
        constants = globals.get(IMPORTED_CONSTANTS)
        if constants and name in constants:
            constants.discard(name)
            found = True
        return found

    def has_copies(self, name):
        """Whether importing modules may have copies of the variable `name`.

        They may of a variable that the module exports as a library and that
        its source, as it was when the exports were made, doesn't assign.
        """
        if self.declaring:
            return False
        exported = self.globals.get(EXPORTED_VARIABLES)
        binding = exported.get(name) if exported else None
        return binding is not None and not binding.assigned


class FreshEnv(ModuleEnv):
    """The private unbound names of a generated identifier."""

    def __init__(self):
        super().__init__({})
        self.globals[MACROS] = SimpleNamespace()

    def get(self, identifier):
        return None if isinstance(identifier, Alias) else Global(self, str(identifier))


def lookup(identifier, env):
    """What `identifier` means in `env`: a variable, a macro, or a core form."""
    while True:
        frame = env
        while frame is not None:
            binding = frame.get(identifier)
            if binding is not None:
                return binding
            frame = frame.parent
        # Only an alias gets here. Nothing bound it, so it means what its
        # symbol means where its macro was defined.
        env = identifier.mark.env
        identifier = identifier.symbol


def same_binding(first, first_env, second, second_env):
    """Whether two identifiers mean the same thing (`free-identifier=?`)."""
    a = lookup(first, first_env)
    b = lookup(second, second_env)
    if a.__class__ is Global:
        if b.__class__ is not Global:
            return False
        if a.module is b.module and a.name == b.name:
            return True
        if isinstance(a.module, FreshEnv) or isinstance(b.module, FreshEnv):
            return False
        if (a.value() is MISSING and b.value() is MISSING
                and a.name not in a.module.upcoming and b.name not in b.module.upcoming):
            return a.name == b.name
        return (a.module.origins.get(a.name, (a.module, a.name))
                == b.module.origins.get(b.name, (b.module, b.name)))
    return a is b


# ---------------------------------------------------------------------------
# Data that survive in generated Python
# ---------------------------------------------------------------------------
#
# A top-level macro has to exist again when the module's generated Python is
# imported from the build cache, so its rules are written into that Python as
# a literal. Lists become tuples and symbols become strings. Everything else is
# a Python list with a tag, which no Scheme datum encodes to.


def encode(datum, module):
    """Compact rule data, with lexical aliases for the emitter to preserve.

    `module` is the environment of the module being compiled, where the
    result will be decoded.
    """
    kind = datum.__class__
    if plain_identifier_q(datum):
        return str(datum)
    if kind is Pair:
        items = []
        while datum.__class__ is Pair:
            items.append(encode(datum.car, module))
            datum = datum.cdr
        if null_q(datum):
            return tuple(items)
        return ["dotted", tuple(items), encode(datum, module)]
    if kind is tuple and not datum:
        return ()
    if kind is Alias:
        name = module.aliases.get(datum)
        if name is not None:
            # The module defined this very identifier at top level.
            return ["global", name]
        # The emitter reconstructs its lexical frame and its expansion mark.
        return datum
    if kind is bool or datum is None or kind is int:
        return datum
    if kind is float:
        return datum if math.isfinite(datum) else ["number", _number_text(datum)]
    if kind is str:
        return ["string", datum]
    if kind is MutableString:
        return ["string", str(datum)]
    if kind is Character:
        return ["character", datum.value]
    if kind is list:
        return ["vector", *(encode(item, module) for item in datum)]
    if kind is bytearray:
        return ["bytevector", bytes(datum)]
    return ["number", _number_text(datum)]


def _number_text(datum):
    from ocotillo.runtime.numeric_syntax import string_to_number
    from ocotillo.runtime.printer import write_string

    text = write_string(datum)
    if string_to_number(text) is False:
        raise SyntaxError(f"a macro can't keep the literal {text}")
    return text


def decode(data, module, marks=None):
    """The datum that `encode` wrote, for the module environment `module`."""
    if marks is None:
        marks = {}
    kind = data.__class__
    if kind is str:
        return intern(data)
    if kind is tuple:
        return scheme_list([decode(item, module, marks) for item in data])
    if kind is not list:
        return data
    tag = data[0]
    if tag == "dotted":
        return scheme_list(
            [decode(item, module, marks) for item in data[1]], decode(data[2], module, marks)
        )
    if tag == "alias":
        key = (data[2], data[3])
        mark = marks.get(key)
        if mark is None:
            home = module if data[2] is None else module_env(data[2])
            mark = marks[key] = Mark(home)
        return Alias(decode(data[1], module, marks), mark)
    if tag == "global":
        return _introduced(data[1], module)
    if tag == "string":
        return data[1]
    if tag == "character":
        return Character(data[1])
    if tag == "vector":
        return [decode(item, module, marks) for item in data[1:]]
    if tag == "bytevector":
        return bytearray(data[1])
    if tag == "number":
        from ocotillo.runtime.numeric_syntax import string_to_number

        return string_to_number(data[1])
    raise ValueError(f"unknown syntax data tag: {tag!r}")


def module_env(name):
    """The environment of the imported module called `name`."""
    import importlib

    module = sys.modules.get(name) or importlib.import_module(name)
    return ModuleEnv.of(vars(module))


def _introduced(name, module):
    """The identifier for a module variable that a macro introduced as `name`."""
    alias = module.introduced.get(name)
    if alias is None:
        # The module was loaded from generated Python: make the identifier anew.
        stem = name[len(names.INTRODUCED_PREFIX) :].partition("_")[2]
        alias = Alias(intern(stem), Mark(module))
        module.aliases[alias] = name
        module.introduced[name] = alias
    return alias
