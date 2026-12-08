"""The expander: source data to core forms.

`Expander.expand` takes a datum and the environment it's written in and
returns the `ir` node for it. What the head of a form means is its binding in
that environment, never its spelling: a core form (`Special`), a macro
(`SyntaxRules` or `Transformer`), or a variable, which makes the form a
procedure call.

The core forms are the bindings that `ocotillo.lang.core` exports, which
`(scheme base)` imports and re-exports. A module has none of them until it
imports them, except `import` and `define-library`. The auxiliary keywords
(`else`, `=>`, `_`, `...`, `unquote`, `unquote-splicing`) are bindings of the
same kind, so a form finds one by what the identifier means, under whatever
name the module imported it, and a variable of that name isn't one.

Tail position is tracked here, since it's a property of where a form is
written. `tail` is true for a form whose value is the value of the procedure
or named let body it's in. `loop` is the tag of the named let whose body has
this form in tail position, so that a call of the tag here can be the loop's
next iteration.
"""

from __future__ import annotations

import math
import sys
from contextvars import ContextVar
from hashlib import sha256
from pathlib import Path

from ocotillo import names
from ocotillo.lang import ir
from ocotillo.lang.syntax import (
    MISSING,
    Alias,
    Env,
    Global,
    Mark,
    ModuleEnv,
    decode,
    encode,
    identifier_q,
    interop,
    list_items,
    lookup,
    module_level,
    module_of,
    null_q,
    root,
    same_binding,
    scheme_list,
    source,
    strip,
    written_in,
)
from ocotillo.runtime import arithmetic, control_runtime, pairs
from ocotillo.runtime.pairs import Pair
from ocotillo.runtime.symbols import Symbol, intern, string_to_symbol
from ocotillo.runtime.text import MutableString

UNQUOTE = string_to_symbol("unquote")
UNQUOTE_SPLICING = string_to_symbol("unquote-splicing")
KEYWORD_MAPPING = string_to_symbol("**")

# Bundled library procedures whose Scheme spelling is also a Python builtin.
# A module that hasn't imported one must not get Python's.
LIBRARY_BUILTINS = frozenset(
    {"abs", "any", "filter", "format", "hash", "list", "map", "max", "min", "round", "zip"}
)
_PAIRS = "ocotillo.runtime.pairs"
_CONTROL = "ocotillo.runtime.control_runtime"
_KEYWORDS = "ocotillo.runtime.keywords"

# `(scheme base)` procedures whose calls compile to Python operators, by the
# identity of the procedure. `fold` operators take two or more arguments,
# left to right, and `-` is also negation. Comparisons take two or more.
_PRIMITIVES = {
    id(arithmetic.add): ("fold", "+"),
    id(arithmetic.sub): ("fold", "-"),
    id(arithmetic.mul): ("fold", "*"),
    id(arithmetic.num_eq): ("compare", "=="),
    id(arithmetic.num_lt): ("compare", "<"),
    id(arithmetic.num_gt): ("compare", ">"),
    id(arithmetic.num_le): ("compare", "<="),
    id(arithmetic.num_ge): ("compare", ">="),
    id(pairs.vector_ref): ("index", "vector-ref"),
    id(pairs.vector_set_bang): ("store", "vector-set!"),
}


def runtime(module, name):
    """Reference to a name of this implementation's runtime."""
    return ir.PyRef(module, (name,), constant=True)


class Special:
    """A core form. `handler(expander, form, env, tail, loop)` returns its node."""

    __slots__ = ("name", "handler")

    def __init__(self, name, handler):
        self.name = name
        self.handler = handler

    def __repr__(self):
        return f"#<syntax {self.name}>"


# ---------------------------------------------------------------------------
# syntax-rules
# ---------------------------------------------------------------------------


class _Repeated(list):
    """What a pattern variable under an ellipsis matched: one item per repetition."""

    __slots__ = ()


