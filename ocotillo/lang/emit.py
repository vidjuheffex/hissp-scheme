"""The emitter: core forms to a Python syntax tree.

A Scheme procedure is a Python `def`, and the forms of its body are Python
statements wherever Python has one for them:

    (define (count-down n)              def count__down(n):
      (if (= n 0)                           if n == 0:
          'done                                 return _Z_symbol_done
          (count-down (- n 1))))            return _Z_scheme_tail_call(count__down, n - 1)

    (let ((x 1)) body)                  x = 1, then the body's statements
    (set! x 2)                          x = 2, with `nonlocal x` in a closure
    (let loop ((i 0)) ... (loop (+ i 1)) ... result)
                                        i = 0
                                        while True:
                                            ...
                                            i = i + 1

A form that's an argument or an operand is an expression, as Python needs:
`if` is a conditional expression there and `let` binds with `:=`. A `lambda`
there is a `def` written before the statement that uses it, and a loop is a
function with the `while` in it.

A procedure that makes a tail call returns a pending one, so its `def` is
decorated with the trampoline that runs them
(`ocotillo.runtime.control_runtime`). One that makes none is the plain
function.

Python's closures share a variable, and Scheme's loops make a new one on each
iteration. So a loop is a `while` only where no closure captures a variable
bound inside it. Otherwise each iteration is a call of a step function.

The module's variables are Python's globals. A constant that the code needs,
a quoted symbol or a procedure of the runtime, is a module variable too,
under a name that says what it is, assigned before the first form that uses
it.

A Scheme variable's Python name is chosen per function: the name as written
where nothing else in reach has it, else a numbered one.
"""

from __future__ import annotations

import ast
import keyword
import math
import re

from ocotillo import names
from ocotillo.lang import ir
from ocotillo.lang.syntax import Alias, FreshEnv, ModuleEnv, shared_parts
from ocotillo.runtime.pairs import Pair
from ocotillo.runtime.symbols import Symbol
from ocotillo.runtime.text import Character, MutableString

CONSTANT_PREFIX = names.PRIVATE
TAIL_CALL = names.PRIVATE + "scheme_tail_call"
TRAMPOLINE = names.PRIVATE + "scheme_procedure"

# A traceback shows the source line of a form. Where the form ends isn't
# recorded, so the code has no columns for Python to underline.
NO_COLUMN = -1

_CONTROL = "ocotillo.runtime.control_runtime"
_PAIRS = "ocotillo.runtime.pairs"
_EXPAND = "ocotillo.lang.expand"
_READ = "ocotillo.lang.read"
_MODULE = "ocotillo.lang.module"
_PACKAGES = ("ocotillo.runtime.", "ocotillo.lang.", "ocotillo.")

# Names the generated code uses bare, which no local may take.
_RESERVED = frozenset({"__import__", "globals", "int", "float"})

# Python compiles at most 20 blocks inside one another, so a `while` this
# deep in others gets a function of its own.
_MAX_LOOP_DEPTH = 12

_OPERATORS = {"+": ast.Add, "-": ast.Sub, "*": ast.Mult}
_COMPARISONS = {"==": ast.Eq, "<": ast.Lt, ">": ast.Gt, "<=": ast.LtE, ">=": ast.GtE}
_PLAIN = re.compile(r"[A-Za-z0-9_]*\Z")


def _load(name):
    return ast.Name(name, ast.Load())


def _store(name):
    return ast.Name(name, ast.Store())


def _call(function, *arguments):
    return ast.Call(function, list(arguments), [])


def _python(module, attributes=()):
    """`__import__('module', fromlist='*').attribute.path`"""
    node = ast.Call(
        _load("__import__"),
        [ast.Constant(module)],
        [ast.keyword("fromlist", ast.Constant("*"))],
    )
    for attribute in attributes:
        node = ast.Attribute(node, attribute, ast.Load())
    return node


def _last(items):
    """An expression that evaluates `items` in order, for the value of the last."""
    if len(items) == 1:
        return items[0]
    return ast.Subscript(ast.Tuple(items, ast.Load()), ast.Constant(-1), ast.Load())


def _data(value, identifier=None):
    """The syntax tree of a Python literal made of tuples, lists, and constants."""
    kind = value.__class__
    if kind is tuple:
        return ast.Tuple([_data(item, identifier) for item in value], ast.Load())
    if kind is list:
        return ast.List([_data(item, identifier) for item in value], ast.Load())
    if kind is Alias:
        return identifier(value)
    return ast.Constant(value)


def _like(statement, expression):
    """Give a statement the source line of the expression it's made of."""
    line = getattr(expression, "lineno", None)
    if line is not None:
        statement.lineno = statement.end_lineno = line
        statement.col_offset = statement.end_col_offset = NO_COLUMN
    return statement


def _constant_name(kind, text):
    """A module variable's name for a constant: a different one for every text."""
    if _PLAIN.match(text):
        return f"{CONSTANT_PREFIX}{kind}_{text}"
    # Python reads two spellings of some identifiers as one name.
    return f"{CONSTANT_PREFIX}{kind}x_{text.encode().hex()}"


def _runtime_name(module, attributes):
    # These are the runtime's own names, so the short form of each is its own.
    for package in _PACKAGES:
        if module.startswith(package):
            module = module[len(package):]
            break
    text = "_".join([module.replace(".", "_"), *attributes])
    return f"{CONSTANT_PREFIX}{text}" if _PLAIN.match(text) else _constant_name("python", text)


_RUNTIME_NAMES = {
    (_CONTROL, ("TailCall",)): TAIL_CALL,
    (_CONTROL, ("trampolined",)): TRAMPOLINE,
}


# ---------------------------------------------------------------------------
# Where a statement's value goes
# ---------------------------------------------------------------------------


