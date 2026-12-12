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

import inspect
import math
import sys
from contextvars import ContextVar
from pathlib import Path

from ocotillo import libraries, names
from ocotillo.lang import ir
from ocotillo.lang.syntax import (
    MISSING,
    Alias,
    Env,
    FreshEnv,
    Global,
    Mark,
    ModuleEnv,
    Shared,
    copy_graph,
    cyclic_q,
    decode,
    encode,
    identifier_q,
    interop,
    list_items,
    list_parts,
    lookup,
    module_level,
    module_of,
    null_q,
    occurrence_key,
    plain_identifier_q,
    part_of_itself_q,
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


# An analysis client can cap work within a single declarative expansion.
# The execution driver leaves this unset.
macro_work = ContextVar("macro_work", default=None)


class _Repeated(list):
    """What a pattern variable under an ellipsis matched: one item per repetition."""

    __slots__ = ()


class SyntaxRules:
    """A `syntax-rules` macro and the environment it was defined in.

    Every kind of macro has `expand(form, use_env)`, where `form` is the use
    `(keyword datum ...)` or the keyword alone, and `assign(form, use_env)`,
    where `form` is `(set! keyword datum)`. Each returns the form to expand
    instead. Only a variable transformer (what `make-variable-transformer`
    returns, or `identifier-syntax` with a `set!` clause) can be assigned.
    """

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
        if cyclic_q(spec):
            # R7RS 2.4: only a literal can be circular, and a template isn't one.
            raise SyntaxError("syntax-rules can't have a cycle in it")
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
        if not identifier_q(datum):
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
        if identifier_q(pattern):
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
        work = macro_work.get()
        while True:
            if work is not None:
                work()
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
            if identifier_q(pattern):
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
        items, form = list_parts(form, f"a use of {self.name}")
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
        work = macro_work.get()
        if work is not None:
            work()
        kind = template.__class__
        if identifier_q(template):
            value = bindings.get(template, MISSING)
            if value is MISSING:
                if self._ellipsis_q(template):
                    raise SyntaxError("misplaced ellipsis in syntax template")
                if "." in root(template):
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
        if identifier_q(template) and self._ellipsis_q(template):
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

    def _transcribe(self, template, bindings):
        """`template` with its pattern variables replaced, in an expansion of its own."""
        mark = Mark(self.env)
        renames = {}

        def alias(identifier):
            key = identifier if type(identifier) is Symbol else occurrence_key(identifier)
            renamed = renames.get(key)
            if renamed is None:
                renamed = renames[key] = Alias(identifier, mark)
            return renamed

        try:
            return self._instantiate(template, bindings, alias)
        except SyntaxError as error:
            raise SyntaxError(f"{self.name}: {error.msg}") from None

    def expand(self, form, use_env):
        if form.__class__ is not Pair:
            # A pattern is a list, so the keyword alone matches none.
            raise SyntaxError(f"{source(form)}: syntax keyword used as a variable")
        if self.data is not None:
            self._load()
        arguments = form.cdr
        for pattern, template in self.rules:
            bindings = {}
            if self._match(pattern.cdr, arguments, bindings, use_env):
                return self._transcribe(template, bindings)
        raise SyntaxError(f"no syntax-rules pattern matched for {self.name}")

    def assign(self, form, use_env):
        raise SyntaxError(f"set!: {source(form.cdr.car)} is a syntax keyword")


class IdentifierSyntax(SyntaxRules):
    """An `identifier-syntax` macro: the template its keyword is replaced by.

    `rules` has `(id, template)` for the keyword where an expression goes,
    with False for the `id` of the form that has none. The form that says
    what `set!` does has `((id pattern), template)` after it.
    """

    __slots__ = ()

    @classmethod
    def parse(cls, spec, env, name):
        """The macro for `(identifier-syntax template)` or its form with two clauses."""
        if cyclic_q(spec):
            raise SyntaxError("identifier-syntax can't have a cycle in it")
        parts = list_items(spec.cdr, "identifier-syntax")
        try:
            if len(parts) == 1:
                rules = ((False, parts[0]),)
            else:
                reference, assignment = parts
                identifier, template = list_items(reference)
                target, assigned = list_items(assignment)
                keyword, variable, pattern = list_items(target)
                if not (
                    identifier_q(identifier)
                    and identifier_q(variable)
                    and _means_q(keyword, SET, env)
                ):
                    raise ValueError
                rules = (
                    (identifier, template),
                    (scheme_list([variable, pattern]), assigned),
                )
        except (SyntaxError, ValueError):
            raise SyntaxError(
                "identifier-syntax requires a template, "
                "or (id template) and ((set! id pattern) template)"
            ) from None
        macro = cls(name, env, rules=rules)
        if len(rules) == 2:
            macro._check_pattern(rules[1][0])
        return macro

    def _replacement(self, keyword, use_env):
        identifier, template = self.rules[0]
        bindings = {}
        if identifier is not False:
            self._match(identifier, keyword, bindings, use_env)
        return self._transcribe(template, bindings)

    def expand(self, form, use_env):
        if self.data is not None:
            self._load()
        if form.__class__ is Pair:
            # (keyword datum ...) is (template datum ...).
            return Pair(self._replacement(form.car, use_env), form.cdr)
        return self._replacement(form, use_env)

    def assign(self, form, use_env):
        if self.data is not None:
            self._load()
        if len(self.rules) == 1:
            return super().assign(form, use_env)
        target, template = self.rules[1]
        bindings = {}
        if not self._match(target, form.cdr, bindings, use_env):
            raise SyntaxError(f"set!: no identifier-syntax pattern matched for {self.name}")
        return self._transcribe(template, bindings)


class _Seal:
    """Tells the symbols a transformer procedure was given from the ones it made.

    Each symbol of the form goes to the procedure as an alias under this
    seal's mark, and comes back out of it as the symbol. The procedure's own
    symbols are plain ones, so the two differ where SRFI 211 has them differ:

    - `rename` gives a symbol the meaning it has where the macro was defined
      and leaves an identifier of the form as its user wrote it.
    - A symbol in the procedure's output stands for the identifier of that
      name written where the macro's keyword was, which is how a macro binds
      a name for its user on purpose. Where another macro's template wrote
      the keyword, that isn't the symbol of that name in the form: the
      template's user wrote that one.
    """

    __slots__ = ("mark", "keyword", "sealed", "injected", "originals", "low_level", "output_mark")

    def __init__(self, keyword, use_env, low_level=False):
        self.low_level = low_level
        self.mark = Mark(use_env)
        self.output_mark = Mark(None, self.mark.color) if low_level else None
        self.keyword = keyword
        self.sealed = {}
        self.injected = {}
        # The pairs and vectors of the form by the id of their sealed copies,
        # so that what the procedure passes through is the form's own again,
        # with its source positions.
        self.originals = {}

    def seal(self, datum):
        """The form as the procedure gets it: see the class."""
        try:
            return self._seal(datum, set())
        except Shared:
            # The form has a literal with a datum label in it, or a part
            # that a template put in it twice.
            copies = {}
            sealed = copy_graph(datum, self._seal_leaf, copies)
            for copy, original in copies.values():
                self.originals[id(copy)] = (copy, original)
            return sealed

    def _seal_leaf(self, datum):
        if self.low_level and datum.__class__ is Alias:
            return Alias(datum, self.mark)
        if plain_identifier_q(datum):
            key = datum if type(datum) is Symbol else occurrence_key(datum)
            alias = self.sealed.get(key)
            if alias is None:
                alias = self.sealed[key] = Alias(datum, self.mark)
            return alias
        return datum

    def _seal(self, datum, seen):
        """`seal` for a form that no pair or vector is in twice, which `seen` tells."""
        kind = datum.__class__
        if identifier_q(datum):
            return self._seal_leaf(datum)
        if kind is Pair:
            pairs = []
            while datum.__class__ is Pair:
                if id(datum) in seen:
                    raise Shared
                seen.add(id(datum))
                pairs.append(datum)
                datum = datum.cdr
            tail = self._seal(datum, seen)
            changed = tail is not datum
            for pair in reversed(pairs):
                item = self._seal(pair.car, seen)
                if changed or item is not pair.car:
                    changed = True
                    tail = Pair(item, tail)
                    self.originals[id(tail)] = (tail, pair)
                else:
                    tail = pair
            return tail
        if kind is list:
            if id(datum) in seen:
                raise Shared
            seen.add(id(datum))
            items = [self._seal(item, seen) for item in datum]
            if all(new is old for new, old in zip(items, datum)):
                return datum
            self.originals[id(items)] = (items, datum)
            return items
        return datum

    def inject(self, symbol):
        """The identifier `symbol` is where the keyword was written."""
        identifier = self.injected.get(symbol)
        if identifier is None:
            identifier = self.injected[symbol] = _respell(self.keyword, symbol)
        return identifier

    def open(self, datum):
        """The procedure's output as a form: see the class."""
        try:
            return self._open(datum, set())
        except Shared:
            return copy_graph(datum, self._open_leaf, known=self._original)

    def _open_leaf(self, datum):
        kind = datum.__class__
        if plain_identifier_q(datum):
            if self.low_level:
                raise SyntaxError(f"a low-level transformer returned a raw symbol: {source(datum)}")
            return self.inject(datum)
        if kind is Alias:
            if datum.mark is self.mark:
                return datum.symbol
            if self.low_level:
                # A new mark for every introduction, including syntax saved
                # before this expansion. Input identifiers cancel the input mark.
                return Alias(datum, self.output_mark)
        return datum

    def _original(self, part):
        """The pair or vector of the form that `part` is the sealed copy of, or None."""
        original = self.originals.get(id(part))
        if original is not None and original[0] is part:
            return original[1]
        return None

    def _open(self, datum, seen):
        """`open` for output that no pair or vector is in twice, which `seen` tells."""
        kind = datum.__class__
        if identifier_q(datum):
            return self._open_leaf(datum)
        if kind is Pair:
            pairs = []
            while datum.__class__ is Pair:
                if id(datum) in seen:
                    raise Shared
                seen.add(id(datum))
                pairs.append(datum)
                datum = datum.cdr
            tail = self._open(datum, seen)
            for pair in reversed(pairs):
                item = self._open(pair.car, seen)
                original = self.originals.get(id(pair))
                if (
                    original is not None
                    and original[0] is pair
                    and item is original[1].car
                    and tail is original[1].cdr
                ):
                    tail = original[1]
                elif item is pair.car and tail is pair.cdr:
                    tail = pair
                else:
                    tail = Pair(item, tail)
            return tail
        if kind is list:
            if id(datum) in seen:
                raise Shared
            seen.add(id(datum))
            items = [self._open(item, seen) for item in datum]
            original = self.originals.get(id(datum))
            if (
                original is not None
                and original[0] is datum
                and len(items) == len(original[1])
                and all(new is old for new, old in zip(items, original[1]))
            ):
                return original[1]
            if all(new is old for new, old in zip(items, datum)):
                return datum
            return items
        return datum


class ProceduralTransformer:
    """A transformer procedure with its calling convention and assignment behavior.

    `variable` says that `make-variable-transformer` made it, so that a
    `set!` of its keyword is a use of the macro too.
    """

    __slots__ = ("procedure", "variable", "low_level")

    def __init__(self, procedure, variable=False, low_level=False):
        self.procedure = procedure
        self.low_level = low_level
        self.variable = variable

    def __repr__(self):
        return "#<transformer>"


def er_macro_transformer(procedure):
    """The transformer whose expansions `procedure` computes (SRFI 211)."""
    if not callable(procedure):
        raise TypeError(f"er-macro-transformer expected a procedure, got {source(procedure)}")
    return ProceduralTransformer(procedure)


def _unary_transformer(procedure):
    if not callable(procedure):
        return False
    if control_runtime.is_trampoline(procedure):
        procedure = procedure._scheme_raw
    try:
        signature = inspect.signature(procedure)
    except (ValueError, TypeError):
        # Some Python procedures expose no signature. Calling one checks it.
        return True
    try:
        signature.bind(None)
    except TypeError:
        return False
    return True


def make_variable_transformer(transformer):
    """`transformer` as one that is also used for a `set!` of its keyword (SRFI 211)."""
    if _unary_transformer(transformer):
        return ProceduralTransformer(transformer, variable=True, low_level=True)
    if transformer.__class__ is not ProceduralTransformer:
        raise TypeError(
            f"make-variable-transformer expected a transformer, got {source(transformer)}"
        )
    return ProceduralTransformer(transformer.procedure, True, transformer.low_level)


def identifier_symbol(identifier):
    """The symbol an identifier was written as (`identifier->symbol` of SRFI 211)."""
    if not identifier_q(identifier):
        raise TypeError(f"identifier->symbol expected an identifier, got {source(identifier)}")
    return root(identifier)


def construct_identifier(identifier, symbol):
    """The identifier that `symbol` would be, written where `identifier` was.

    `construct-identifier` of SRFI 211. A transformer procedure makes a name
    with it for whoever wrote one of its form's identifiers, where a symbol
    in its output is a name for whoever wrote the macro's keyword.
    """
    if not identifier_q(identifier):
        raise TypeError(
            f"construct-identifier expected an identifier, got {source(identifier)}"
        )
    if symbol.__class__ is not Symbol:
        raise TypeError(f"construct-identifier expected a symbol, got {source(symbol)}")
    return _respell(identifier, symbol)


_transformer_use_env = ContextVar("transformer_use_env", default=None)
_expansion_color = ContextVar("expansion_color", default=None)


def syntax_identifier_q(value):
    """Recognize an identifier carrying lexical context, as exposed to Scheme."""
    return value.__class__ is Alias


def unwrap_syntax(value):
    """Ocotillo represents compound syntax as ordinary pairs and vectors."""
    if plain_identifier_q(value):
        raise TypeError("unwrap-syntax expected a syntax object")
    return value


def bound_identifier_eq(first, second):
    """Whether a binder for one identifier would capture the other."""
    if not (syntax_identifier_q(first) and syntax_identifier_q(second)):
        raise TypeError("bound-identifier=? expected two syntax identifiers")
    return first == second


def free_identifier_eq(first, second):
    """Whether the identifiers denote the same lexical binding."""
    if not (syntax_identifier_q(first) and syntax_identifier_q(second)):
        raise TypeError("free-identifier=? expected two syntax identifiers")
    env = _transformer_use_env.get()
    return same_binding(first, env, second, env)


def generate_identifier(symbol=intern("tmp")):
    """Make an identifier with a private, initially unbound name."""
    if symbol.__class__ is not Symbol:
        raise TypeError("generate-identifier expected a symbol")
    return Alias(symbol, Mark(FreshEnv()))


def restore_syntax_frame(frame, variables, definitions):
    """Recreate a compiled template's lexical bindings when loading its library."""
    from ocotillo.lang.module import Session

    if frame.bindings:
        return
    for identifier in variables:
        frame.bind(identifier, ir.Variable(root(identifier)))
    if definitions:
        module = module_of(frame)
        session = Session(module.globals)
        expander = Expander(module, evaluate=lambda node: session._value(node, "<syntax>"))
        for identifier, spec, recursive, parameter in definitions:
            name = source(identifier)
            macro = expander.transformer(spec, frame if recursive else frame.parent, name)
            if parameter:
                macro = SyntaxParameter(name, macro)
            frame.define_macro(identifier, macro, spec, recursive)


def syntax_template(template, env):
    """Introduce template identifiers together, in their written context."""
    mark = Mark(env, _expansion_color.get())
    return copy_graph(template, lambda item: Alias(item, mark) if identifier_q(item) else item)


def declaration_module():
    """Return the current ER macro use's module name, or false in a local body."""
    env = _transformer_use_env.get()
    if env is None:
        raise RuntimeError("declaration-module requires an active ER transformer")
    return module_of(env).name if module_level(env) else False


class Transformer:
    """A procedural transformer installed as a macro in its definition environment.

    A low-level procedure receives just the syntax object. An explicit-renaming
    procedure gets the form, a `rename` procedure and a `compare`
    procedure, and returns the form to expand instead, as SRFI 211 has it:

    - The identifiers of the form aren't symbols (see `_Seal`), so the
      procedure can tell them from the symbols it writes.
    - `rename` gives each symbol of a datum the meaning it has where the
      macro was defined, and leaves the form's identifiers as they are.
    - A symbol in what the procedure returns means what it does where the
      macro's keyword was written (see `_Seal`).
    - `compare` tells whether two identifiers mean the same thing, a symbol
      meaning what it does where the keyword was written.
    """

    __slots__ = ("name", "env", "procedure", "variable", "low_level")

    def __init__(self, name, env, procedure, variable=False, low_level=False):
        self.low_level = low_level
        self.name = name
        self.env = env
        self.procedure = procedure
        self.variable = variable

    def __repr__(self):
        return f"#<macro {self.name}>"

    def expand(self, form, use_env):
        return self._transcribe(form, use_env, form.car if form.__class__ is Pair else form)

    def assign(self, form, use_env):
        keyword = form.cdr.car
        if not self.variable:
            raise SyntaxError(f"set!: {source(keyword)} is a syntax keyword")
        return self._transcribe(form, use_env, keyword)

    def _transcribe(self, form, use_env, keyword):
        mark = Mark(self.env)
        renames = {}
        seal = _Seal(keyword, use_env, self.low_level)

        def rename(datum):
            kind = datum.__class__
            if plain_identifier_q(datum):
                key = datum if type(datum) is Symbol else occurrence_key(datum)
                renamed = renames.get(key)
                if renamed is None:
                    renamed = renames[key] = Alias(datum, mark)
                return renamed
            if kind is Pair or kind is list:
                return copy_graph(datum, rename)
            # An identifier that isn't a symbol is the form's, or renamed already.
            return datum

        def compare(first, second):
            if not (identifier_q(first) and identifier_q(second)):
                return False
            if plain_identifier_q(first):
                first = seal.inject(first)
            if plain_identifier_q(second):
                second = seal.inject(second)
            return same_binding(first, use_env, second, use_env)

        token = _transformer_use_env.set(use_env)
        color = _expansion_color.set(None if self.low_level else mark.color)
        try:
            sealed = seal.seal(form)
            if self.low_level:
                result = self.procedure(sealed)
            else:
                result = self.procedure(sealed, rename, compare)
        finally:
            _expansion_color.reset(color)
            _transformer_use_env.reset(token)
        return seal.open(result)


class SyntaxParameter:
    """A keyword that `syntax-parameterize` gives another transformer (SRFI 139).

    `default` is the macro of its `define-syntax-parameter`. The macro it has
    at a use is the one that the innermost `syntax-parameterize` around the
    use gave it, which the frames of the environment there tell. The keyword
    is this one binding throughout, so a template written anywhere means the
    adjusted macro when its expansion is in such a body.
    """

    __slots__ = ("name", "default")

    def __init__(self, name, default):
        self.name = name
        self.default = default

    def __repr__(self):
        return f"#<macro {self.name}>"

    def current(self, env):
        while env.__class__ is Env:
            parameters = env.parameters
            if parameters is not None:
                macro = parameters.get(self)
                if macro is not None:
                    return macro
            env = env.parent
        return self.default

    def expand(self, form, use_env):
        return self.current(use_env).expand(form, use_env)

    def assign(self, form, use_env):
        return self.current(use_env).assign(form, use_env)


_MACROS = (SyntaxRules, IdentifierSyntax, Transformer, SyntaxParameter)


def define_syntax(globals, name, data, identifier=False, parameter=False):
    """Give the module a macro from its encoded rules.

    Generated Python calls this for a top-level `define-syntax` or
    `define-syntax-parameter` whose transformer is `syntax-rules`, or
    `identifier-syntax` where `identifier` is true.
    """
    module = ModuleEnv.of(globals)
    kind = IdentifierSyntax if identifier else SyntaxRules
    macro = kind(names.demunge(name), module, data=data)
    module.macros[name] = SyntaxParameter(macro.name, macro) if parameter else macro


def _macro_of(name, env, transformer):
    """The macro of a keyword `name` given `transformer` in `env`."""
    if _unary_transformer(transformer):
        return Transformer(name, env, transformer, low_level=True)
    if transformer.__class__ is not ProceduralTransformer:
        raise SyntaxError(
            f"{name}: a transformer must be syntax-rules, identifier-syntax, "
            f"a one-argument procedure, or a transformer object, got {source(transformer)}"
        )
    return Transformer(name, env, transformer.procedure, transformer.variable, transformer.low_level)


def define_transformer(globals, name, transformer, parameter=False):
    """Give the module a macro whose transformer is the value `transformer`.

    Generated Python calls this for a top-level `define-syntax` or
    `define-syntax-parameter` whose transformer is an expression.
    """
    module = ModuleEnv.of(globals)
    macro = _macro_of(names.demunge(name), module, transformer)
    module.macros[name] = SyntaxParameter(macro.name, macro) if parameter else macro


def forget_macro(globals, name):
    """Remove what a definition of `name` has replaced in the module.

    That's a macro, or what an import said of the variable (see
    `ModuleEnv.own`). The Python of such a definition calls this, so that
    a library loaded from the build cache ends up as it did when compiled.
    """
    ModuleEnv.of(globals).own(name)


def unbound_identifier(name):
    """Raise the evaluation error for a missing Scheme binding."""
    raise NameError(f"unbound identifier: {name}", name=name)


# ---------------------------------------------------------------------------
# The expander
# ---------------------------------------------------------------------------


def _means_q(datum, keyword, env):
    """Whether `datum` is an identifier that means the syntax `keyword` in `env`."""
    kind = datum.__class__
    return identifier_q(datum) and lookup(datum, env) is keyword


def _unquote_q(datum, keyword, symbol, env):
    """Whether `datum` is `unquote` (or `unquote-splicing`) in a quasiquote template.

    That's the keyword under the name the module imported it, and also the
    plain spelling where the module has given it no meaning, so that `,x`
    needs no import beyond `quasiquote`.
    """
    kind = datum.__class__
    if not identifier_q(datum):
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

    def __init__(self, module, *, filename=None, positions=None, evaluate=None, observer=None):
        self.module = module
        self.filename = filename
        self.positions = {} if positions is None else positions
        self.evaluate = evaluate
        # Only source analysis installs an observer; ordinary compilation
        # skips event construction and callback dispatch.
        self.observer = observer
        # The offset of the innermost form with a known position, for errors.
        self.offset = None
        # The ids of the forms being expanded, each inside the one before.
        self.open = set()

    # -- Top level ----------------------------------------------------------

    def invoke_macro(self, binding, form, env, *, assignment=False):
        """Expansion effect boundary; source analysis may restrict this."""
        return binding.assign(form, env) if assignment else binding.expand(form, env)

    def python_value(self, module, attributes):
        return _python_value(module, attributes)

    def conditional_declarations(self, clauses):
        from ocotillo.lang import derived

        return derived.cond_expand_body(clauses, "define-library cond-expand")

    def import_node(self, specs):
        return ir.Import(tuple(import_spec(spec) for spec in specs))

    def read_include(self, path, fold_case, keep_case):
        from ocotillo.lang.read import read_source

        return read_source(source_text(path), str(path), fold_case=fold_case,
                           keep_case=keep_case)

    def syntax_declaration(self, identifier, name, macro, node, parameter):
        if macro is None:
            return ir.DefineSyntax(name, transformer=node, parameter=parameter)
        return ir.DefineSyntax(
            name, rules=macro.encoded(self.module),
            identifier=macro.__class__ is IdentifierSyntax, parameter=parameter,
        )

    def toplevel(self, form):
        """Yield the nodes of a top-level form, each to be evaluated before the next.

        `begin`, `include`, and `define-library` are spliced, so that the
        definitions and macros of one form are there for the forms after it.
        """
        module = self.module
        pending = [form]
        # The ids of the forms whose `begin` is being spliced.
        splicing = set()
        while pending:
            written = pending.pop()
            if written.__class__ is _Spliced:
                splicing.discard(written.key)
                continue
            module.form += 1
            form, binding = self.head_expand(written, module)
            if binding is BEGIN:
                forms = list_items(form.cdr, "begin")
                self._introduce_definitions(forms)
                mark = _splice(written, splicing)
                if mark is not None:
                    pending.append(mark)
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
                name, options = self._define_global(identifier)
                yield self._at(form, ir.Define(name, value(module, name), **options))
            elif binding is DEFINE_SYNTAX or binding is DEFINE_SYNTAX_PARAMETER:
                yield self._at(form, self._define_syntax_global(form, binding))
            else:
                yield self.expand(
                    form, module, written=written if written.__class__ is Pair else None
                )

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
                    yield self.import_node(body)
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
                for item in self.conditional_declarations(body):
                    yield from declare(item)
            else:
                raise SyntaxError(f"unsupported define-library clause: {operator}")

        module = self.module
        # What an earlier `define-library` of the module assigned isn't
        # known to be what this one will.
        module.assigned = set()
        module.declaring = True
        try:
            for declaration in parts[1:]:
                yield from declare(declaration)
            variables = {
                names.munge(names.demunge(spec if spec.__class__ is str else spec[1]))
                for spec in exports
            }
            yield ir.Exports(tuple(exports), tuple(sorted(variables & module.assigned)))
        finally:
            module.declaring = False

    # -- Forms --------------------------------------------------------------

    def _at(self, form, node):
        if node.pos is None:
            node.pos = self.positions.get(id(form))
        return node

    def head_binding(self, form, env):
        """What the head of the pair `form` means, if it's syntax."""
        head = form.car
        kind = head.__class__
        if identifier_q(head):
            binding = self.access(head) or lookup(head, env)
            if self.observer is not None:
                if binding.__class__ is Special or binding.__class__ in _MACROS:
                    self.observer(head, binding, "syntax-use", env)
                elif binding.__class__ is tuple and binding[0] == "method":
                    self.observer(head, binding, "reference", env)
            return binding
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
        symbol = identifier if type(identifier) is Symbol else root(identifier)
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
        """Expand `form` until it isn't a macro use. Returns it with its head's meaning.

        A macro use is a pair whose head is a macro's keyword, or such a
        keyword alone.
        """
        while True:
            kind = form.__class__
            if kind is Pair:
                offset = self.positions.get(id(form))
                if offset is not None:
                    self.offset = offset
                binding = self.head_binding(form, env)
                if binding.__class__ not in _MACROS:
                    return form, binding
            elif identifier_q(form):
                binding = self._keyword(form, env)
                if binding is None:
                    return form, None
            else:
                return form, None
            if self.observer is not None and identifier_q(form):
                self.observer(form, binding, "syntax-use", env)
            form = self.invoke_macro(binding, form, env)

    def _keyword(self, identifier, env):
        """The macro that `identifier` alone is a use of, or None."""
        if self.access(identifier) is not None:
            return None
        binding = lookup(identifier, env)
        if binding.__class__ not in _MACROS or self._variable_instead(identifier, binding, env):
            return None
        return binding

    def _variable_instead(self, identifier, binding, env):
        """Whether a keyword alone is the module's variable of that name.

        It is where the keyword alone has no expansion, as that of a core
        form or a `syntax-rules` macro has none, and the module has such a
        variable: one defined before the keyword was, say.
        """
        if binding.__class__ is SyntaxParameter:
            binding = binding.current(env)
        return (
            (binding.__class__ is Special or binding.__class__ is SyntaxRules)
            and plain_identifier_q(identifier)
            and _python_name(identifier) in self.module.globals
        )

    def expand(self, form, env, tail=False, loop=None, written=None):
        """The node for the expression `form`.

        `written` is the pair that `form` is the expansion of, where the
        caller has expanded the macro uses at its head already.
        """
        kind = form.__class__
        if kind is Pair:
            # A form that is being expanded inside itself is a part of
            # itself, if it isn't one that a macro's procedure put there.
            if written is None:
                written = form
            key = id(written)
            open_ = self.open
            if key in open_:
                if part_of_itself_q(written):
                    raise SyntaxError(_CIRCULAR.format(source(written)))
                key = None
            else:
                open_.add(key)
            try:
                form, binding = self.head_expand(form, env)
                if form.__class__ is Pair:
                    if binding.__class__ is Special:
                        node = binding.handler(self, form, env, tail, loop)
                    else:
                        node = self._application(form, binding, env, tail, loop)
                    return self._at(form, node)
            finally:
                if key is not None:
                    open_.discard(key)
            kind = form.__class__
        if identifier_q(form):
            return self._reference(form, env, tail, loop)
        if isinstance(form, ir.Node):
            return form
        if kind is list or kind is MutableString:
            return ir.Const(strip(form))
        return ir.Const(form)

    @staticmethod
    def _check_local_scope(identifier, variable, env):
        """Reject a syntax object referring to a local outside its binding form."""
        if identifier.__class__ is Alias:
            while env.__class__ is Env:
                if variable in env.bindings.values():
                    return
                env = env.parent
            raise SyntaxError(f"identifier out of context: {source(identifier)}")

    def _reference(self, identifier, env, tail=False, loop=None):
        how = self.access(identifier)
        if how is not None:
            if self.observer is not None:
                self.observer(identifier, how, "reference", env)
            return self._python(identifier, how, env)
        binding = lookup(identifier, env)
        kind = binding.__class__
        if kind is ir.Variable:
            self._check_local_scope(identifier, binding, env)
            binding.references += 1
            if self.observer is not None:
                self.observer(identifier, binding, "reference", env)
            return ir.LocalRef(binding)
        if kind is Global:
            if self.observer is not None:
                self.observer(identifier, binding, "reference", env)
            return self._global(identifier, binding, env)
        # A syntax keyword where a variable is expected. A module can have a
        # variable of the same name.
        if self._variable_instead(identifier, binding, env):
            name = _python_name(identifier)
            if self.observer is not None:
                self.observer(identifier, Global(self.module, name), "reference", env)
            return ir.GlobalRef(name)
        if kind in _MACROS:
            # The keyword alone is a macro use.
            if self.observer is not None:
                self.observer(identifier, binding, "syntax-use", env)
            return self.expand(self.invoke_macro(binding, identifier, env), env, tail, loop)
        raise SyntaxError(f"{source(identifier)}: syntax keyword used as a variable")

    def _global(self, identifier, binding, env):
        name = binding.name
        module = binding.module
        if isinstance(module, FreshEnv):
            raise SyntaxError(f"unbound generated identifier: {source(identifier)}")
        if not name.isidentifier():
            raise SyntaxError(f"invalid identifier: {source(identifier)}")
        home = module.home(name)
        if home is not None:
            # An import shares a variable that its library assigns.
            return ir.GlobalRef(home.name, home.module)
        if module is self.module:
            if name in LIBRARY_BUILTINS and name not in module.globals:
                return ir.GlobalRef(name, checked=True)
            return ir.GlobalRef(name)
        # A macro's free identifier: the variable of the module that defined
        # the macro. If this module imported the same procedure under the
        # same name, its own variable will do.
        here = self.module.known_value(name)
        if (module.constant(name) and self.module.constant(name)
                and callable(here) and here is binding.value()):
            return ir.GlobalRef(name)
        return ir.GlobalRef(name, module.name)

    def _known_value(self, binding):
        """The value a module variable is sure to have, or `MISSING`."""
        if binding.module is self.module:
            return self.module.known_value(binding.name)
        return binding.value() if binding.module.constant(binding.name) else MISSING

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
                value = self.python_value(binding[1], binding[2])
        elif head.__class__ is ir.PyRef:
            value = self.python_value(head.module, head.attributes)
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
            # A variable that can be assigned isn't sure to keep the procedure.
            if primitive is not None and (
                binding.__class__ is not Global or binding.module.constant(binding.name)
            ):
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
        parameters, formals = list_parts(parts.car, "the formals of lambda")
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
        # The ids of the forms whose `begin` is being spliced.
        splicing = set()
        while pending:
            written = pending.pop()
            if written.__class__ is _Spliced:
                splicing.discard(written.key)
                continue
            form, binding = self.head_expand(written, frame)
            if binding is BEGIN:
                forms = list_items(form.cdr, "begin")
                # An empty `begin` is for where definitions go.
                if not forms and (expressions or sequence is not None):
                    raise SyntaxError("begin needs an expression")
                self._introduce_definitions(forms)
                mark = _splice(written, splicing)
                if mark is not None:
                    pending.append(mark)
                pending.extend(reversed(forms))
            elif binding is INCLUDE or binding is INCLUDE_CI:
                pending.extend(
                    reversed(self.include_forms(form, fold_case=binding is INCLUDE_CI))
                )
            elif (
                (binding is DEFINE or binding is DEFINE_SYNTAX or binding is DEFINE_SYNTAX_PARAMETER)
                and expressions
                and sequence is None
            ):
                raise SyntaxError(
                    f"a definition must come before its body's expressions: {source(form)}"
                )
            elif binding is DEFINE:
                identifier, value = self._parse_define(form)
                how = self.access(identifier)
                if how is not None:
                    items.append((form, _PYTHON, (identifier, how, value), False, None))
                elif toplevel:
                    name, options = self._define_global(identifier)
                    items.append((form, name, value, options, None))
                else:
                    if frame.get(identifier).__class__ is ir.Variable:
                        raise SyntaxError(
                            f"duplicate internal define name: {source(identifier)}"
                        )
                    variable = ir.Variable(root(identifier))
                    frame.bind(identifier, variable)
                    if self.observer is not None:
                        self.observer(identifier, variable, "definition", frame)
                    variables.append(variable)
                    items.append((form, variable, value, False, None))
            elif binding is DEFINE_SYNTAX or binding is DEFINE_SYNTAX_PARAMETER:
                identifier, spec = self._syntax_definition(form, binding)
                macro = self.transformer(spec, frame, source(identifier))
                if binding is DEFINE_SYNTAX_PARAMETER:
                    macro = SyntaxParameter(macro.name, macro)
                frame.define_macro(identifier, macro, spec, True)
                if self.observer is not None:
                    self.observer(identifier, macro, "definition", frame)
            else:
                expressions = True
                items.append(
                    (form, None, None, False, written if written.__class__ is Pair else None)
                )
        if sequence is None and not expressions:
            raise SyntaxError("a body needs an expression after its definitions")
        if not items:
            return ir.Const(())
        nodes = []
        last = len(items) - 1
        for index, (form, target, value, options, written) in enumerate(items):
            if target is None:
                final = index == last
                node = self.expand(
                    form, frame, tail and final, loop if final else None, written
                )
            elif target is _PYTHON:
                node = self._at(form, self._define_python(*value, frame))
                target = None
            elif toplevel:
                node = self._at(form, ir.Define(target, value(frame, target), **options))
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
        """The module variable a top-level definition of `identifier` sets.

        Returns its name and what else `ir.Define` is to be told.
        """
        module = self.module
        if identifier.__class__ is Alias:
            name = module.introduce(identifier)
        else:
            name = names.rename_keyword(str(identifier))
            if not name.isidentifier():
                raise SyntaxError(f"cannot define {source(identifier)}")
        # A definition shadows a macro of the same name: now, for the rest of
        # this source, and when the module runs, for its importers. It also
        # gives the module a variable of its own where an import shared a
        # library's or gave a value from Python.
        options = {}
        if module.own(name):
            options["forget"] = True
        if module.has_copies(name):
            options["publish"] = True
        module.defined[name] = module.form
        remaining = module.upcoming.get(name)
        if remaining is not None:
            if remaining > 1:
                module.upcoming[name] = remaining - 1
            else:
                del module.upcoming[name]
        if self.observer is not None:
            self.observer(identifier, Global(module, name), "definition", module)
        return name, options

    def _syntax_definition(self, form, keyword):
        """The identifier and the transformer spec of a syntax definition."""
        try:
            identifier, spec = list_items(form.cdr)
        except (SyntaxError, ValueError):
            identifier = None
        if not identifier_q(identifier):
            raise SyntaxError(f"{keyword.name} requires a name and a transformer")
        self._variable_name(identifier, "a macro")
        return identifier, spec

    def transformer(self, spec, env, name):
        """The macro of a keyword `name` whose transformer is `spec` in `env`."""
        macro, node = self._transformer_parts(spec, env, name)
        if macro is None:
            if self.evaluate is None:
                raise SyntaxError(f"{name}: a transformer can't be evaluated here")
            macro = _macro_of(name, env, self.evaluate(node))
        return macro

    def _transformer_parts(self, spec, env, name):
        """What the transformer `spec` of a syntax definition in `env` is.

        Returns the macro and None for rules (`syntax-rules` or
        `identifier-syntax`), which aren't expressions. Anything else is an
        expression whose value is the transformer, as that of a call of
        `er-macro-transformer` is: then None and the expression's node.
        """
        spec, binding = self.head_expand(spec, env)
        if binding is SYNTAX_RULES:
            return SyntaxRules.parse(spec, env, name), None
        if binding is IDENTIFIER_SYNTAX:
            return IdentifierSyntax.parse(spec, env, name), None
        # The expression is evaluated as the program is compiled, when a
        # variable of the procedures it's written in has no value. Every use
        # of a local variable is counted, so a count that moved is a use.
        counts = []
        frame = env
        while frame.__class__ is Env:
            for bound in frame.bindings.values():
                if bound.__class__ is ir.Variable:
                    counts.append((bound, bound.references))
            frame = frame.parent
        node = self.expand(spec, env)
        for variable, references in counts:
            if variable.references != references:
                raise SyntaxError(
                    f"{name}: a transformer is evaluated when the program is "
                    f"compiled, so it can't use the local variable {variable.name}"
                )
        return None, node

    def _define_syntax_global(self, form, keyword):
        module = self.module
        identifier, spec = self._syntax_definition(form, keyword)
        if identifier.__class__ is Alias:
            name = module.introduce(identifier)
        else:
            name = names.rename_keyword(str(identifier))
        macro, node = self._transformer_parts(spec, module, source(identifier))
        parameter = keyword is DEFINE_SYNTAX_PARAMETER
        if macro is not None:
            # A template's assignment is made where the macro is used.
            module.assigned |= _written_assignments(spec)
        return self.syntax_declaration(identifier, name, macro, node, parameter)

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
        if self.observer is not None:
            self.observer(identifier, variable, "definition", frame)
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
            forms.extend(self.read_include(path, fold_case, keep))
        return forms


_CIRCULAR = "{} is a part of itself, and only a literal can be circular"


class _Spliced:
    """Marks, among the forms waiting to be expanded, the end of a `begin`'s forms."""

    __slots__ = ("key",)

    def __init__(self, key):
        self.key = key


def _splice(form, splicing):
    """Note that the forms of the `begin` that `form` is are next, and return their mark.

    A `begin` that is one of its own forms would be spliced for ever. One
    that comes up again because a macro's procedure returned it has no mark.
    """
    key = id(form)
    if key in splicing:
        if form.__class__ is Pair and part_of_itself_q(form):
            raise SyntaxError(_CIRCULAR.format(source(form)))
        return None
    splicing.add(key)
    return _Spliced(key)


def written_definitions(forms, found):
    """Count, by variable name, the definitions written in top-level `forms`.

    This reads the text only, before anything is expanded, so it misses the
    definitions that macros make and counts a `define` that isn't the usual
    one. It's a hint for `ModuleEnv.known_value`.
    """
    return _written_definitions(forms, found, set())


def _written_definitions(forms, found, inside):
    """`written_definitions`, where `inside` has the ids of the `begin`s that `forms` are in."""
    for form in forms:
        while form.__class__ is Pair and plain_identifier_q(form.car):
            head = form.car.name
            rest = form.cdr
            if head == "define" and rest.__class__ is Pair:
                target = rest.car
                if target.__class__ is Pair:
                    target = target.car
                if plain_identifier_q(target):
                    name = names.rename_keyword(str(target))
                    found[name] = found.get(name, 0) + 1
            elif head == "begin":
                _written_definitions_in(form, rest, found, inside)
            elif head == "define-library" and rest.__class__ is Pair:
                for declaration in _written_items(rest.cdr):
                    if (
                        declaration.__class__ is Pair
                        and plain_identifier_q(declaration.car)
                        and declaration.car.name == "begin"
                    ):
                        _written_definitions_in(declaration, declaration.cdr, found, inside)
            break
    return found


def _written_items(body):
    """The items of a list as it's written. A circular one, which is an error, has none."""
    try:
        return list_parts(body)[0]
    except SyntaxError:
        return []


def _written_definitions_in(form, body, found, inside):
    # A `begin` that is one of its own forms is an error that the expander reports.
    if id(form) not in inside:
        inside.add(id(form))
        _written_definitions(_written_items(body), found, inside)
        inside.discard(id(form))


def _written_assignments(datum):
    """The names of the variables that `datum` has a `set!` of, as its text shows.

    A name that isn't a variable, as a pattern variable isn't, does no harm
    in `ModuleEnv.assigned`. An assignment that this misses, as it does one
    in a vector, is published when it's made (see `syntax.Binding`).
    """
    found = set()
    seen = set()
    pending = [datum]
    while pending:
        datum = pending.pop()
        if datum.__class__ is not Pair or id(datum) in seen:
            continue
        seen.add(id(datum))
        rest = datum.cdr
        if (
            identifier_q(datum.car)
            and root(datum.car).name == "set!"
            and rest.__class__ is Pair
            and identifier_q(rest.car)
        ):
            found.add(names.rename_keyword(str(root(rest.car))))
        pending.append(datum.car)
        pending.append(rest)
    return found


def source_text(path):
    """The text of a source file, noted as one that the module being compiled read."""
    text = Path(path).read_text("utf8")
    libraries.note_source(path, text)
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
    if cyclic_q(datum):
        raise SyntaxError("an import set can't have a cycle in it")
    return _import_spec(strip(datum))


def _import_spec(datum):
    if datum.__class__ is Pair or null_q(datum):
        return tuple(_import_spec(item) for item in list_items(datum, "an import set"))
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


def _syntax(x, form, env, tail, loop):
    (template,) = _arguments(form, "syntax", 1, 1)
    if cyclic_q(template):
        raise SyntaxError("a syntax template cannot contain a cycle")
    rules = SyntaxRules("syntax", env)
    template = rules._instantiate(template, {}, lambda identifier: identifier)
    return ir.SyntaxTemplate(template, env)


def _quasiquote(x, form, env, tail, loop):
    (template,) = _arguments(form, "quasiquote", 1, 1)
    return _quasi(x, template, 1, env, set())


def _quasi(x, datum, depth, env, path):
    """The node that builds the quasiquoted `datum`.

    `path` has the ids of the pairs and vectors of the template that `datum`
    is a part of. R7RS 2.4 has a circular template as an error, where a
    literal in an expression that the template unquotes can be circular.
    """
    kind = datum.__class__
    if kind is not Pair and kind is not list:
        return ir.Const(strip(datum))
    if id(datum) in path:
        raise SyntaxError("a quasiquote template can't have a cycle in it")
    path.add(id(datum))
    try:
        return _quasi_parts(x, datum, depth, env, path)
    finally:
        path.discard(id(datum))


def _quasi_parts(x, datum, depth, env, path):
    if datum.__class__ is Pair:
        head = datum.car
        operand = datum.cdr
        unary = operand.__class__ is Pair and null_q(operand.cdr)
        if unary and _unquote_q(head, UNQUOTE_KEYWORD, UNQUOTE, env):
            if depth == 1:
                return x.expand(operand.car, env)
            return _quasi_list(
                [ir.Const(strip(head)), _quasi(x, operand.car, depth - 1, env, path)]
            )
        if unary and _means_q(head, QUASIQUOTE, env):
            return _quasi_list(
                [ir.Const(strip(head)), _quasi(x, operand.car, depth + 1, env, path)]
            )
        if (
            head.__class__ is Pair
            and _unquote_q(head.car, UNQUOTE_SPLICING_KEYWORD, UNQUOTE_SPLICING, env)
            and head.cdr.__class__ is Pair
            and null_q(head.cdr.cdr)
        ):
            rest = _quasi(x, datum.cdr, depth, env, path)
            if depth == 1:
                spliced = x.expand(head.cdr.car, env)
                if rest.__class__ is ir.Const and null_q(rest.value):
                    return spliced
                return ir.Call(runtime(_PAIRS, "scheme_append"), [spliced, rest])
            first = _quasi_list(
                [ir.Const(strip(head.car)), _quasi(x, head.cdr.car, depth - 1, env, path)]
            )
            return _quasi_cons(first, rest)
        return _quasi_cons(
            _quasi(x, head, depth, env, path), _quasi(x, datum.cdr, depth, env, path)
        )
    items = _quasi(x, scheme_list(datum), depth, env, path)
    if items.__class__ is ir.Const:
        return ir.Const(strip(datum))
    return ir.Call(runtime(_PAIRS, "list_to_vector"), [items])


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
    name, options = x._define_global(identifier)
    return ir.Define(name, value(env, name), **options)


def _set(x, form, env, tail, loop):
    target, value = _arguments(form, "set!", 2, 2)
    how = x.access(target)
    if how is None and not identifier_q(target):
        raise SyntaxError(f"set! requires a variable, got {source(target)}")
    if how is not None:
        if x.observer is not None:
            x.observer(target, how, "write", env)
        return x._set_python(target, how, x.expand(value, env), env)
    binding = lookup(target, env)
    kind = binding.__class__
    if kind in _MACROS:
        # The keyword of a variable transformer: the macro says what's assigned.
        if x.observer is not None:
            x.observer(target, binding, "write", env)
        return x.expand(x.invoke_macro(binding, form, env, assignment=True), env, tail, loop)
    if x.observer is not None:
        x.observer(target, binding, "write", env)
    value = x.expand(value, env)
    if kind is ir.Variable:
        x._check_local_scope(target, binding, env)
        binding.references += 1
        binding.assigned = True
        return ir.SetLocal(binding, value)
    if kind is not Global:
        raise SyntaxError(f"set!: {source(target)} is a syntax keyword")
    name = binding.name
    if not name.isidentifier():
        raise SyntaxError(f"set!: invalid identifier {source(target)}")
    module = binding.module
    if isinstance(module, FreshEnv):
        raise SyntaxError(f"set!: unbound generated identifier: {source(target)}")
    home = module.home(name)
    if home is not None:
        # An import shares a variable that its library assigns. R7RS has an
        # assignment by the importing module as an error. Here it's to the
        # library's variable.
        return ir.SetGlobal(home.name, home.module, value)
    module.assigned.add(name)
    return ir.SetGlobal(
        name, None if module is x.module else module.name, value, module.has_copies(name)
    )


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
        if not body:
            raise SyntaxError("a case clause needs an expression")
        if _means_q(body[0], ARROW, env):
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
        for binding, (identifier, macro) in zip(bindings, macros):
            frame.define_macro(identifier, macro, binding.cdr.car, recursive)
            if x.observer is not None:
                x.observer(identifier, macro, "definition", frame)
        return x.body(list_items(parts.cdr, f"{name} body"), frame, tail, loop)

    return handler


def _syntax_parameterize(x, form, env, tail, loop):
    name = "syntax-parameterize"
    parts = form.cdr
    if parts.__class__ is not Pair:
        raise SyntaxError(f"{name} requires bindings")
    try:
        bindings = list_items(parts.car)
    except SyntaxError:
        raise SyntaxError(f"{name} bindings must be a list") from None
    adjusted = {}
    for binding in bindings:
        try:
            keyword, spec = list_items(binding)
        except (SyntaxError, ValueError):
            raise SyntaxError(
                f"{name} bindings must be (keyword transformer) pairs"
            ) from None
        if not identifier_q(keyword):
            raise SyntaxError(
                f"{name}: a keyword must be an identifier, got {source(keyword)}"
            )
        parameter = None if x.access(keyword) is not None else lookup(keyword, env)
        if parameter.__class__ is not SyntaxParameter:
            raise SyntaxError(f"{name}: {source(keyword)} is not a syntax parameter")
        if parameter in adjusted:
            raise SyntaxError(f"{name}: {source(keyword)} is adjusted twice")
        adjusted[parameter] = x.transformer(spec, env, source(keyword))
    # The body is a scope of its own, as a `let-syntax` body is. The keywords
    # aren't bound in it: its frame says which macro each one has there.
    frame = Env(env)
    frame.parameters = adjusted
    return x.body(list_items(parts.cdr, f"{name} body"), frame, tail, loop)


def _transformer_spec(name):
    # Rules aren't an expression, as R7RS has `syntax-rules`: they have no value.
    def handler(x, form, env, tail, loop):
        raise SyntaxError(f"{name} is only allowed as the transformer of a syntax definition")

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
    return x.import_node(specs)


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
            "(name value ...)"
        ) from None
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
    if form.__class__ is not Pair:
        raise SyntaxError(f"{source(form)}: syntax keyword used as a variable")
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
DEFINE_SYNTAX_PARAMETER = Special("define-syntax-parameter", _define_syntax)
SET = Special("set!", _set)
DEFINE_LIBRARY = Special("define-library", _define_library)
IMPORT = Special("import", _import)
INCLUDE = Special("include", _include(False))
INCLUDE_CI = Special("include-ci", _include(True))
LAMBDA = Special("lambda", _lambda)
SYNTAX_RULES = Special("syntax-rules", _transformer_spec("syntax-rules"))
IDENTIFIER_SYNTAX = Special("identifier-syntax", _transformer_spec("identifier-syntax"))
_NAMED_LAMBDA_KW = Special("lambda/kw", _named_lambda_kw)

# The core forms by the names that `ocotillo.lang.core` exports them under.
CORE = {
    "syntax": Special("syntax", _syntax),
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
    "set!": SET,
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
    "identifier-syntax": IDENTIFIER_SYNTAX,
    "define-syntax-parameter": DEFINE_SYNTAX_PARAMETER,
    "syntax-parameterize": Special("syntax-parameterize", _syntax_parameterize),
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