class SyntaxRules:
    """A `syntax-rules` macro and the environment it was defined in."""

    __slots__ = (
        "name", "env", "ellipsis", "literals", "written_literals", "rules", "data",
        "_variables", "_meanings",
    )

    def __init__(self, name, env, ellipsis=None, literals=(), rules=(), data=None):
        self.name = name
        self.env = env
        self.ellipsis = ellipsis
        self.literals = frozenset(literals)
        self.written_literals = tuple(literals)
        self.rules = rules
        # The encoded rules of a macro made by generated Python, decoded on
        # first use.
        self.data = data
        self._variables = {}
        # What each identifier of the rules means where the macro was defined.
        self._meanings = {}

    def __repr__(self):
        return f"#<macro {self.name}>"

    @classmethod
    def parse(cls, spec, env, name):
        """The macro for the form `(syntax-rules [ellipsis] (literal ...) rule ...)`."""
        parts = list_items(spec.cdr, "syntax-rules")
        ellipsis = None
        if parts and identifier_q(parts[0]):
            ellipsis = parts.pop(0)
        if not parts:
            raise SyntaxError("syntax-rules requires a list of literals")
        try:
            literals = list_items(parts[0])
        except SyntaxError:
            raise SyntaxError("syntax-rules literals must be a list") from None
        if not all(identifier_q(literal) for literal in literals):
            raise SyntaxError("syntax-rules literals must be identifiers")
        rules = []
        for rule in parts[1:]:
            try:
                pattern, template = list_items(rule)
            except (SyntaxError, ValueError):
                raise SyntaxError(
                    "each syntax-rules clause must be (pattern template)"
                ) from None
            if pattern.__class__ is not Pair:
                raise SyntaxError("macro pattern requires a leading keyword")
            rules.append((pattern, template))
        macro = cls(name, env, ellipsis, literals, tuple(rules))
        for pattern, _ in rules:
            macro._check_pattern(pattern.cdr)
        return macro

    def encoded(self, module):
        """The rules as Python literal data for `decode_rules`."""
        datum = scheme_list(
            [
                False if self.ellipsis is None else self.ellipsis,
                scheme_list(self.written_literals),
                *(scheme_list([pattern, template]) for pattern, template in self.rules),
            ]
        )
        return encode(datum, module)

    def _load(self):
        ellipsis, literals, *rules = list_items(decode(self.data, self.env))
        self.ellipsis = None if ellipsis is False else ellipsis
        self.written_literals = tuple(list_items(literals))
        self.literals = frozenset(self.written_literals)
        self.rules = tuple(tuple(list_items(rule)) for rule in rules)
        self.data = None

    # -- Patterns -----------------------------------------------------------

    def _meaning(self, identifier):
        """What an identifier of the rules means where the macro was defined."""
        meaning = self._meanings.get(identifier)
        if meaning is None:
            meaning = self._meanings[identifier] = lookup(identifier, self.env)
        return meaning

    def _ellipsis_q(self, datum):
        kind = datum.__class__
        if kind is not Symbol and kind is not Alias:
            return False
        # A literal that's spelled like the ellipsis is a literal.
        if datum in self.literals:
            return False
        if self.ellipsis is not None:
            return datum == self.ellipsis
        return self._meaning(datum) is ELLIPSIS

    def _underscore_q(self, identifier):
        return self._meaning(identifier) is UNDERSCORE

    def _check_pattern(self, pattern):
        while pattern.__class__ is Pair:
            if self._ellipsis_q(pattern.car):
                raise SyntaxError("ellipsis must follow a repeat pattern")
            self._check_pattern(pattern.car)
            pattern = pattern.cdr
            if pattern.__class__ is Pair and self._ellipsis_q(pattern.car):
                pattern = pattern.cdr
                rest = pattern
                while rest.__class__ is Pair:
                    if self._ellipsis_q(rest.car):
                        raise SyntaxError(
                            "only one ellipsis per pattern level is supported"
                        )
                    rest = rest.cdr
        if pattern.__class__ is list:
            self._check_pattern(scheme_list(pattern))

    def _pattern_variables(self, pattern):
        found = self._variables.get(id(pattern))
        if found is None:
            found = []
            self._collect_variables(pattern, found)
            self._variables[id(pattern)] = found
        return found

    def _collect_variables(self, pattern, found):
        kind = pattern.__class__
        if kind is Symbol or kind is Alias:
            if (
                pattern not in self.literals
                and not self._ellipsis_q(pattern)
                and not self._underscore_q(pattern)
            ):
                found.append(pattern)
        elif kind is Pair:
            while pattern.__class__ is Pair:
                self._collect_variables(pattern.car, found)
                pattern = pattern.cdr
            self._collect_variables(pattern, found)
        elif kind is list:
            for item in pattern:
                self._collect_variables(item, found)

    def _match(self, pattern, form, bindings, use_env):
        while True:
            kind = pattern.__class__
            if kind is Pair:
                rest = pattern.cdr
                if rest.__class__ is Pair and self._ellipsis_q(rest.car):
                    return self._match_repeat(pattern.car, rest.cdr, form, bindings, use_env)
                if form.__class__ is not Pair:
                    return False
                if not self._match(pattern.car, form.car, bindings, use_env):
                    return False
                pattern = rest
                form = form.cdr
                continue
            if kind is Symbol or kind is Alias:
                if pattern in self.literals:
                    return identifier_q(form) and same_binding(
                        form, use_env, pattern, self.env
                    )
                if not self._underscore_q(pattern):
                    bindings[pattern] = form
                return True
            if kind is tuple:
                return null_q(form)
            if kind is list:
                return form.__class__ is list and self._match(
                    scheme_list(pattern), scheme_list(form), bindings, use_env
                )
            from ocotillo.runtime.base_runtime import equal_q

            return equal_q(pattern, form)

    def _match_repeat(self, repeated, after, form, bindings, use_env):
        """Match `repeated ... . after`: as many items as leave enough for `after`."""
        fixed = []
        while after.__class__ is Pair:
            fixed.append(after.car)
            after = after.cdr
        items = []
        while form.__class__ is Pair:
            items.append(form.car)
            form = form.cdr
        count = len(items) - len(fixed)
        if count < 0:
            return False
        variables = self._pattern_variables(repeated)
        columns = [_Repeated() for _ in variables]
        for item in items[:count]:
            matched = {}
            if not self._match(repeated, item, matched, use_env):
                return False
            for variable, column in zip(variables, columns):
                column.append(matched[variable])
        bindings.update(zip(variables, columns))
        for pattern, item in zip(fixed, items[count:]):
            if not self._match(pattern, item, bindings, use_env):
                return False
        return self._match(after, form, bindings, use_env)

    # -- Templates ----------------------------------------------------------

    def _instantiate(self, template, bindings, alias):
        kind = template.__class__
        if kind is Symbol or kind is Alias:
            value = bindings.get(template, MISSING)
            if value is MISSING:
                if "." in (template if kind is Symbol else root(template)):
                    attribute = self._attribute(template, bindings)
                    if attribute is not None:
                        return attribute
                return alias(template)
            if value.__class__ is _Repeated:
                raise SyntaxError(
                    f"repeated variable {source(template)} used outside ellipsis"
                )
            return value
        if kind is Pair:
            if self._ellipsis_q(template.car):
                rest = template.cdr
                if rest.__class__ is Pair and null_q(rest.cdr):
                    return self._escaped(rest.car, bindings, alias)
                raise SyntaxError("ellipsis must follow a template fragment")
            return self._instantiate_list(template, bindings, alias)
        if kind is list:
            return list_items(
                self._instantiate_list(scheme_list(template), bindings, alias)
            )
        return template

    def _attribute(self, template, bindings):
        """The form for `variable.attribute` in a template, or None.

        Under the dot syntax, only what comes before the first dot is an
        identifier. Where that's a pattern variable, the name is an attribute
        of what the variable matched.
        """
        how = interop(root(template))
        if how is None or how[0] != "attribute":
            return None
        value = bindings.get(_respell(template, how[1]), MISSING)
        if value is MISSING:
            return None
        if not written_in(template, module_of(self.env)).binds(DOT_SYNTAX):
            return None
        if value.__class__ is _Repeated:
            raise SyntaxError(
                f"repeated variable {source(template)} used outside ellipsis"
            )
        return scheme_list([ATTRIBUTE, value, *how[2]])

    def _escaped(self, template, bindings, alias):
        """`(... template)`: `template` with its ellipses as ordinary identifiers."""
        kind = template.__class__
        if kind is Pair:
            items = []
            while template.__class__ is Pair:
                items.append(self._escaped(template.car, bindings, alias))
                template = template.cdr
            return scheme_list(items, self._escaped(template, bindings, alias))
        if kind is list:
            return [self._escaped(item, bindings, alias) for item in template]
        if (kind is Symbol or kind is Alias) and self._ellipsis_q(template):
            return alias(template)
        return self._instantiate(template, bindings, alias)

    def _instantiate_list(self, template, bindings, alias):
        items = []
        while template.__class__ is Pair:
            item = template.car
            template = template.cdr
            depth = 0
            while template.__class__ is Pair and self._ellipsis_q(template.car):
                depth += 1
                template = template.cdr
            if depth:
                items.extend(self._repeat(item, bindings, alias, depth))
            else:
                items.append(self._instantiate(item, bindings, alias))
        tail = () if null_q(template) else self._instantiate(template, bindings, alias)
        return scheme_list(items, tail)

    def _repeat(self, template, bindings, alias, depth):
        variables = [
            variable
            for variable in self._pattern_variables(template)
            if bindings.get(variable).__class__ is _Repeated
        ]
        if not variables:
            raise SyntaxError("template ellipsis has no repeated pattern variable")
        lengths = {len(bindings[variable]) for variable in variables}
        if len(lengths) != 1:
            raise SyntaxError(
                "template ellipsis repeats pattern variables that matched "
                "different numbers of items"
            )
        results = []
        for index in range(lengths.pop()):
            inner = dict(bindings)
            for variable in variables:
                inner[variable] = bindings[variable][index]
            if depth > 1:
                results.extend(self._repeat(template, inner, alias, depth - 1))
            else:
                results.append(self._instantiate(template, inner, alias))
        return results

    def expand(self, form, use_env):
        if self.data is not None:
            self._load()
        arguments = form.cdr
        for pattern, template in self.rules:
            bindings = {}
            if self._match(pattern.cdr, arguments, bindings, use_env):
                mark = Mark(self.env)
                renames = {}

                def alias(identifier):
                    renamed = renames.get(identifier)
                    if renamed is None:
                        renamed = renames[identifier] = Alias(identifier, mark)
                    return renamed

                try:
                    return self._instantiate(template, bindings, alias)
                except SyntaxError as error:
                    raise SyntaxError(f"{self.name}: {error.msg}") from None
        raise SyntaxError(f"no syntax-rules pattern matched for {self.name}")


class Transformer:
    """A macro whose expansion a procedure computes (`er-macro-transformer`).

    The procedure gets the form, a `rename` procedure that gives an identifier
    the meaning it has where the macro was defined, and a `compare` procedure
    that tells whether two identifiers mean the same thing.
    """

    __slots__ = ("name", "env", "procedure")

    def __init__(self, name, env, procedure):
        self.name = name
        self.env = env
        self.procedure = procedure

    def __repr__(self):
        return f"#<macro {self.name}>"

    def expand(self, form, use_env):
        mark = Mark(self.env)
        renames = {}

        def rename(identifier):
            if not identifier_q(identifier):
                raise TypeError(f"rename expected an identifier, got {identifier!r}")
            renamed = renames.get(identifier)
            if renamed is None:
                renamed = renames[identifier] = Alias(identifier, mark)
            return renamed

        def compare(first, second):
            return (
                identifier_q(first)
                and identifier_q(second)
                and same_binding(first, use_env, second, use_env)
            )

        return self.procedure(form, rename, compare)


_MACROS = (SyntaxRules, Transformer)


def define_syntax(globals, name, data):
    """Give the module a `syntax-rules` macro from its encoded rules.

    Generated Python calls this for a top-level `define-syntax`.
    """
    module = ModuleEnv.of(globals)
    module.macros[name] = SyntaxRules(names.demunge(name), module, data=data)


def define_transformer(globals, name, procedure):
    """Give the module a macro that `procedure` expands."""
    module = ModuleEnv.of(globals)
    module.macros[name] = Transformer(names.demunge(name), module, procedure)


def forget_macro(globals, name):
    """Remove the module's macro `name`, which a definition has replaced."""
    ModuleEnv.of(globals).macros.pop(name, None)


