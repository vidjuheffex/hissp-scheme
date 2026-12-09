"""The core forms that the expander produces and the emitter compiles.

Every identifier is resolved by now: a reference is to a `Variable` of some
binding form, to a module's global, or to a name in a Python module. Macros
and derived forms are gone. What's left is what the emitter needs to choose
Python for: which calls are in tail position, which named lets are loops, and
(from its own analysis) which variables are assigned or captured by a closure.

`pos` is the offset in the source text of the form a node came from, when
known.
"""

from __future__ import annotations


class Variable:
    """A local variable: a parameter, a `let` or body variable, or a named let's tag."""

    __slots__ = (
        "name", "fixed", "references", "assigned", "arity", "self_calls",
        # Set by the emitter.
        "home", "owner", "captured", "boxed", "python", "cell",
    )

    def __init__(self, name, *, fixed=None):
        self.name = name  # The symbol as written.
        # A keyword parameter's Python name, which callers pass it by.
        self.fixed = fixed
        self.references = 0
        self.assigned = False
        # For a named let's tag: how many arguments it takes, and the calls
        # of it from tail positions of its own body.
        self.arity = None
        self.self_calls = []
        # The procedure the variable is bound in, and whether a closure
        # written inside that one uses it.
        self.home = None
        self.captured = False
        # The Python function it's a local of, and its name there.
        self.owner = None
        self.python = None
        # A named let's tag is the first item of the list `cell`.
        self.boxed = False
        self.cell = None

    def __repr__(self):
        return f"<variable {self.name.name}>"


class Node:
    __slots__ = ("pos",)
    # Whether the value is always a Python `bool`.
    boolean = False


class Const(Node):
    """A literal: a self-evaluating datum or quoted data, with aliases stripped."""

    __slots__ = ("value",)

    def __init__(self, value):
        self.value = value
        self.pos = None

    @property
    def boolean(self):
        return self.value.__class__ is bool


class SyntaxTemplate(Node):
    """A syntax template and the lexical environment of its identifiers."""

    __slots__ = ("datum", "env")

    def __init__(self, datum, env):
        self.datum = datum
        self.env = env
        self.pos = None


class LocalRef(Node):
    __slots__ = ("variable",)

    def __init__(self, variable):
        self.variable = variable
        self.pos = None


class GlobalRef(Node):
    """A module variable. `module` is None for the module being compiled.

    `checked` asks for a Scheme binding at run time, for a name that would
    otherwise fall through to a Python builtin of the same spelling.
    """

    __slots__ = ("name", "module", "checked")

    def __init__(self, name, module=None, checked=False):
        self.name = name
        self.module = module
        self.checked = checked
        self.pos = None


class PyRef(Node):
    """`module..attribute.path`: a name in a Python module.

    `constant` marks a name of this implementation's runtime, which is the
    same object on every evaluation.
    """

    __slots__ = ("module", "attributes", "constant")

    def __init__(self, module, attributes, constant=False):
        self.module = module
        self.attributes = tuple(attributes)
        self.constant = constant
        self.pos = None


class Python(Node):
    """A Python literal: a string, a number, None, or a tuple of them."""

    __slots__ = ("value",)

    def __init__(self, value):
        self.value = value
        self.pos = None


class Attribute(Node):
    """`object.attribute.path`."""

    __slots__ = ("value", "attributes")

    def __init__(self, value, attributes):
        self.value = value
        self.attributes = tuple(attributes)
        self.pos = None


class SetLocal(Node):
    __slots__ = ("variable", "value")

    def __init__(self, variable, value):
        self.variable = variable
        self.value = value
        self.pos = None


class SetGlobal(Node):
    """An assignment to a module variable. `module` is None for the module being compiled.

    `publish` says that modules which import the variable have copies of its
    value, to be replaced after the assignment.
    """

    __slots__ = ("name", "module", "value", "publish")

    def __init__(self, name, module, value, publish=False):
        self.name = name
        self.module = module
        self.value = value
        self.publish = publish
        self.pos = None


class SetAttribute(Node):
    __slots__ = ("target", "attribute", "value")

    def __init__(self, target, attribute, value):
        self.target = target
        self.attribute = attribute
        self.value = value
        self.pos = None


class If(Node):
    __slots__ = ("test", "consequent", "alternate")

    def __init__(self, test, consequent, alternate):
        self.test = test
        self.consequent = consequent
        self.alternate = alternate
        self.pos = None


class Lambda(Node):
    """A procedure.

    `keywords` are keyword-only parameters, each false unless passed.
    """

    __slots__ = ("parameters", "rest", "keywords", "body", "name", "doc")

    def __init__(self, parameters, rest, body, *, name=None, doc=None, keywords=None):
        self.parameters = parameters
        self.rest = rest
        self.keywords = keywords
        self.body = body
        self.name = name
        self.doc = doc
        self.pos = None