class _Return:
    """The value of a procedure's tail position."""

    falls = False  # Whether the next statement runs after the value is delivered.
    breaks = False  # Whether delivering it inside a loop leaves by `break`.

    def value(self, expression, out):
        out.append(_like(ast.Return(expression), expression))

    def after(self, out):
        pass


class _Effect:
    """A value nobody uses."""

    falls = True
    breaks = False

    def value(self, expression, out):
        if expression.__class__ is not ast.Constant:
            out.append(_like(ast.Expr(expression), expression))

    def after(self, out):
        pass


class _Step:
    """The tail of a loop's step function: the next arguments, or `[result]`."""

    falls = False
    breaks = False

    def __init__(self, loop):
        self.loop = loop

    def value(self, expression, out):
        out.append(_like(ast.Return(ast.List([expression], ast.Load())), expression))

    def after(self, out):
        pass

    def again(self, emitter, call, out):
        arguments = [emitter.emit(argument) for argument in call.arguments]
        emitter.flush(out)
        out.append(ast.Return(ast.Tuple(arguments, ast.Load())))


class _LoopTail:
    """The tail of a `while` loop's body. `then` is where the loop's value goes."""

    falls = False

    def __init__(self, loop, then):
        self.loop = loop
        self.then = then
        self.breaks = then.falls or then.breaks

    def value(self, expression, out):
        then = self.then
        then.value(expression, out)
        if then.falls:
            out.append(ast.Break())

    def after(self, out):
        # A loop written in this one's tail left by `break`, and so does this.
        if self.breaks:
            out.append(ast.Break())

    def again(self, emitter, call, out):
        targets = []
        values = []
        for parameter, argument in zip(self.loop.parameters, call.arguments):
            if argument.__class__ is ir.LocalRef and argument.variable is parameter:
                continue
            targets.append(emitter.target(parameter))
            values.append(emitter.emit(argument))
        emitter.flush(out)
        if len(targets) == 1:
            out.append(_like(ast.Assign(targets, values[0]), values[0]))
        elif targets:
            # The new values are computed before any variable changes.
            out.append(
                _like(
                    ast.Assign(
                        [ast.Tuple(targets, ast.Store())], ast.Tuple(values, ast.Load())
                    ),
                    values[0],
                )
            )
        out.append(ast.Continue())


_RETURN = _Return()
_EFFECT = _Effect()


# ---------------------------------------------------------------------------
# Scopes
# ---------------------------------------------------------------------------


class _Region:
    """The variables bound in a loop's body, outside any closure written there."""

    __slots__ = ("variables", "blocked")

    def __init__(self):
        self.variables = []
        # A loop inside needs a new variable on each iteration.
        self.blocked = False

    def simple(self):
        return not self.blocked and not any(v.captured for v in self.variables)


class _Scope:
    """A Python function in the generated code, or the module's top level."""

    __slots__ = (
        "parent", "function", "documented", "variables", "free", "names",
        "nonlocals", "global_variables", "global_names",
    )

    def __init__(self, parent):
        self.parent = parent
        self.function = None
        self.documented = False
        # The Scheme variables that are this function's locals.
        self.variables = []
        # Outer functions' variables used here or in a function nested here.
        self.free = set()
        # Module variables and builtins named here or in a function nested here.
        self.names = set()
        # What this function assigns that isn't its own.
        self.nonlocals = set()
        self.global_variables = set()
        self.global_names = set()

    def own(self, variable):
        variable.owner = self
        variable.python = None
        self.variables.append(variable)

    def use(self, variable, assign=False):
        owner = variable.owner
        scope = self
        if assign and scope is not owner:
            if owner.parent is None:
                scope.global_variables.add(variable)
            else:
                scope.nonlocals.add(variable)
        while scope is not owner and scope is not None:
            scope.free.add(variable)
            scope = scope.parent

    def name(self, name, assign=False):
        if assign and self.parent is not None:
            self.global_names.add(name)
        scope = self
        while scope is not None:
            scope.names.add(name)
            scope = scope.parent