def unbound_identifier(name):
    """Raise the evaluation error for a missing Scheme binding."""
    raise NameError(f"unbound identifier: {name}", name=name)


# ---------------------------------------------------------------------------
# The expander
# ---------------------------------------------------------------------------


def _spelled_q(datum, symbol):
    """Whether `datum` is an identifier written as `symbol`."""
    kind = datum.__class__
    return (kind is Symbol or kind is Alias) and root(datum) is symbol


def _means_q(datum, keyword, env):
    """Whether `datum` is an identifier that means the syntax `keyword` in `env`."""
    kind = datum.__class__
    return (kind is Symbol or kind is Alias) and lookup(datum, env) is keyword


def _unquote_q(datum, keyword, symbol, env):
    """Whether `datum` is `unquote` (or `unquote-splicing`) in a quasiquote template.

    That's the keyword under the name the module imported it, and also the
    plain spelling where the module has given it no meaning, so that `,x`
    needs no import beyond `quasiquote`.
    """
    kind = datum.__class__
    if kind is not Symbol and kind is not Alias:
        return False
    binding = lookup(datum, env)
    if binding is keyword:
        return True
    return (
        binding.__class__ is Global
        and root(datum) is symbol
        and binding.name not in binding.module.globals
    )


def _python_name(identifier):
    return names.rename_keyword(str(root(identifier)))