class Call(Node):
    """A procedure call.

    `tail` says the call is in tail position of the procedure it's written
    in, and may leave through the trampoline. `continues` is the named let
    whose tag this calls from a tail position of that named let's own body.
    `keywords` is a list of (Python name, value) pairs, and `mapping` a value
    whose items are more keyword arguments.
    """

    __slots__ = ("function", "arguments", "tail", "continues", "keywords", "mapping")

    def __init__(self, function, arguments, *, tail=False, keywords=None, mapping=None):
        self.function = function
        self.arguments = arguments
        self.tail = tail
        self.continues = None
        self.keywords = keywords
        self.mapping = mapping
        self.pos = None


class MethodCall(Node):
    """`(.method object argument ...)`."""

    __slots__ = ("value", "method", "arguments")

    def __init__(self, value, method, arguments):
        self.value = value
        self.method = method
        self.arguments = arguments
        self.pos = None


class Primitive(Node):
    """A call of a `(scheme base)` procedure that Python has an operator for.

    `operator` is `+`, `-`, `*`, a comparison, `vector-ref`, or `vector-set!`.
    """

    __slots__ = ("operator", "arguments")
    COMPARISONS = frozenset({"==", "<", ">", "<=", ">="})

    def __init__(self, operator, arguments):
        self.operator = operator
        self.arguments = arguments
        self.pos = None

    @property
    def boolean(self):
        return self.operator in self.COMPARISONS


class CaseTest(Node):
    """Whether a variable is `eqv?` to one of a `case` clause's data."""

    __slots__ = ("variable", "data")
    boolean = True

    def __init__(self, variable, data):
        self.variable = variable
        self.data = data
        self.pos = None


class Seq(Node):
    """Expressions evaluated in order, for the value of the last."""

    __slots__ = ("items",)

    def __init__(self, items):
        self.items = items
        self.pos = None


class Let(Node):
    """Variables bound together to values computed outside their scope."""

    __slots__ = ("variables", "values", "body")

    def __init__(self, variables, values, body):
        self.variables = variables
        self.values = values
        self.body = body
        self.pos = None


class Scope(Node):
    """A body with internal definitions (`letrec*` scope).

    `items` are (variable, value) pairs for definitions and (None, expression)
    pairs for the rest, in order.
    """

    __slots__ = ("variables", "items")

    def __init__(self, variables, items):
        self.variables = variables
        self.items = items
        self.pos = None


class NamedLet(Node):
    """A named let or a `do` loop.

    `loop` is set when the tag is only ever called from tail positions of the
    body, so each such call is the next iteration and anything else the
    body's tail positions evaluate is the result. The emitter sets `simple`
    on a loop that no closure captures a variable of.
    """

    __slots__ = ("tag", "parameters", "values", "body", "tail", "loop", "name", "simple")

    def __init__(self, tag, parameters, values, body, *, tail, loop, name):
        self.tag = tag
        self.parameters = parameters
        self.values = values
        self.body = body
        self.tail = tail
        self.loop = loop
        self.name = name
        self.simple = False
        self.pos = None


class Define(Node):
    """A definition of a module variable."""

    __slots__ = ("name", "value", "forget", "publish")

    def __init__(self, name, value, forget=False, publish=False):
        self.name = name
        self.value = value
        # The name was a macro in this module, or a variable that an import
        # shared with a library, until this definition.
        self.forget = forget
        # Modules that import the variable have copies of its value.
        self.publish = publish
        self.pos = None


class DefineSyntax(Node):
    """A top-level macro definition, made again when the module is loaded.

    `rules` is the encoded `syntax-rules` data (see `syntax.encode`), or
    `transformer` the expression whose value is the transformer, such as a
    call of `er-macro-transformer`. `identifier` says that the rules are
    those of `identifier-syntax`, and `parameter` that the definition is a
    `define-syntax-parameter`.
    """

    __slots__ = ("name", "rules", "transformer", "identifier", "parameter")

    def __init__(self, name, rules=None, transformer=None, identifier=False, parameter=False):
        self.name = name
        self.rules = rules
        self.transformer = transformer
        self.identifier = identifier
        self.parameter = parameter
        self.pos = None


class Import(Node):
    """An `import` declaration. `specs` are import sets as tuples of strings and integers."""

    __slots__ = ("specs",)

    def __init__(self, specs):
        self.specs = specs
        self.pos = None


class Exports(Node):
    """The registration of a library's exports, which ends its `define-library`.

    `assigned` has the names of the exported variables that the library's
    source assigns.
    """

    __slots__ = ("specs", "assigned")

    def __init__(self, specs, assigned=()):
        self.specs = specs
        self.assigned = assigned
        self.pos = None