class Emitter:
    """Compiles the nodes of one module's top-level forms."""

    def __init__(self, module, *, immediate=False):
        self.module = module
        self.immediate = immediate
        self.syntax_constants = {}
        # The (line, column) of an offset in the source being compiled.
        self.locate = None
        # The constants this emitter has given the module, and the ones of
        # the form being compiled.
        self.defined = set()
        self.new = {}
        self.syntax_frames = []
        self.scopes = []
        self.scope = None
        # Definitions to write before the statement being compiled.
        self.pending = []
        # (node, attribute, variable): where a variable's Python name goes
        # once it's chosen.
        self.fixups = []
        # Whether a call in tail position here can leave through the
        # trampoline of the procedure it's in.
        self.tail_ok = False
        # Whether the procedure being compiled makes such a call.
        self.uses_tail = False
        # How many `while` loops of the function being compiled are open.
        self.depth = 0

    # -- Entry points -------------------------------------------------------

    def statements(self, node):
        """The Python statements for a top-level node."""
        self._begin(node)
        out = []
        if node.__class__ is ir.Define:
            self.scope.name(node.name)
            if node.value.__class__ is ir.Lambda:
                out.append(self._procedure(node.value, node.name))
            else:
                value = self._expression(node.value, out)
                out.append(self._at(ast.Assign([_store(node.name)], value), node))
            if node.forget:
                out.append(ast.Expr(self._forget(node.name)))
            if node.publish:
                out.append(ast.Expr(self._publish(None)))
        else:
            value = self._expression(node, out)
            out.append(_like(ast.Expr(value), value))
        return self._finish(out)

    def expression(self, node):
        """The statements to run before, and the expression for, a node's value."""
        self._begin(node)
        out = []
        value = self._expression(node, out)
        return self._finish(out), value

    def discard(self):
        """Forget the constants of the last node compiled, which never ran."""
        self.defined.difference_update(self.new)

    def _begin(self, node):
        self._capture(node, None, None)
        self.new = {}
        self.syntax_frames = []
        self.scopes = []
        self.scope = self._scope(None)
        self.pending = []
        self.fixups = []
        self.tail_ok = False
        self.uses_tail = False
        self.depth = 0

    def _finish(self, statements):
        for scope in self.scopes:
            self._name(scope)
        for node, attribute, variable in self.fixups:
            setattr(node, attribute, variable.python)
        for scope in self.scopes:
            declarations = []
            globals_ = scope.global_names | {v.python for v in scope.global_variables}
            if globals_:
                declarations.append(ast.Global(sorted(globals_)))
            if scope.nonlocals:
                declarations.append(ast.Nonlocal(sorted(v.python for v in scope.nonlocals)))
            if declarations:
                start = 1 if scope.documented else 0
                scope.function.body[start:start] = declarations
        # Allocate all lexical frames and marks before filling their bindings.
        # A local macro can introduce a binding marked with its own frame.
        frames = [ast.Expr(self._syntax_frame(env)) for env in self.syntax_frames]
        constants = [ast.Assign([_store(name)], value) for name, value in self.new.items()]
        self.defined.update(self.new)
        self.fixups = []
        self.scopes = []
        return constants + frames + statements

    # -- Which variables closures capture -----------------------------------

    def _capture(self, node, closure, region):
        """Mark the variables a closure captures and the loops that can be `while` loops.

        `closure` is the procedure being walked and `region` the innermost
        loop of it that the walk is inside.
        """
        kind = node.__class__
        if kind is ir.LocalRef or kind is ir.CaseTest:
            if node.variable.home is not closure:
                node.variable.captured = True
        elif kind is ir.Call:
            if node.continues is None:
                self._capture(node.function, closure, region)
            for argument in node.arguments:
                self._capture(argument, closure, region)
            for _, value in node.keywords or ():
                self._capture(value, closure, region)
            if node.mapping is not None:
                self._capture(node.mapping, closure, region)
        elif kind is ir.If:
            self._capture(node.test, closure, region)
            self._capture(node.consequent, closure, region)
            self._capture(node.alternate, closure, region)
        elif kind is ir.Primitive or kind is ir.MethodCall:
            if kind is ir.MethodCall:
                self._capture(node.value, closure, region)
            for argument in node.arguments:
                self._capture(argument, closure, region)
        elif kind is ir.Seq:
            for item in node.items:
                self._capture(item, closure, region)
        elif kind is ir.Let:
            for value in node.values:
                self._capture(value, closure, region)
            for variable in node.variables:
                self._home(variable, closure, region)
            self._capture(node.body, closure, region)
        elif kind is ir.Scope:
            for variable in node.variables:
                self._home(variable, closure, region)
            for _, item in node.items:
                self._capture(item, closure, region)
        elif kind is ir.Lambda:
            for variable in node.parameters:
                self._home(variable, node, None)
            if node.rest is not None:
                self._home(node.rest, node, None)
            for variable in node.keywords or ():
                self._home(variable, node, None)
            self._capture(node.body, node, None)
        elif kind is ir.NamedLet:
            for value in node.values:
                self._capture(value, closure, region)
            if node.loop:
                inner = _Region()
                for variable in node.parameters:
                    self._home(variable, closure, inner)
                self._capture(node.body, closure, inner)
                node.simple = inner.simple()
                if region is not None:
                    # The loop's variables are the outer loop's too.
                    if node.simple:
                        region.variables.extend(inner.variables)
                    else:
                        region.blocked = True
            else:
                self._home(node.tag, node, None)
                for variable in node.parameters:
                    self._home(variable, node, None)
                self._capture(node.body, node, None)
        elif kind is ir.SetLocal:
            if node.variable.home is not closure:
                node.variable.captured = True
            self._capture(node.value, closure, region)
        elif kind is ir.SetGlobal or kind is ir.Define:
            self._capture(node.value, closure, region)
        elif kind is ir.SetAttribute:
            self._capture(node.target, closure, region)
            self._capture(node.value, closure, region)
        elif kind is ir.Attribute:
            self._capture(node.value, closure, region)
        elif kind is ir.DefineSyntax:
            if node.transformer is not None:
                self._capture(node.transformer, closure, region)

    def _home(self, variable, closure, region):
        variable.home = closure
        variable.captured = False
        variable.boxed = False
        variable.cell = None
        if region is not None:
            region.variables.append(variable)

    # -- Scopes and names ---------------------------------------------------

    def _scope(self, parent):
        scope = _Scope(parent)
        self.scopes.append(scope)
        return scope

    def _fresh(self, prefix, stem):
        stem = re.sub(r"\W", "_", stem)
        module = self.module
        while True:
            name = f"{prefix}{next(module.serial)}_{stem}"
            if name not in module.globals:
                return name

    def _name(self, scope):
        """Choose the Python names of a function's locals."""
        taken = set(_RESERVED)
        taken.update(scope.names)
        for variable in scope.free:
            taken.add(variable.python)
        for variable in scope.variables:
            if variable.fixed is not None:
                taken.add(variable.fixed)
        top = scope.parent is None
        for variable in scope.variables:
            stem = names.rename_keyword(str(variable.name))
            if variable.fixed is not None:
                name = variable.fixed
            elif top or stem in taken or not stem.isidentifier():
                # A module-level local is a module variable in Python, so it
                # always gets a name of its own.
                name = self._fresh(names.LET_PREFIX, stem)
            else:
                name = stem
            taken.add(name)
            variable.python = name

    def _temporary(self, stem):
        """A variable of the function being compiled, for a definition it needs."""
        variable = ir.Variable(stem)
        self.scope.own(variable)
        return variable

    def _reference(self, variable):
        self.scope.use(variable)
        node = ast.Name(None, ast.Load())
        self.fixups.append((node, "id", variable))
        return node

    def target(self, variable):
        """The name of a variable where it's assigned."""
        self.scope.use(variable, assign=True)
        node = ast.Name(None, ast.Store())
        self.fixups.append((node, "id", variable))
        return node

    def _argument(self, variable):
        node = ast.arg(None)
        self.fixups.append((node, "arg", variable))
        return node

    def _at(self, tree, node):
        """Give a syntax tree the source line of the form it came from."""
        position = node.pos
        if position is not None and self.locate is not None:
            tree.lineno = tree.end_lineno = self.locate(position)[0]
            tree.col_offset = tree.end_col_offset = NO_COLUMN
        return tree

    # -- Constants ----------------------------------------------------------

    def _constant(self, name, build):
        """A module variable for a value that's the same on every evaluation."""
        if name not in self.defined and name not in self.new:
            self.new[name] = build()
        return _load(name)

    def _runtime(self, module, *attributes):
        name = _RUNTIME_NAMES.get((module, attributes))
        if name is None:
            name = _runtime_name(module, attributes)
        return self._constant(name, lambda: _python(module, attributes))

    def _tail_call(self, function, arguments):
        self.uses_tail = True
        return _call(self._runtime(_CONTROL, "TailCall"), function, *arguments)

    def _literal(self, value):
        kind = value.__class__
        if value is None or kind is bool or kind is int or kind is str:
            return ast.Constant(value)
        if kind is float and math.isfinite(value):
            return ast.Constant(value)
        if kind is Alias:
            introduced = self.module.aliases.get(value)
            if introduced is not None:
                return _call(self._runtime("ocotillo.lang.syntax", "_introduced"),
                             ast.Constant(introduced), self._syntax_env(self.module))
            return _call(self._runtime("ocotillo.lang.syntax", "Alias"),
                         self._literal(value.symbol), self._syntax_mark(value.mark))
        if kind is Symbol:
            spelling = str(value)
            return self._constant(
                _constant_name("symbol", spelling),
                lambda: _call(
                    _python("ocotillo.runtime.symbols", ("intern",)),
                    ast.Constant(spelling),
                ),
            )
        if kind is tuple and not value:
            return ast.Tuple([], ast.Load())
        if kind is Pair or kind is list:
            # Compound data is built again on each evaluation.
            shared = shared_parts(value)
            if not shared:
                return self._compound(value, shared)
            # The literal has a datum label in it. Each part with a label is
            # built with references where the labelled parts go, and
            # `linked` puts the parts there.
            parts = [None] * len(shared)
            for index, part in shared.values():
                parts[index] = self._compound(part, shared)
            return _call(self._runtime(_READ, "linked"), self._part(value, shared), *parts)
        if kind is bytearray:
            return _call(self._runtime("builtins", "bytearray"), ast.Constant(bytes(value)))
        if kind is MutableString:
            return _call(
                self._runtime("ocotillo.runtime.text", "MutableString"),
                ast.Constant(str(value)),
            )
        if kind is Character:
            text = str(value.value)
            return self._constant(
                _constant_name("character", text),
                lambda: _call(
                    _python("ocotillo.runtime.text", ("Character",)), ast.Constant(text)
                ),
            )
        from ocotillo.runtime.base_runtime import number_q
        from ocotillo.runtime.srfi160_runtime import NumericVector

        if isinstance(value, NumericVector):
            return _call(
                self._runtime("ocotillo.runtime.srfi160_runtime", "from_elements"),
                ast.Constant(value.kind.tag),
                ast.Tuple([self._literal(item) for item in value], ast.Load()),
            )
        if number_q(value):
            from ocotillo.runtime.printer import write_string

            text = write_string(value)
            return self._constant(
                _constant_name("number", text),
                lambda: _call(
                    _python("ocotillo.runtime.numeric_syntax", ("string_to_number",)),
                    ast.Constant(text),
                ),
            )
        raise SyntaxError(f"cannot compile the literal {value!r}")

    def _compound(self, value, shared):
        """The expression that builds a pair or a vector of a literal.

        `shared` has the pairs and vectors that the literal has more than
        once (see `shared_parts`). `value` is built up to those.
        """
        if value.__class__ is list:
            return ast.List([self._part(item, shared) for item in value], ast.Load())
        items = [self._part(value.car, shared)]
        value = value.cdr
        while value.__class__ is Pair and id(value) not in shared:
            items.append(self._part(value.car, shared))
            value = value.cdr
        if value.__class__ is tuple and not value:
            return _call(self._runtime(_PAIRS, "scheme_list"), *items)
        return _call(self._runtime(_PAIRS, "list_star"), *items, self._part(value, shared))

    def _part(self, value, shared):
        kind = value.__class__
        if kind is Pair or kind is list:
            found = shared.get(id(value))
            if found is not None:
                return _call(self._runtime(_READ, "reference"), ast.Constant(found[0]))
            return self._compound(value, shared)
        return self._literal(value)

    # -- Expressions --------------------------------------------------------

    def emit(self, node):
        """The Python expression for a node. Definitions it needs go to `pending`."""
        return self._at(_EMIT[node.__class__](self, node), node)

    def flush(self, out):
        """Write the definitions that the expressions just compiled need."""
        if self.pending:
            out.extend(self.pending)
            self.pending.clear()

    def _expression(self, node, out):
        value = self.emit(node)
        self.flush(out)
        return value

    def _syntax_constant(self, value, stem, build):
        """Keep the live lexical object now and emit its initializer for cache loads."""
        name = self.syntax_constants.get(value)
        if name is None:
            prefix = CONSTANT_PREFIX + "live_" if self.immediate else CONSTANT_PREFIX
            name = self.syntax_constants[value] = self._fresh(prefix, stem)
        if self.immediate:
            self.module.globals[name] = value
            return _load(name)

        def initializer():
            # Consume the compiler's value once. Re-executing the generated
            # module later must recreate its scopes from its own definitions.
            live = ast.Constant(name + "_live")
            self.module.globals[live.value] = value
            pop = ast.Attribute(self._globals(), "pop", ast.Load())
            return ast.IfExp(ast.Compare(live, [ast.In()], [self._globals()]),
                             _call(pop, live), build())

        return self._constant(name, initializer)

    def _syntax_mark(self, mark):
        color = ast.Constant(None)
        if mark.color is not None:
            color = self._syntax_constant(
                mark.color, "color", lambda: _call(_python("builtins", ("object",)))
            )
        return self._syntax_constant(
            mark, "mark", lambda: _call(
                self._runtime("ocotillo.lang.syntax", "Mark"), self._syntax_env(mark.env), color
            )
        )

    def _syntax_env(self, env):
        """Emit the lexical context needed by a syntax literal in cached Python."""
        if env is None:
            return ast.Constant(None)
        if env is self.module:
            return _call(self._runtime("ocotillo.lang.syntax", "ModuleEnv", "of"), self._globals())
        if isinstance(env, FreshEnv):
            return self._syntax_constant(
                env, "fresh", lambda: _call(self._runtime("ocotillo.lang.syntax", "FreshEnv"))
            )
        if isinstance(env, ModuleEnv):
            return _call(self._runtime("ocotillo.lang.syntax", "module_env"), ast.Constant(env.name))
        # An immediately evaluated transformer can see bindings added later
        # to an empty frame by letrec-syntax or an internal definition.
        if not self.immediate and not env.bindings:
            return self._syntax_env(env.parent)
        name = self.syntax_constants.get(env)
        initialize = not self.immediate and name not in self.defined and name not in self.new
        scope = self._syntax_constant(
            env, "syntax_scope", lambda: _call(
                self._runtime("ocotillo.lang.syntax", "Env"), self._syntax_env(env.parent)
            )
        )
        if initialize:
            self.syntax_frames.append(env)
        return scope

    def _syntax_frame(self, env):
        # During expansion the live frame contains the compiler's actual local
        # variables. On cache load, rebuild the lexical names and local macros.
        scope = _load(self.syntax_constants[env])
        variables = [self._literal(key) for key, value in env.bindings.items()
                     if isinstance(value, ir.Variable)]
        definitions = []
        from ocotillo.lang.expand import SyntaxParameter

        for key, spec, recursive in env.definitions or ():
            definitions.append(ast.Tuple([
                self._literal(key), self._literal(spec), ast.Constant(recursive),
                ast.Constant(isinstance(env.get(key), SyntaxParameter)),
            ], ast.Load()))
        return _call(self._runtime(_EXPAND, "restore_syntax_frame"), scope,
                     ast.Tuple(variables, ast.Load()), ast.Tuple(definitions, ast.Load()))

    def _syntax_template(self, node):
        return _call(self._runtime(_EXPAND, "syntax_template"), self._literal(node.datum),
                     self._syntax_env(node.env))

    def _const(self, node):
        return self._literal(node.value)

    def _python_literal(self, node):
        return _data(node.value)

    def _local(self, variable):
        if variable.boxed:
            return ast.Subscript(self._reference(variable.cell), ast.Constant(0), ast.Load())
        return self._reference(variable)

    def _local_ref(self, node):
        return self._local(node.variable)

    def _globals(self):
        return _call(_load("globals"))

    def _module_dict(self, module):
        return self._constant(
            _constant_name("module", module), lambda: _python(module, ("__dict__",))
        )

    def _global_ref(self, node):
        name = node.name
        if node.module is not None:
            return ast.Subscript(
                self._module_dict(node.module), ast.Constant(name), ast.Load()
            )
        self.scope.name(name)
        if node.checked:
            # A Scheme name that is also a Python builtin: without a Scheme
            # binding by the time this runs, it's unbound.
            return ast.IfExp(
                ast.Compare(ast.Constant(name), [ast.In()], [self._globals()]),
                _load(name),
                _call(self._runtime(_EXPAND, "unbound_identifier"), ast.Constant(name)),
            )
        return _load(name)

    def _py_ref(self, node):
        if node.constant:
            return self._runtime(node.module, *node.attributes)
        return _python(node.module, node.attributes)

    def _attribute(self, node):
        value = self.emit(node.value)
        for attribute in node.attributes:
            value = ast.Attribute(value, attribute, ast.Load())
        return value

    def _set_local(self, node):
        variable = node.variable
        value = self.emit(node.value)
        if variable.boxed:
            return _call(
                ast.Attribute(self._reference(variable.cell), "__setitem__", ast.Load()),
                ast.Constant(0),
                value,
            )
        return ast.NamedExpr(self.target(variable), value)

    def _global_target(self, name):
        self.scope.name(name, assign=True)
        return _store(name)

    def _set_global(self, node):
        value = self.emit(node.value)
        if node.module is None:
            assignment = ast.NamedExpr(self._global_target(node.name), value)
        else:
            assignment = _call(
                ast.Attribute(self._module_dict(node.module), "__setitem__", ast.Load()),
                ast.Constant(node.name),
                value,
            )
        if node.publish:
            return _last([assignment, self._publish(node.module)])
        return assignment

    def _publish(self, module):
        """The call that gives a module's new values to the modules with copies of them."""
        variables = self._globals() if module is None else self._module_dict(module)
        return _call(_python(_MODULE, ("publish",)), variables)

    def _set_attribute(self, node):
        return _call(
            self._runtime("builtins", "setattr"),
            self.emit(node.target),
            ast.Constant(node.attribute),
            self.emit(node.value),
        )

    def _test(self, node):
        test = self.emit(node)
        if node.boolean:
            return test
        # Only #f is false.
        return ast.Compare(test, [ast.IsNot()], [ast.Constant(False)])

    def _if(self, node):
        test = node.test
        if test.__class__ is ir.Const:
            # Python warns about `is not` with a literal.
            return self.emit(node.alternate if test.value is False else node.consequent)
        return ast.IfExp(
            self._test(node.test), self.emit(node.consequent), self.emit(node.alternate)
        )

    def _call_node(self, node):
        function = self.emit(node.function)
        if function.__class__ is ast.Constant:
            # Python warns when a literal is called, even though Scheme needs
            # to evaluate the call and report its ordinary runtime error.
            function = ast.IfExp(ast.Constant(True), function, function)
        arguments = [self.emit(argument) for argument in node.arguments]
        if node.keywords is not None or node.mapping is not None:
            keywords = []
            other = []
            for name, value in node.keywords or ():
                if name.isidentifier() and not keyword.iskeyword(name):
                    keywords.append(ast.keyword(name, self.emit(value)))
                else:
                    other.append((name, self.emit(value)))
            if other:
                keywords.append(
                    ast.keyword(
                        None,
                        ast.Dict(
                            [ast.Constant(name) for name, _ in other],
                            [value for _, value in other],
                        ),
                    )
                )
            if node.mapping is not None:
                keywords.append(ast.keyword(None, self.emit(node.mapping)))
            return ast.Call(function, arguments, keywords)
        if node.tail and self.tail_ok:
            return self._tail_call(function, arguments)
        return ast.Call(function, arguments, [])

    def _method_call(self, node):
        return ast.Call(
            ast.Attribute(self.emit(node.value), node.method, ast.Load()),
            [self.emit(argument) for argument in node.arguments],
            [],
        )

    def _primitive(self, node):
        operator = node.operator
        arguments = [self.emit(argument) for argument in node.arguments]
        if operator in _OPERATORS:
            if len(arguments) == 1:
                return ast.UnaryOp(ast.USub(), arguments[0])
            result = arguments[0]
            for argument in arguments[1:]:
                result = ast.BinOp(result, _OPERATORS[operator](), argument)
            return result
        if operator in _COMPARISONS:
            return ast.Compare(
                arguments[0],
                [_COMPARISONS[operator]() for _ in arguments[1:]],
                arguments[1:],
            )
        if operator == "vector-ref":
            return ast.Subscript(arguments[0], arguments[1], ast.Load())
        return _call(
            ast.Attribute(arguments[0], "__setitem__", ast.Load()), *arguments[1:]
        )

    def _case_test(self, node):
        """Whether the key is `eqv?` to one of the labels.

        A symbol or boolean is `eqv?` only to itself. An `int` key equals an
        exact integer label when `==` says so, and likewise a `float` key and
        an inexact label. `bool` is a class of its own, so `#t` never passes
        for 1. Every other pairing asks `eqv?`.
        """
        tests = []
        for label in node.data:
            key = self._local(node.variable)
            kind = label.__class__
            if kind is Symbol or kind is bool:
                tests.append(ast.Compare(key, [ast.Is()], [self._literal(label)]))
                continue
            eqv = _call(
                self._runtime("ocotillo.runtime.base_runtime", "eqv_q"),
                key,
                self._literal(label),
            )
            if kind is int or (kind is float and math.isfinite(label)):
                tests.append(
                    ast.IfExp(
                        ast.Compare(
                            ast.Attribute(self._local(node.variable), "__class__", ast.Load()),
                            [ast.Is()],
                            [_load(kind.__name__)],
                        ),
                        ast.Compare(
                            self._local(node.variable), [ast.Eq()], [self._literal(label)]
                        ),
                        eqv,
                    )
                )
            else:
                tests.append(eqv)
        if len(tests) == 1:
            return tests[0]
        return ast.BoolOp(ast.Or(), tests)

    # -- Sequences and bindings in an expression ----------------------------

    def _bind_item(self, variable, value, items):
        if value.__class__ is ir.Lambda:
            # A definition has no effect until it's used, so it can go before
            # the statement this expression is part of.
            self.pending.append(self._procedure(value, variable))
        else:
            value = self.emit(value)
            items.append(ast.NamedExpr(self.target(variable), value))

    def _items(self, node, items):
        """Add the expressions of `node` to `items`, the last one for its value.

        The bindings and sequences in a sequence's last position join it, so
        nested `let` and `begin` forms make one flat tuple.
        """
        kind = node.__class__
        if kind is ir.Seq:
            for item in node.items[:-1]:
                self._items(item, items)
            self._items(node.items[-1], items)
        elif kind is ir.Let:
            for variable, value in zip(node.variables, node.values):
                self.scope.own(variable)
                self._bind_item(variable, value, items)
            self._items(node.body, items)
        elif kind is ir.Scope:
            for variable in node.variables:
                self.scope.own(variable)
            for variable, item in node.items[:-1]:
                if variable is None:
                    self._items(item, items)
                else:
                    self._bind_item(variable, item, items)
            variable, item = node.items[-1]
            if variable is None:
                self._items(item, items)
            else:
                self._bind_item(variable, item, items)
                items.append(ast.Constant(None))
        else:
            items.append(self.emit(node))

    def _sequence(self, node):
        items = []
        self._items(node, items)
        return _last(items)

    def _define(self, node):
        value = self.emit(node.value)
        items = [ast.NamedExpr(self._global_target(node.name), value)]
        if node.forget:
            items.append(self._forget(node.name))
        if node.publish:
            items.append(self._publish(None))
        return _last(items)

    def _forget(self, name):
        return _call(
            _python(_EXPAND, ("forget_macro",)), self._globals(), ast.Constant(name)
        )

    def _define_syntax(self, node):
        if node.transformer is not None:
            call = _call(
                _python(_EXPAND, ("define_transformer",)),
                self._globals(),
                ast.Constant(node.name),
                self.emit(node.transformer),
            )
        else:
            call = _call(
                _python(_EXPAND, ("define_syntax",)),
                self._globals(),
                ast.Constant(node.name),
                _data(node.rules, self._literal),
            )
        # What kind of macro it is, where it isn't the plain kind.
        call.keywords = [
            ast.keyword(option, ast.Constant(True))
            for option in ("identifier", "parameter")
            if getattr(node, option)
        ]
        return call

    def _import(self, node):
        return _call(
            _python(_MODULE, ("install_import",)),
            self._globals(),
            *(_data(spec) for spec in node.specs),
        )

    def _exports(self, node):
        call = _call(
            _python(_MODULE, ("install_library_exports",)),
            self._globals(),
            _data(node.specs),
        )
        if node.assigned:
            call.args.append(_data(node.assigned))
        return call

    # -- Statements ---------------------------------------------------------

    def _statement(self, node, out, tail):
        """Add the statements of `node` to `out`. `tail` says where its value goes."""
        kind = node.__class__
        if kind is ir.Seq:
            for item in node.items[:-1]:
                self._statement(item, out, _EFFECT)
            self._statement(node.items[-1], out, tail)
        elif kind is ir.Let:
            for variable, value in zip(node.variables, node.values):
                self.scope.own(variable)
                self._bind(variable, value, out)
            self._statement(node.body, out, tail)
        elif kind is ir.Scope:
            for variable in node.variables:
                self.scope.own(variable)
            for variable, item in node.items[:-1]:
                if variable is None:
                    self._statement(item, out, _EFFECT)
                else:
                    self._bind(variable, item, out)
            variable, item = node.items[-1]
            if variable is None:
                self._statement(item, out, tail)
            else:
                self._bind(variable, item, out)
                tail.value(ast.Constant(None), out)
        elif kind is ir.If:
            self._if_statement(node, out, tail)
        elif kind is ir.NamedLet and node.loop:
            self._loop(node, out, tail)
        elif kind is ir.Call and node.continues is not None:
            tail.again(self, node, out)
        elif tail is _EFFECT and kind is ir.SetLocal and not node.variable.boxed:
            value = self._expression(node.value, out)
            out.append(self._at(ast.Assign([self.target(node.variable)], value), node))
        elif (
            tail is _EFFECT
            and kind is ir.SetGlobal
            and node.module is None
            and not node.publish
        ):
            value = self._expression(node.value, out)
            out.append(self._at(ast.Assign([self._global_target(node.name)], value), node))
        else:
            tail.value(self._expression(node, out), out)

    def _bind(self, variable, value, out):
        if value.__class__ is ir.Lambda:
            out.append(self._procedure(value, variable))
        else:
            value = self._expression(value, out)
            out.append(_like(ast.Assign([self.target(variable)], value), value))

    def _if_statement(self, node, out, tail):
        test = node.test
        if test.__class__ is ir.Const:
            self._statement(node.alternate if test.value is False else node.consequent, out, tail)
            return
        condition = self._test(test)
        self.flush(out)
        body = []
        self._statement(node.consequent, body, tail)
        orelse = []
        self._statement(node.alternate, orelse, tail)
        if not tail.falls:
            # Every path of the consequent leaves, so the alternate needs no `else`.
            out.append(self._at(ast.If(condition, body, []), node))
            out.extend(orelse)
        elif body:
            out.append(self._at(ast.If(condition, body, orelse), node))
        elif orelse:
            if condition.__class__ is ast.Compare and condition.ops[0].__class__ is ast.IsNot:
                condition.ops[0] = ast.Is()
            else:
                condition = ast.UnaryOp(ast.Not(), condition)
            out.append(self._at(ast.If(condition, orelse, []), node))
        else:
            _EFFECT.value(condition.left if not test.boolean else condition, out)

    # -- Procedures and loops -----------------------------------------------

    def _function(self, parameters, rest, keywords, doc, body, first=None):
        """A `def` with a scope of its own. `body(out)` adds its statements."""
        scope = self._scope(self.scope)
        saved = self.scope, self.pending, self.depth
        self.scope, self.pending, self.depth = scope, [], 0
        try:
            statements = []
            if doc is not None:
                statements.append(ast.Expr(ast.Constant(doc)))
                scope.documented = True
            positional = []
            if first is not None:
                scope.own(first)
                positional.append(self._argument(first))
            for variable in parameters:
                scope.own(variable)
                positional.append(self._argument(variable))
            vararg = None
            if rest is not None:
                # Python collects the extra arguments in a tuple. Scheme's
                # rest parameter is a list.
                scope.own(rest)
                vararg = self._argument(rest)
                statements.append(
                    ast.Assign(
                        [self.target(rest)],
                        _call(self._runtime(_PAIRS, "py_to_list"), self._reference(rest)),
                    )
                )
            keyword_only = []
            for variable in keywords or ():
                scope.own(variable)
                keyword_only.append(self._argument(variable))
            body(statements)
        finally:
            self.scope, self.pending, self.depth = saved
        function = ast.FunctionDef(
            name=None,
            args=ast.arguments(
                posonlyargs=[],
                args=positional,
                vararg=vararg,
                kwonlyargs=keyword_only,
                kw_defaults=[ast.Constant(False) for _ in keyword_only],
                kwarg=None,
                defaults=[],
            ),
            body=statements,
            decorator_list=[],
            returns=None,
            type_comment=None,
            type_params=[],
        )
        scope.function = function
        return function

    def _named(self, function, target):
        if target.__class__ is str:
            function.name = target
        else:
            self.fixups.append((function, "name", target))
        return function

    def _procedure(self, node, target):
        """The `def` of a procedure, as the variable or the module variable `target`."""
        saved = self.tail_ok, self.uses_tail
        self.tail_ok, self.uses_tail = True, False
        try:
            function = self._function(
                node.parameters, node.rest, node.keywords, node.doc,
                lambda out: self._statement(node.body, out, _RETURN),
            )
            uses_tail = self.uses_tail
        finally:
            self.tail_ok, self.uses_tail = saved
        if uses_tail:
            # The body can return a pending tail call.
            function.decorator_list.append(self._runtime(_CONTROL, "trampolined"))
        return self._at(self._named(function, target), node)

    def _lambda(self, node):
        variable = self._temporary(node.name or "lambda_")
        self.pending.append(self._procedure(node, variable))
        return self._reference(variable)

    def _while(self, node, statements):
        if statements and statements[-1].__class__ is ast.Continue:
            del statements[-1]
        return self._at(ast.While(ast.Constant(True), statements or [ast.Pass()], []), node)

    def _loop(self, node, out, tail):
        """A loop whose value goes to `tail`: a `while` here where that works."""
        tail_ok = self.tail_ok and node.tail
        if not node.simple or self.depth >= _MAX_LOOP_DEPTH:
            values = [self.emit(value) for value in node.values]
            make = self._loop_function if node.simple else self._step_function
            value = self._at(make(node, values, tail_ok), node)
            self.flush(out)
            tail.value(value, out)
            return
        for variable, value in zip(node.parameters, node.values):
            self.scope.own(variable)
            self._bind(variable, value, out)
        statements = []
        saved = self.tail_ok
        self.tail_ok = tail_ok
        self.depth += 1
        try:
            self._statement(node.body, statements, _LoopTail(node, tail))
        finally:
            self.tail_ok = saved
            self.depth -= 1
        out.append(self._while(node, statements))
        tail.after(out)

    def _loop_function(self, node, values, tail_ok=False):
        """A call of a function that has the loop's `while` in it."""
        saved = self.tail_ok
        self.tail_ok = tail_ok
        try:
            def body(out):
                statements = []
                self.depth += 1
                self._statement(node.body, statements, _LoopTail(node, _RETURN))
                out.append(self._while(node, statements))

            function = self._function(node.parameters, None, None, None, body)
        finally:
            self.tail_ok = saved
        variable = self._temporary(node.name)
        self.pending.append(self._at(self._named(function, variable), node))
        return _call(self._reference(variable), *values)

    def _step_function(self, node, values, tail_ok=False):
        """A loop whose iterations are calls, so that each has its own variables."""
        saved = self.tail_ok
        self.tail_ok = tail_ok
        try:
            function = self._function(
                node.parameters, None, None, None,
                lambda out: self._statement(node.body, out, _Step(node)),
            )
        finally:
            self.tail_ok = saved
        variable = self._temporary(node.name)
        self.pending.append(self._at(self._named(function, variable), node))
        return _call(self._runtime(_CONTROL, "run_do"), self._reference(variable), *values)

    def _named_let(self, node):
        values = [self.emit(value) for value in node.values]
        if node.loop:
            make = self._loop_function if node.simple else self._step_function
            return make(node, values)
        # The tag is the procedure, in a cell that the procedure gets as its
        # first argument (see `named_let_procedure`).
        tag = node.tag
        tag.boxed = True
        tag.cell = ir.Variable(tag.name)
        saved = self.tail_ok, self.uses_tail
        self.tail_ok, self.uses_tail = True, False
        try:
            function = self._function(
                node.parameters, None, None, None,
                lambda out: self._statement(node.body, out, _RETURN),
                first=tag.cell,
            )
        finally:
            self.tail_ok, self.uses_tail = saved
        variable = self._temporary(node.name)
        self.pending.append(self._at(self._named(function, variable), node))
        procedure = _call(
            self._runtime(_CONTROL, "named_let_procedure"),
            self._reference(variable),
            ast.Constant(node.name),
            ast.Constant(None),
        )
        if node.tail and self.tail_ok:
            return self._tail_call(procedure, values)
        return _call(procedure, *values)


_EMIT = {
    ir.Const: Emitter._const,
    ir.SyntaxTemplate: Emitter._syntax_template,
    ir.Python: Emitter._python_literal,
    ir.LocalRef: Emitter._local_ref,
    ir.GlobalRef: Emitter._global_ref,
    ir.PyRef: Emitter._py_ref,
    ir.Attribute: Emitter._attribute,
    ir.SetLocal: Emitter._set_local,
    ir.SetGlobal: Emitter._set_global,
    ir.SetAttribute: Emitter._set_attribute,
    ir.If: Emitter._if,
    ir.Lambda: Emitter._lambda,
    ir.Call: Emitter._call_node,
    ir.MethodCall: Emitter._method_call,
    ir.Primitive: Emitter._primitive,
    ir.CaseTest: Emitter._case_test,
    ir.Seq: Emitter._sequence,
    ir.Let: Emitter._sequence,
    ir.Scope: Emitter._sequence,
    ir.NamedLet: Emitter._named_let,
    ir.Define: Emitter._define,
    ir.DefineSyntax: Emitter._define_syntax,
    ir.Import: Emitter._import,
    ir.Exports: Emitter._exports,
}