class Expander:
    """Expands forms for one module.

    `evaluate` computes the value of a node now, which a local
    `er-macro-transformer` needs for its procedure. `positions` maps the id of
    each pair the reader made to its offset in the source text.
    """

    def __init__(self, module, *, filename=None, positions=None, evaluate=None):
        self.module = module
        self.filename = filename
        self.positions = {} if positions is None else positions
        self.evaluate = evaluate
        # The offset of the innermost form with a known position, for errors.
        self.offset = None

    # -- Top level ----------------------------------------------------------

    def toplevel(self, form):
        """Yield the nodes of a top-level form, each to be evaluated before the next.

        `begin`, `include`, and `define-library` are spliced, so that the
        definitions and macros of one form are there for the forms after it.
        """
        module = self.module
        pending = [form]
        while pending:
            form = pending.pop()
            module.form += 1
            form, binding = self.head_expand(form, module)
            if binding is BEGIN:
                forms = list_items(form.cdr, "begin")
                self._introduce_definitions(forms)
                pending.extend(reversed(forms))
            elif binding is INCLUDE or binding is INCLUDE_CI:
                pending.extend(
                    reversed(self.include_forms(form, fold_case=binding is INCLUDE_CI))
                )
            elif binding is DEFINE_LIBRARY:
                yield from self._library(form)
            elif binding is DEFINE:
                identifier, value = self._parse_define(form)
                how = self.access(identifier)
                if how is not None:
                    yield self._at(form, self._define_python(identifier, how, value, module))
                    continue
                name, forget = self._define_global(identifier)
                yield self._at(form, ir.Define(name, value(module, name), forget))
            elif binding is DEFINE_SYNTAX:
                yield self._at(form, self._define_syntax_global(form))
            else:
                yield self.expand(form, module)

    def _introduce_definitions(self, forms):
        """Name the variables that the forms of a macro's `begin` define.

        That's done before any of them is expanded, so that one of the
        definitions can refer to a later one.
        """
        module = self.module
        for form in forms:
            if (
                form.__class__ is Pair
                and form.cdr.__class__ is Pair
                and self.head_binding(form, module) is DEFINE
            ):
                target = form.cdr.car
                if target.__class__ is Pair:
                    target = target.car
                if target.__class__ is Alias and self.access(target) is None:
                    module.introduce(target)

    def _library(self, form):
        """Yield the nodes of `(define-library name declaration ...)`."""
        from ocotillo.lang import derived

        parts = list_items(form.cdr, "define-library")
        if not parts:
            raise SyntaxError("define-library requires a library name")
        exports = []
        seen = set()

        def declare(declaration):
            if declaration.__class__ is not Pair or not identifier_q(declaration.car):
                raise SyntaxError("define-library clauses must be non-empty lists")
            operator = root(declaration.car).name
            body = list_items(declaration.cdr, "define-library clause")
            if operator == "export":
                for spec in body:
                    spec = _export_spec(spec)
                    external = spec if spec.__class__ is str else spec[2]
                    if external in seen:
                        raise SyntaxError(
                            f"duplicate define-library export: {names.demunge(external)}"
                        )
                    seen.add(external)
                    exports.append(spec)
            elif operator == "import":
                if body:
                    yield ir.Import(tuple(import_spec(spec) for spec in body))
            elif operator == "begin":
                for item in body:
                    yield from self.toplevel(item)
            elif operator in ("include", "include-ci"):
                for item in self.include_forms(declaration, fold_case=operator != "include"):
                    yield from self.toplevel(item)
            elif operator == "include-library-declarations":
                for item in self.include_forms(declaration):
                    yield from declare(item)
            elif operator == "cond-expand":
                for item in derived.cond_expand_body(body, "define-library cond-expand"):
                    yield from declare(item)
            else:
                raise SyntaxError(f"unsupported define-library clause: {operator}")

        for declaration in parts[1:]:
            yield from declare(declaration)
        yield ir.Exports(tuple(exports))

    # -- Forms --------------------------------------------------------------

    def _at(self, form, node):
        if node.pos is None:
            node.pos = self.positions.get(id(form))
        return node

    def head_binding(self, form, env):
        """What the head of the pair `form` means, if it's syntax."""
        head = form.car
        kind = head.__class__
        if kind is Symbol or kind is Alias:
            return self.access(head) or lookup(head, env)
        if kind is Special or kind in _MACROS:
            return head
        return None

    def access(self, identifier):
        """How `identifier` reaches into Python, as `interop` has it, or None.

        It does where the module whose source has it imports the dot syntax.
        Anywhere else it's an identifier like any other. A template's
        `variable.attribute` is the form `(ATTRIBUTE expression name ...)`,
        which is `("form", expression, names)` here.
        """
        if identifier.__class__ is Pair:
            if identifier.car is ATTRIBUTE:
                base, *attributes = list_items(identifier.cdr)
                return ("form", base, attributes)
            return None
        symbol = identifier
        while symbol.__class__ is Alias:
            symbol = symbol.symbol
        if symbol.__class__ is not Symbol or "." not in symbol:
            return None
        how = interop(symbol)
        if how is None or not written_in(identifier, self.module).binds(DOT_SYNTAX):
            return None
        return how

    def _python(self, identifier, how, env):
        """The node for an identifier that reaches into Python."""
        if how[0] == "python":
            return ir.PyRef(how[1], how[2])
        if how[0] == "method":
            raise SyntaxError(f"{source(identifier)} is a method name, which must be called")
        return ir.Attribute(self._reference(_respell(identifier, how[1]), env), how[2])

    def _set_python(self, identifier, how, value, env):
        """The node that assigns what an identifier reaches in Python."""
        if how[0] == "method":
            raise SyntaxError(f"{source(identifier)} is a method name, which can't be assigned")
        *path, attribute = how[2]
        if how[0] == "python":
            return ir.SetAttribute(ir.PyRef(how[1], path), attribute, value)
        if how[0] == "form":
            base = self.expand(how[1], env)
        else:
            base = self._reference(_respell(identifier, how[1]), env)
        if path:
            base = ir.Attribute(base, path)
        return ir.SetAttribute(base, attribute, value)

    def _variable_name(self, identifier, what):
        """Check that `identifier` can be bound: it's one, and isn't Python's."""
        if not identifier_q(identifier):
            raise SyntaxError(f"{what} must be an identifier, got {source(identifier)}")
        if self.access(identifier) is not None:
            raise SyntaxError(
                f"{source(identifier)} reaches into Python under the dot syntax, "
                f"so it can't be {what}"
            )

    def head_expand(self, form, env):
        """Expand `form` until its head isn't a macro. Returns it with the head's meaning."""
        while form.__class__ is Pair:
            offset = self.positions.get(id(form))
            if offset is not None:
                self.offset = offset
            binding = self.head_binding(form, env)
            if binding.__class__ not in _MACROS:
                return form, binding
            form = binding.expand(form, env)
        return form, None

    def expand(self, form, env, tail=False, loop=None):
        kind = form.__class__
        if kind is Pair:
            form, binding = self.head_expand(form, env)
            if form.__class__ is Pair:
                if binding.__class__ is Special:
                    node = binding.handler(self, form, env, tail, loop)
                else:
                    node = self._application(form, binding, env, tail, loop)
                return self._at(form, node)
            kind = form.__class__
        if kind is Symbol or kind is Alias:
            return self._reference(form, env)
        if isinstance(form, ir.Node):
            return form
        if kind is list or kind is MutableString:
            return ir.Const(strip(form))
        return ir.Const(form)

    def _reference(self, identifier, env):
        how = self.access(identifier)
        if how is not None:
            return self._python(identifier, how, env)
        binding = lookup(identifier, env)
        kind = binding.__class__
        if kind is ir.Variable:
            binding.references += 1
            return ir.LocalRef(binding)
        if kind is Global:
            return self._global(identifier, binding, env)
        # A syntax keyword where a variable is expected. A module can have a
        # variable of the same name.
        name = _python_name(identifier)
        if identifier.__class__ is Symbol and name in self.module.globals:
            return ir.GlobalRef(name)
        raise SyntaxError(f"{source(identifier)}: syntax keyword used as a variable")

    def _global(self, identifier, binding, env):
        name = binding.name
        module = binding.module
        if not name.isidentifier():
            raise SyntaxError(f"invalid identifier: {source(identifier)}")
        if module is self.module:
            if name in LIBRARY_BUILTINS and name not in module.globals:
                return ir.GlobalRef(name, checked=True)
            return ir.GlobalRef(name)
        # A macro's free identifier: the variable of the module that defined
        # the macro. If this module imported the same procedure under the
        # same name, its own variable will do.
        here = self.module.known_value(name)
        if here is not MISSING and here is binding.value() and callable(here):
            return ir.GlobalRef(name)
        return ir.GlobalRef(name, module.name)

    def _known_value(self, binding):
        """The value a module variable is sure to have, or `MISSING`."""
        if binding.module is self.module:
            return self.module.known_value(binding.name)
        return binding.value()

    def _application(self, form, binding, env, tail, loop):
        try:
            items = list_items(form)
        except SyntaxError:
            raise SyntaxError(f"a procedure call must be a proper list: {source(form)}") from None
        head = items[0]
        value = MISSING
        if binding.__class__ is Global:
            value = self._known_value(binding)
        elif binding.__class__ is tuple:
            # The head reaches into Python.
            if binding[0] == "method":
                if len(items) < 2:
                    raise SyntaxError(f"{source(head)} requires an object to call it on")
                target = self.expand(items[1], env)
                arguments = [self.expand(item, env) for item in items[2:]]
                return ir.MethodCall(target, binding[1], arguments)
            if binding[0] == "python":
                value = _python_value(binding[1], binding[2])
        elif head.__class__ is ir.PyRef:
            value = _python_value(head.module, head.attributes)
        elif head.__class__ is Pair and len(items) > 1:
            # ((lambda (x ...) body ...) value ...) binds without a call.
            inner, inner_binding = self.head_expand(head, env)
            if inner_binding is LAMBDA and inner.__class__ is Pair:
                node = self._immediate(inner, items[1:], env, tail, loop)
                if node is not None:
                    return node
            head = inner
        function = self.expand(head, env)
        arguments = [self.expand(item, env) for item in items[1:]]
        if value is not MISSING:
            primitive = _PRIMITIVES.get(id(value))
            if primitive is not None:
                node = _primitive(*primitive, arguments)
                if node is not None:
                    return node
            # A call that can't hand back a pending tail call needn't go
            # through the trampoline: a Python function, or a Scheme
            # procedure that makes no tail calls of its own.
            if tail and callable(value) and not control_runtime.is_trampoline(value):
                tail = False
        call = ir.Call(function, arguments, tail=tail)
        if (
            loop is not None
            and function.__class__ is ir.LocalRef
            and function.variable is loop
            and len(arguments) == loop.arity
        ):
            call.continues = loop
            loop.self_calls.append(call)
        return call

    def _immediate(self, procedure, values, env, tail, loop):
        parts = procedure.cdr
        if parts.__class__ is not Pair:
            return None
        formals = parts.car
        parameters = []
        while formals.__class__ is Pair:
            parameters.append(formals.car)
            formals = formals.cdr
        if not null_q(formals) or len(parameters) != len(values):
            return None
        return self._let(
            [(parameter, value) for parameter, value in zip(parameters, values)],
            parts.cdr,
            env,
            tail,
            loop,
            "lambda",
        )

    # -- Bodies -------------------------------------------------------------

    def body(self, forms, env, tail=False, loop=None, sequence=None):
        """Expand a body: its definitions, then at least one expression.

        Definitions are scanned first, so that every form of the body sees
        them (`letrec*` scope). Where a definition would define a module
        variable, the forms are expanded in order instead.

        `sequence` names the form when the forms are those of a `begin`
        where an expression goes, which needs one form and may define
        anywhere.
        """
        if sequence is not None and not forms:
            raise SyntaxError(f"{sequence} needs an expression")
        toplevel = module_level(env)
        frame = Env(env, local=not toplevel)
        items = []
        variables = []
        # Whether the body's expressions have begun.
        expressions = False
        pending = list(reversed(forms))
        while pending:
            form, binding = self.head_expand(pending.pop(), frame)
            if binding is BEGIN:
                forms = list_items(form.cdr, "begin")
                # An empty `begin` is for where definitions go.
                if not forms and (expressions or sequence is not None):
                    raise SyntaxError("begin needs an expression")
                self._introduce_definitions(forms)
                pending.extend(reversed(forms))
            elif binding is INCLUDE or binding is INCLUDE_CI:
                pending.extend(
                    reversed(self.include_forms(form, fold_case=binding is INCLUDE_CI))
                )
            elif (binding is DEFINE or binding is DEFINE_SYNTAX) and expressions and sequence is None:
                raise SyntaxError(
                    f"a definition must come before its body's expressions: {source(form)}"
                )
            elif binding is DEFINE:
                identifier, value = self._parse_define(form)
                how = self.access(identifier)
                if how is not None:
                    items.append((form, _PYTHON, (identifier, how, value), False))
                elif toplevel:
                    name, forget = self._define_global(identifier)
                    items.append((form, name, value, forget))
                else:
                    if frame.get(identifier).__class__ is ir.Variable:
                        raise SyntaxError(
                            f"duplicate internal define name: {source(identifier)}"
                        )
                    variable = ir.Variable(root(identifier))
                    frame.bind(identifier, variable)
                    variables.append(variable)
                    items.append((form, variable, value, False))
            elif binding is DEFINE_SYNTAX:
                identifier, macro = self._parse_define_syntax(form, frame)
                frame.bind(identifier, macro)
            else:
                expressions = True
                items.append((form, None, None, False))
        if sequence is None and not expressions:
            raise SyntaxError("a body needs an expression after its definitions")
        if not items:
            return ir.Const(())
        nodes = []
        last = len(items) - 1
        for index, (form, target, value, forget) in enumerate(items):
            if target is None:
                final = index == last
                node = self.expand(form, frame, tail and final, loop if final else None)
            elif target is _PYTHON:
                node = self._at(form, self._define_python(*value, frame))
                target = None
            elif toplevel:
                node = self._at(form, ir.Define(target, value(frame, target), forget))
            else:
                node = value(frame, _python_name(target.name))
            nodes.append((target if not toplevel else None, node))
        if items[-1][1] is not None:
            nodes.append((None, ir.Const(None)))
        if variables:
            return ir.Scope(variables, nodes)
        if len(nodes) == 1:
            return nodes[0][1]
        return ir.Seq([node for _, node in nodes])

    def _define_python(self, identifier, how, value, env):
        """The node for a definition of a name that reaches into Python: it's assigned."""
        if how[0] == "method":
            raise SyntaxError(f"{source(identifier)} is a method name, which can't be defined")
        return self._set_python(identifier, how, value(env, how[2][-1]), env)

    def _parse_define(self, form):
        """The identifier a `define` form defines, and a function expanding its value."""
        parts = form.cdr
        if parts.__class__ is not Pair:
            raise SyntaxError("define requires a name")
        head = parts.car
        rest = parts.cdr
        if head.__class__ is Pair and head.car is not ATTRIBUTE:
            identifier = head.car
            if not identifier_q(identifier):
                raise SyntaxError("function-style define requires a name")
            formals = head.cdr
            return identifier, lambda env, name: self._lambda(formals, rest, env, name)
        if not identifier_q(head) and head.__class__ is not Pair:
            raise SyntaxError(f"define requires a name, got {source(head)}")
        if not (rest.__class__ is Pair and null_q(rest.cdr)):
            raise SyntaxError("value-style define requires exactly one value")

        def value(env, name):
            node = self.expand(rest.car, env)
            if node.__class__ is ir.Lambda and node.name is None:
                node.name = name
            return node

        return head, value

    def _define_global(self, identifier):
        """The module variable a top-level definition of `identifier` sets."""
        module = self.module
        if identifier.__class__ is Alias:
            name = module.introduce(identifier)
        else:
            name = names.rename_keyword(str(identifier))
            if not name.isidentifier():
                raise SyntaxError(f"cannot define {source(identifier)}")
        # A definition shadows a macro of the same name: now, for the rest of
        # this source, and when the module runs, for its importers.
        forget = module.macros.pop(name, None) is not None
        module.defined[name] = module.form
        remaining = module.upcoming.get(name)
        if remaining is not None:
            if remaining > 1:
                module.upcoming[name] = remaining - 1
            else:
                del module.upcoming[name]
        return name, forget

    def _parse_define_syntax(self, form, env):
        try:
            identifier, spec = list_items(form.cdr)
        except (SyntaxError, ValueError):
            raise SyntaxError("define-syntax requires a name and a transformer") from None
        if not identifier_q(identifier):
            raise SyntaxError("define-syntax requires a name and a transformer")
        self._variable_name(identifier, "a macro")
        return identifier, self.transformer(spec, env, source(identifier))

    def transformer(self, spec, env, name):
        """The macro that a transformer spec in `env` makes."""
        spec, binding = self.head_expand(spec, env)
        if binding is SYNTAX_RULES:
            return SyntaxRules.parse(spec, env, name)
        if binding is ER_MACRO_TRANSFORMER:
            procedure = self._transformer_procedure(spec, env)
            if self.evaluate is None:
                raise SyntaxError("er-macro-transformer can't be evaluated here")
            return Transformer(name, env, self.evaluate(procedure))
        raise SyntaxError(
            f"{name}: a transformer must be syntax-rules or er-macro-transformer"
        )

    def _transformer_procedure(self, spec, env):
        try:
            (procedure,) = list_items(spec.cdr)
        except (SyntaxError, ValueError):
            raise SyntaxError("er-macro-transformer requires one procedure") from None
        return self.expand(procedure, env)

    def _define_syntax_global(self, form):
        module = self.module
        try:
            identifier, spec = list_items(form.cdr)
        except (SyntaxError, ValueError):
            raise SyntaxError("define-syntax requires a name and a transformer") from None
        if not identifier_q(identifier):
            raise SyntaxError("define-syntax requires a name and a transformer")
        self._variable_name(identifier, "a macro")
        if identifier.__class__ is Alias:
            name = module.introduce(identifier)
        else:
            name = names.rename_keyword(str(identifier))
        spec, binding = self.head_expand(spec, module)
        if binding is SYNTAX_RULES:
            macro = SyntaxRules.parse(spec, module, source(identifier))
            return ir.DefineSyntax(name, rules=macro.encoded(module))
        if binding is ER_MACRO_TRANSFORMER:
            return ir.DefineSyntax(name, procedure=self._transformer_procedure(spec, module))
        raise SyntaxError(
            f"{source(identifier)}: a transformer must be syntax-rules or er-macro-transformer"
        )

    # -- Procedures and binding forms ---------------------------------------

    def _lambda(self, formals, body, env, name=None, keywords=None):
        frame = Env(env)
        parameters = []
        while formals.__class__ is Pair:
            parameters.append(self._bind(formals.car, frame, "a formal"))
            formals = formals.cdr
        rest = None if null_q(formals) else self._bind(formals, frame, "a rest formal")
        if keywords is not None:
            keywords = [self._bind_keyword(keyword_, frame) for keyword_ in keywords]
        body = list_items(body, "a procedure body")
        doc = None
        if len(body) > 1 and body[0].__class__ in (str, MutableString):
            doc = str(body[0])
            body = body[1:]
        node = ir.Lambda(parameters, rest, None, name=name, doc=doc, keywords=keywords)
        # The trampoline passes positional arguments only, so a procedure that
        # takes keywords makes its tail calls as ordinary calls.
        node.body = self.body(body, frame, keywords is None)
        return node

    def _bind(self, identifier, frame, what="a variable"):
        self._variable_name(identifier, what)
        if identifier in frame.bindings:
            raise SyntaxError(f"duplicate binding: {source(identifier)}")
        variable = ir.Variable(root(identifier))
        frame.bind(identifier, variable)
        return variable

    def _bind_keyword(self, identifier, frame):
        if not identifier_q(identifier):
            raise SyntaxError("lambda/kw formals and keywords must be symbols")
        variable = self._bind(identifier, frame)
        variable.fixed = _keyword_name(identifier)
        return variable

    def _let(self, bindings, body, env, tail, loop, form_name):
        values = [self.expand(value, env) for _, value in bindings]
        frame = Env(env)
        variables = [self._bind(identifier, frame) for identifier, _ in bindings]
        node = self.body(list_items(body, f"{form_name} body"), frame, tail, loop)
        if not variables:
            return node
        return ir.Let(variables, values, node)

    def _named_let(self, tag, bindings, body, env, tail):
        if not identifier_q(tag):
            raise SyntaxError("named let requires a name")
        values = [self.expand(value, env) for _, value in bindings]
        outer = Env(env)
        variable = self._bind(tag, outer)
        variable.arity = len(bindings)
        frame = Env(outer)
        parameters = [self._bind(identifier, frame) for identifier, _ in bindings]
        node = self.body(list_items(body, "named let body"), frame, True, variable)
        # A tag that's only ever called from the body's tail positions is a
        # loop: each call is the next iteration.
        is_loop = not variable.assigned and variable.references == len(variable.self_calls)
        if not is_loop:
            for call in variable.self_calls:
                call.continues = None
        return ir.NamedLet(
            variable, parameters, values, node,
            tail=tail, loop=is_loop, name=_python_name(tag),
        )

    # -- Source files -------------------------------------------------------

    def include_forms(self, form, fold_case=False):
        """The forms of the files that an `include` form names."""
        from ocotillo.lang.read import read_source

        name = "include-ci" if fold_case else "include"
        paths = list_items(form.cdr, name)
        if not paths:
            raise SyntaxError(f"{name} requires at least one filename")
        # Under the dot syntax, a name in a Python module keeps its case.
        keep = _python_module_name_q if fold_case and self.module.binds(DOT_SYNTAX) else None
        forms = []
        for path in paths:
            if path.__class__ not in (str, MutableString):
                raise SyntaxError("include filenames must be string literals")
            path = Path(str(path))
            if not path.is_absolute():
                if not self.filename:
                    raise SyntaxError("cannot resolve include without a current source file")
                path = Path(self.filename).resolve().parent / path
            forms.extend(
                read_source(source_text(path), str(path), fold_case=fold_case, keep_case=keep)
            )
        return forms


def written_definitions(forms, found):
    """Count, by variable name, the definitions written in top-level `forms`.

    This reads the text only, before anything is expanded, so it misses the
    definitions that macros make and counts a `define` that isn't the usual
    one. It's a hint for `ModuleEnv.known_value`.
    """
    for form in forms:
        while form.__class__ is Pair and form.car.__class__ is Symbol:
            head = form.car.name
            rest = form.cdr
            if head == "define" and rest.__class__ is Pair:
                target = rest.car
                if target.__class__ is Pair:
                    target = target.car
                if target.__class__ is Symbol:
                    name = names.rename_keyword(str(target))
                    found[name] = found.get(name, 0) + 1
            elif head == "begin":
                _written_definitions_in(rest, found)
            elif head == "define-library" and rest.__class__ is Pair:
                declarations = rest.cdr
                while declarations.__class__ is Pair:
                    declaration = declarations.car
                    if (
                        declaration.__class__ is Pair
                        and declaration.car.__class__ is Symbol
                        and declaration.car.name == "begin"
                    ):
                        _written_definitions_in(declaration.cdr, found)
                    declarations = declarations.cdr
            break
    return found


def _written_definitions_in(body, found):
    forms = []
    while body.__class__ is Pair:
        forms.append(body.car)
        body = body.cdr
    written_definitions(forms, found)


# While a build compiles the bundled libraries, the digest of every source
# file read, by absolute path.
source_dependencies: ContextVar[dict[str, str] | None] = ContextVar(
    "source_dependencies", default=None
)


def source_text(path):
    """The text of a source file, noted as a dependency of the build in progress."""
    text = Path(path).read_text("utf8")
    if (dependencies := source_dependencies.get()) is not None:
        dependencies[str(Path(path).absolute())] = sha256(text.encode("utf8")).hexdigest()
    return text


def _python_module_name_q(spelling):
    how = interop(spelling)
    return how is not None and how[0] == "python"


def _respell(identifier, spelling):
    """`identifier` as its macro expansion would have introduced `spelling`."""
    if identifier.__class__ is Alias:
        return Alias(_respell(identifier.symbol, spelling), identifier.mark)
    return intern(spelling)


def _python_value(module, attributes):
    """The value of `module..attributes` now, if the module is loaded."""
    value = sys.modules.get(module, MISSING)
    for attribute in attributes:
        if value is MISSING:
            break
        value = getattr(value, attribute, MISSING)
    return value


def _atom_q(node):
    kind = node.__class__
    if kind is ir.LocalRef:
        return True
    if kind is ir.GlobalRef:
        return not node.checked
    if kind is ir.Const:
        value = node.value
        return value.__class__ is int or (
            value.__class__ is float and math.isfinite(value)
        )
    return False


def _primitive(kind, operator, arguments):
    """The node for a call of a `(scheme base)` procedure that Python has an operator for.

    Returns None where the call has to be made: for an argument count the
    operator doesn't cover, which the procedure reports or handles.
    """
    count = len(arguments)
    if kind == "fold":
        if count >= 2 or (count == 1 and operator == "-"):
            return ir.Primitive(operator, arguments)
    elif kind == "compare":
        # Python's chained comparison stops at the first false link, but
        # Scheme evaluates every argument, so only operands with no effects
        # chain.
        if count == 2 or (count > 2 and all(map(_atom_q, arguments))):
            return ir.Primitive(operator, arguments)
    elif kind == "index":
        if count == 2:
            return ir.Primitive(operator, arguments)
    elif count == 3:
        return ir.Primitive(operator, arguments)
    return None


def import_spec(datum):
    """An import set or library name as the tuples of strings the importer takes."""
    datum = strip(datum)
    if datum.__class__ is Pair or null_q(datum):
        return tuple(import_spec(item) for item in list_items(datum, "an import set"))
    if datum.__class__ is Symbol:
        return str(datum)
    if datum.__class__ is int:
        return datum
    raise SyntaxError(f"invalid import set: {source(datum)}")


def _export_spec(datum):
    """An export spec as a name or a `("rename", internal, external)` tuple."""
    datum = strip(datum)
    if datum.__class__ is Symbol:
        return str(datum)
    if datum.__class__ is Pair:
        items = list_items(datum, "an export spec")
        if (
            len(items) == 3
            and all(item.__class__ is Symbol for item in items)
            and items[0].name == "rename"
        ):
            return ("rename", str(items[1]), str(items[2]))
    raise SyntaxError("export specs must be identifiers or (rename internal external)")


# ---------------------------------------------------------------------------
# Core forms
# ---------------------------------------------------------------------------


def _arguments(form, name, minimum, maximum=None):
    items = list_items(form.cdr, name)
    if len(items) < minimum or (maximum is not None and len(items) > maximum):
        if maximum == minimum:
            expected = f"{minimum} argument{'s' * (minimum != 1)}"
        elif maximum is None:
            expected = f"at least {minimum} argument{'s' * (minimum != 1)}"
        else:
            expected = f"{minimum} to {maximum} arguments"
        raise SyntaxError(f"{name} requires {expected}: {source(form)}")
    return items


def _quote(x, form, env, tail, loop):
    (datum,) = _arguments(form, "quote", 1, 1)
    return ir.Const(strip(datum))


def _quasiquote(x, form, env, tail, loop):
    (template,) = _arguments(form, "quasiquote", 1, 1)
    return _quasi(x, template, 1, env)


def _quasi(x, datum, depth, env):
    """The node that builds the quasiquoted `datum`."""
    kind = datum.__class__
    if kind is Pair:
        head = datum.car
        operand = datum.cdr
        unary = operand.__class__ is Pair and null_q(operand.cdr)
        if unary and _unquote_q(head, UNQUOTE_KEYWORD, UNQUOTE, env):
            if depth == 1:
                return x.expand(operand.car, env)
            return _quasi_list(
                [ir.Const(strip(head)), _quasi(x, operand.car, depth - 1, env)]
            )
        if unary and _means_q(head, QUASIQUOTE, env):
            return _quasi_list(
                [ir.Const(strip(head)), _quasi(x, operand.car, depth + 1, env)]
            )
        if (
            head.__class__ is Pair
            and _unquote_q(head.car, UNQUOTE_SPLICING_KEYWORD, UNQUOTE_SPLICING, env)
            and head.cdr.__class__ is Pair
            and null_q(head.cdr.cdr)
        ):
            rest = _quasi(x, datum.cdr, depth, env)
            if depth == 1:
                spliced = x.expand(head.cdr.car, env)
                if rest.__class__ is ir.Const and null_q(rest.value):
                    return spliced
                return ir.Call(runtime(_PAIRS, "scheme_append"), [spliced, rest])
            first = _quasi_list(
                [ir.Const(strip(head.car)), _quasi(x, head.cdr.car, depth - 1, env)]
            )
            return _quasi_cons(first, rest)
        return _quasi_cons(_quasi(x, head, depth, env), _quasi(x, datum.cdr, depth, env))
    if kind is list:
        items = _quasi(x, scheme_list(datum), depth, env)
        if items.__class__ is ir.Const:
            return ir.Const(strip(datum))
        return ir.Call(runtime(_PAIRS, "list_to_vector"), [items])
    return ir.Const(strip(datum))


def _quasi_cons(first, rest):
    if first.__class__ is ir.Const and rest.__class__ is ir.Const:
        return ir.Const(Pair(first.value, rest.value))
    return ir.Call(runtime(_PAIRS, "cons"), [first, rest])


def _quasi_list(nodes):
    result = ir.Const(())
    for node in reversed(nodes):
        result = _quasi_cons(node, result)
    return result


def _lambda(x, form, env, tail, loop):
    parts = form.cdr
    if parts.__class__ is not Pair:
        raise SyntaxError("lambda requires formals")
    return x._lambda(parts.car, parts.cdr, env)


def _define(x, form, env, tail, loop):
    # A definition where an expression is expected.
    if not module_level(env):
        raise SyntaxError(
            f"a definition must be at the top level or start a body: {source(form)}"
        )
    identifier, value = x._parse_define(form)
    how = x.access(identifier)
    if how is not None:
        return x._define_python(identifier, how, value, env)
    name, forget = x._define_global(identifier)
    return ir.Define(name, value(env, name), forget)


def _set(x, form, env, tail, loop):
    target, value = _arguments(form, "set!", 2, 2)
    how = x.access(target)
    if how is None and not identifier_q(target):
        raise SyntaxError(f"set! requires a variable, got {source(target)}")
    if how is not None:
        return x._set_python(target, how, x.expand(value, env), env)
    binding = lookup(target, env)
    value = x.expand(value, env)
    kind = binding.__class__
    if kind is ir.Variable:
        binding.references += 1
        binding.assigned = True
        return ir.SetLocal(binding, value)
    if kind is not Global:
        raise SyntaxError(f"set!: {source(target)} is a syntax keyword")
    name = binding.name
    if not name.isidentifier():
        raise SyntaxError(f"set!: invalid identifier {source(target)}")
    module = binding.module
    return ir.SetGlobal(name, None if module is x.module else module.name, value)


def _begin(x, form, env, tail, loop):
    return x.body(list_items(form.cdr, "begin"), env, tail, loop, "begin")


def _if(x, form, env, tail, loop):
    items = _arguments(form, "if", 2, 3)
    test = x.expand(items[0], env)
    if test.__class__ is ir.Const:
        # A literal test selects its branch now.
        if test.value is not False:
            return x.expand(items[1], env, tail, loop)
        if len(items) == 3:
            return x.expand(items[2], env, tail, loop)
        return ir.Const(None)
    consequent = x.expand(items[1], env, tail, loop)
    if len(items) == 3:
        alternate = x.expand(items[2], env, tail, loop)
    else:
        alternate = ir.Const(None)
    return ir.If(test, consequent, alternate)


def _bindings(datum, form_name):
    """The (identifier, value form) pairs of a binding list."""
    try:
        bindings = list_items(datum)
    except SyntaxError:
        raise SyntaxError(f"{form_name} bindings must be a list") from None
    pairs_ = []
    for binding in bindings:
        try:
            identifier, value = list_items(binding)
        except (SyntaxError, ValueError):
            raise SyntaxError(
                f"{form_name} bindings must be (name value) pairs, got {source(binding)}"
            ) from None
        pairs_.append((identifier, value))
    return pairs_


def _let(x, form, env, tail, loop):
    parts = form.cdr
    if parts.__class__ is not Pair:
        raise SyntaxError("let requires bindings")
    first = parts.car
    if identifier_q(first):
        rest = parts.cdr
        if rest.__class__ is not Pair:
            raise SyntaxError("named let requires bindings")
        return x._named_let(first, _bindings(rest.car, "named let"), rest.cdr, env, tail)
    return x._let(_bindings(first, "let"), parts.cdr, env, tail, loop, "let")


def _let_star(x, form, env, tail, loop):
    parts = form.cdr
    if parts.__class__ is not Pair:
        raise SyntaxError("let* requires bindings")
    bindings = _bindings(parts.car, "let*")
    if not bindings:
        return x._let([], parts.cdr, env, tail, loop, "let*")
    # Each variable is in scope for the values after it.
    frames = []
    for identifier, value in bindings:
        node = x.expand(value, env)
        env = Env(env)
        frames.append((x._bind(identifier, env), node))
    result = x.body(list_items(parts.cdr, "let* body"), env, tail, loop)
    for variable, node in reversed(frames):
        result = ir.Let([variable], [node], result)
    return result


def _letrec(x, form, env, tail, loop):
    name = "letrec"
    parts = form.cdr
    if parts.__class__ is not Pair:
        raise SyntaxError(f"{name} requires bindings")
    bindings = _bindings(parts.car, name)
    frame = Env(env)
    variables = [x._bind(identifier, frame) for identifier, _ in bindings]
    items = []
    for variable, (identifier, value) in zip(variables, bindings):
        node = x.expand(value, frame)
        if node.__class__ is ir.Lambda and node.name is None:
            node.name = _python_name(identifier)
        items.append((variable, node))
    items.append((None, x.body(list_items(parts.cdr, f"{name} body"), frame, tail, loop)))
    if not variables:
        return items[0][1]
    return ir.Scope(variables, items)


def _do(x, form, env, tail, loop):
    parts = form.cdr
    if parts.__class__ is not Pair or parts.cdr.__class__ is not Pair:
        raise SyntaxError("do requires variable specs and a (test expression ...) clause")
    try:
        specs = list_items(parts.car)
    except SyntaxError:
        raise SyntaxError("do variable specs must be a list") from None
    try:
        test, *results = list_items(parts.cdr.car)
    except (SyntaxError, ValueError):
        raise SyntaxError("do requires a (test expression ...) clause") from None
    commands = list_items(parts.cdr.cdr, "do")
    identifiers = []
    values = []
    steps = []
    for spec in specs:
        try:
            items = list_items(spec)
        except SyntaxError:
            items = ()
        if len(items) not in (2, 3) or not identifier_q(items[0]):
            raise SyntaxError("do variable specs must be (variable init [step])")
        identifiers.append(items[0])
        values.append(x.expand(items[1], env))
        steps.append(items[2] if len(items) == 3 else items[0])
    tag = ir.Variable(string_to_symbol("do"))
    tag.arity = len(specs)
    frame = Env(env)
    parameters = [x._bind(identifier, frame) for identifier in identifiers]
    test = x.expand(test, frame)
    finish = x.body(results, frame, True, None, "do") if results else ir.Const(False)
    again = ir.Call(ir.LocalRef(tag), [x.expand(step, frame) for step in steps], tail=True)
    again.continues = tag
    if commands:
        again = ir.Seq([*(x.expand(command, frame) for command in commands), again])
    return ir.NamedLet(
        tag, parameters, values, ir.If(test, finish, again),
        tail=tail, loop=True, name="do",
    )


def _case(x, form, env, tail, loop):
    parts = form.cdr
    if parts.__class__ is not Pair:
        raise SyntaxError("case requires a key")
    key = ir.Variable(string_to_symbol("case-key"))
    clauses = list_items(parts.cdr, "case")
    # Labels are data, compared with `eqv?`. The key is evaluated once.
    result = ir.Const(False)
    for index in range(len(clauses) - 1, -1, -1):
        clause = clauses[index]
        if clause.__class__ is not Pair:
            raise SyntaxError("case clauses must be non-empty lists")
        labels = clause.car
        body = list_items(clause.cdr, "a case clause")
        if body and _means_q(body[0], ARROW, env):
            if len(body) != 2:
                raise SyntaxError("case => requires one recipient")
            key.references += 1
            value = ir.Call(x.expand(body[1], env), [ir.LocalRef(key)], tail=tail)
        else:
            value = x.body(body, env, tail, loop, "a case clause")
        if _means_q(labels, ELSE, env):
            if index != len(clauses) - 1:
                raise SyntaxError("case: else must be the last clause")
            result = value
            continue
        try:
            data = strip(list_items(labels))
        except SyntaxError:
            raise SyntaxError(
                f"a case clause starts with a list of data or else, got {source(labels)}"
            ) from None
        if data:
            key.references += 1
            result = ir.If(ir.CaseTest(key, data), value, result)
    return ir.Let([key], [x.expand(parts.car, env)], result)


def _define_syntax(x, form, env, tail, loop):
    raise SyntaxError(
        f"a syntax definition must be at the top level or start a body: {source(form)}"
    )


def _local_syntax(recursive):
    name = "letrec-syntax" if recursive else "let-syntax"

    def handler(x, form, env, tail, loop):
        parts = form.cdr
        if parts.__class__ is not Pair:
            raise SyntaxError(f"{name} requires bindings")
        try:
            bindings = list_items(parts.car)
        except SyntaxError:
            raise SyntaxError(f"{name} bindings must be a list") from None
        # The body is a scope of its own, as a `let` body is.
        frame = Env(env)
        macros = []
        for binding in bindings:
            try:
                identifier, spec = list_items(binding)
            except (SyntaxError, ValueError):
                raise SyntaxError(
                    f"{name} bindings must be (name transformer) pairs"
                ) from None
            if not identifier_q(identifier):
                raise SyntaxError(f"{name} binding names must be symbols")
            if any(identifier == other for other, _ in macros):
                raise SyntaxError(f"duplicate {name} binding: {source(identifier)}")
            macros.append(
                (identifier, x.transformer(spec, frame if recursive else env, source(identifier)))
            )
        for identifier, macro in macros:
            frame.bind(identifier, macro)
        return x.body(list_items(parts.cdr, f"{name} body"), frame, tail, loop)

    return handler


def _transformer_spec(name):
    def handler(x, form, env, tail, loop):
        raise SyntaxError(f"{name} is only allowed in a syntax definition")

    return handler


def _include(fold_case):
    def handler(x, form, env, tail, loop):
        name = "include-ci" if fold_case else "include"
        return x.body(x.include_forms(form, fold_case=fold_case), env, tail, loop, name)

    return handler


def _import(x, form, env, tail, loop):
    specs = list_items(form.cdr, "import")
    if not specs:
        raise SyntaxError("import requires at least one import set")
    return ir.Import(tuple(import_spec(spec) for spec in specs))


def _define_library(x, form, env, tail, loop):
    raise SyntaxError("define-library is only allowed at the top level")


# -- Keyword arguments (SRFI 177) -------------------------------------------


def _keyword_name(identifier):
    """The Python name a keyword argument is passed under between Scheme procedures.

    It's the name as written, also in a macro's template, spelled the way a
    variable of that name is.
    """
    if not identifier_q(identifier):
        raise SyntaxError("keyword names must be symbols")
    name = _python_name(identifier)
    if not name.isidentifier():
        raise SyntaxError(f"{source(identifier)} can't be a keyword")
    return name


def _call_kw(x, form, env, tail, loop):
    # (call/kw dumps payload (indent 2 sort-keys #t))
    # (call/kw dumps payload (** options))
    items = list_items(form.cdr, "call/kw")
    if len(items) < 2:
        raise SyntaxError("call/kw requires a final keyword argument list")
    function, *positional, spec = items
    function = x.expand(function, env)
    positional = [x.expand(item, env) for item in positional]
    try:
        spec = list_items(spec)
    except SyntaxError:
        raise SyntaxError(
            "call/kw keyword arguments must be a final list: "
            "(name value ...) or (** mapping)"
        ) from None
    if len(spec) == 2 and _spelled_q(spec[0], KEYWORD_MAPPING):
        return ir.Call(function, positional, mapping=x.expand(spec[1], env))
    if len(spec) % 2:
        raise SyntaxError("call/kw keyword argument list must contain name/value pairs")
    keywords = []
    spellings = []
    for identifier, value in zip(spec[::2], spec[1::2]):
        name = _keyword_name(identifier)
        if any(name == other for other, _ in keywords):
            raise SyntaxError(f"duplicate call/kw keyword: {names.demunge(name)}")
        python = names.demunge(name).replace("-", "_")
        if python != name:
            spellings.append((name, python))
        keywords.append((name, x.expand(value, env)))
    if spellings:
        # A Python procedure takes the keywords under their Python spellings.
        function = ir.Call(
            runtime(_KEYWORDS, "keyword_target"), [function, ir.Python(tuple(spellings))]
        )
    return ir.Call(function, positional, keywords=keywords)


def _keyword_formals(formals):
    """Split `(positional ... (keyword ...))` formals."""
    try:
        formals = list_items(formals)
    except SyntaxError:
        raise SyntaxError("lambda/kw formals must be a list") from None
    keywords = []
    if formals and (formals[-1].__class__ is Pair or null_q(formals[-1])):
        keywords = list_items(formals.pop(), "lambda/kw keywords")
    return scheme_list(formals), keywords


def _procedure_kw(x, formals, body, env, name):
    positional, keywords = _keyword_formals(formals)
    procedure = x._lambda(positional, body, env, name, keywords=keywords or None)
    return ir.Call(runtime(_KEYWORDS, "scheme_keyword_procedure"), [procedure])


def _lambda_kw(x, form, env, tail, loop):
    parts = form.cdr
    if parts.__class__ is not Pair:
        raise SyntaxError("lambda/kw requires formals")
    return _procedure_kw(x, parts.car, parts.cdr, env, names.munge("lambda/kw"))


def _define_kw(form, rename, compare):
    # (define/kw (name formal ... (keyword ...)) body ...) is
    # (define name (lambda/kw (formal ... (keyword ...)) body ...)).
    parts = form.cdr
    if not (parts.__class__ is Pair and parts.car.__class__ is Pair):
        raise SyntaxError("define/kw requires a function head")
    head = parts.car
    procedure = Pair(_NAMED_LAMBDA_KW, Pair(head.car, Pair(head.cdr, parts.cdr)))
    return scheme_list([DEFINE, head.car, procedure])


def _named_lambda_kw(x, form, env, tail, loop):
    name, formals, *_ = list_items(form.cdr)
    return _procedure_kw(x, formals, form.cdr.cdr.cdr, env, _python_name(name))


def _auxiliary(name, where):
    def handler(x, form, env, tail, loop):
        raise SyntaxError(f"{name} is only allowed {where}: {source(form)}")

    return handler


def _attribute(x, form, env, tail, loop):
    base, *attributes = list_items(form.cdr)
    return ir.Attribute(x.expand(base, env), attributes)


# What a template's `variable.attribute` expands to under the dot syntax:
# (ATTRIBUTE expression name ...), with the names as strings.
ATTRIBUTE = Special("attribute", _attribute)
# What `(scheme python)` exports as `dot-syntax`. In a module that imports
# it, under any name, an identifier with a dot in it reaches into Python (see
# `Expander.access`). It's a binding the expander looks for, like `else`: no
# macro could do it, since it's what a name means that changes and not a form.
DOT_SYNTAX = Special("dot-syntax", _auxiliary("dot-syntax", "in an import set"))
# Marks a body's definition of a name that reaches into Python.
_PYTHON = object()

ELSE = Special("else", _auxiliary("else", "as the last clause of cond, case or guard"))
ARROW = Special("=>", _auxiliary("=>", "in a clause of cond, case or guard"))
UNDERSCORE = Special("_", _auxiliary("_", "in a syntax-rules pattern"))
ELLIPSIS = Special("...", _auxiliary("...", "in a syntax-rules pattern or template"))
UNQUOTE_KEYWORD = Special("unquote", _auxiliary("unquote", "in a quasiquote template"))
UNQUOTE_SPLICING_KEYWORD = Special(
    "unquote-splicing", _auxiliary("unquote-splicing", "in a quasiquote template")
)
QUASIQUOTE = Special("quasiquote", _quasiquote)
BEGIN = Special("begin", _begin)
DEFINE = Special("define", _define)
DEFINE_SYNTAX = Special("define-syntax", _define_syntax)
DEFINE_LIBRARY = Special("define-library", _define_library)
IMPORT = Special("import", _import)
INCLUDE = Special("include", _include(False))
INCLUDE_CI = Special("include-ci", _include(True))
LAMBDA = Special("lambda", _lambda)
SYNTAX_RULES = Special("syntax-rules", _transformer_spec("syntax-rules"))
ER_MACRO_TRANSFORMER = Special(
    "er-macro-transformer", _transformer_spec("er-macro-transformer")
)
_NAMED_LAMBDA_KW = Special("lambda/kw", _named_lambda_kw)

# The core forms by the names that `ocotillo.lang.core` exports them under.
CORE = {
    "quote": Special("quote", _quote),
    "quasiquote": QUASIQUOTE,
    "unquote": UNQUOTE_KEYWORD,
    "unquote-splicing": UNQUOTE_SPLICING_KEYWORD,
    "else": ELSE,
    "=>": ARROW,
    "_": UNDERSCORE,
    "...": ELLIPSIS,
    "lambda": LAMBDA,
    "define": DEFINE,
    "set!": Special("set!", _set),
    "begin": BEGIN,
    "if": Special("if", _if),
    "let": Special("let", _let),
    "let*": Special("let*", _let_star),
    "letrec": Special("letrec", _letrec),
    "letrec*": Special("letrec*", _letrec),
    "do": Special("do", _do),
    "case": Special("case", _case),
    "define-syntax": DEFINE_SYNTAX,
    "let-syntax": Special("let-syntax", _local_syntax(False)),
    "letrec-syntax": Special("letrec-syntax", _local_syntax(True)),
    "syntax-rules": SYNTAX_RULES,
    "er-macro-transformer": ER_MACRO_TRANSFORMER,
    "include": INCLUDE,
    "include-ci": INCLUDE_CI,
    "import": IMPORT,
    "define-library": DEFINE_LIBRARY,
    "call/kw": Special("call/kw", _call_kw),
    "lambda/kw": Special("lambda/kw", _lambda_kw),
    "define/kw": Transformer("define/kw", None, _define_kw),
}

# Every module starts with the syntax that gets it the rest.
ModuleEnv.boot = {
    string_to_symbol("import"): IMPORT,
    string_to_symbol("define-library"): DEFINE_LIBRARY,
}
