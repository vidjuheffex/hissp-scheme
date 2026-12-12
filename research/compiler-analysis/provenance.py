"""Research source provenance through the *existing* syntax-rules expander.

Controlled inputs only. This uses fresh Symbol instances as compiler-only
occurrence carriers and patches the places where the probe needs canonical
symbols or retained macro objects. It is not a proposed runtime representation,
a security sandbox, or an implementation of a second scope engine.
"""

from __future__ import annotations

import unittest
from collections import defaultdict
from dataclasses import dataclass
from types import ModuleType
from unittest.mock import patch

from ocotillo.lang import derived, expand, ir, read, syntax
from ocotillo.lang.syntax import Alias, Env, Global, Mark, ModuleEnv, identifier_q
from ocotillo.runtime.base_runtime import eq_q
from ocotillo.runtime.pairs import Pair
from ocotillo.runtime.symbols import Symbol, intern, string_to_symbol

from probe import Declarations, MACROS


@dataclass(frozen=True, slots=True)
class Span:
    file: str
    start: int
    end: int
    line: int
    column: int


@dataclass(frozen=True, slots=True)
class Event:
    span: Span
    role: str
    binding: object


class OccurrenceReader(read._Reader):
    """Read ordinary data, but give each written symbol an occurrence carrier.

    The analysis owns the carriers. Normal SourceReader and Scheme read still
    return interned symbols. Datum labels and fabricated abbreviation heads
    need additional provenance policy; we do not claim coverage of them here.
    """

    def _item(self, char):
        start = self.source.offset() - 1
        datum = super()._item(char)
        if type(datum) is Symbol and char != "#":
            datum = Symbol(str(datum))
            line, column = self.source.location(start)
            span = Span(self.source.filename, start, self.source.offset(), line, column)
            self.provenance[id(datum)] = (datum, span)
        return datum


class OccurrenceSource(read.SourceReader):
    _reader_type = OccurrenceReader

    def __init__(self, text, filename, provenance):
        super().__init__(text, filename)
        self._reader.provenance = provenance


_original_root = syntax.root


def canonical_root(identifier):
    root = _original_root(identifier)
    return intern(str(root)) if type(root) is Symbol else root


def data_without_occurrences(datum):
    """At a syntax-to-data boundary, restore the original interned symbols.

    Use the compiler's graph copier for this experiment. The ordinary reader
    and data representation are not changed. Copying every graph is not a
    production performance recommendation.
    """
    def leaf(part):
        return canonical_root(part) if identifier_q(part) else part

    if type(datum) in (Pair, list):
        return syntax.copy_graph(datum, leaf)
    return leaf(datum)


def transcribe_with_occurrences(macro, template, bindings):
    """Keep the real transcriber and its hygiene mark; don't coalesce leaves.

    The only difference from SyntaxRules._transcribe is the alias allocation
    policy. Equal aliases with one mark still denote the same identifier.
    """
    mark = Mark(macro.env)
    try:
        return macro._instantiate(template, bindings,
                                  lambda identifier: Alias(identifier, mark))
    except SyntaxError as error:
        raise SyntaxError(f"{macro.name}: {error.msg}") from None


class Provenance(Declarations):
    def __init__(self, *, distinct_aliases=True):
        super().__init__()
        self.distinct_aliases = distinct_aliases
        self.provenance = {}
        self.events = []
        self.macros_by_rules = {}
        self.sources = {}
        self.syntax_definitions = {}

    def span(self, identifier):
        while type(identifier) is Alias:
            identifier = identifier.symbol
        record = self.provenance.get(id(identifier))
        return record[1] if record is not None and record[0] is identifier else None

    def key(self, binding):
        # Resolve Global identity just as the existing compiler compares
        # imported bindings. Locals and macros retain their actual objects.
        if type(binding) is Global:
            return binding.module.origins.get(
                binding.name, (binding.module, binding.name)
            )
        return binding

    def record(self, identifier, binding, role):
        span = self.span(identifier)
        if span is not None:
            self.events.append(Event(span, role, self.key(binding)))

    def __enter__(self):
        super().__enter__()
        add = lambda owner, name, value: self.stack.enter_context(
            patch.object(owner, name, value)
        )
        for owner in (syntax, expand, derived):
            add(owner, "root", canonical_root)
            add(owner, "strip", data_without_occurrences)
        # Saving the actual SyntaxRules object avoids losing its source
        # locations at the compiler's execution-oriented serialization step.
        encoded = expand.SyntaxRules.encoded

        def keep_rules(macro, module):
            data = encoded(macro, module)
            self.macros_by_rules[id(data)] = (data, macro)
            return data

        add(expand.SyntaxRules, "encoded", keep_rules)
        if self.distinct_aliases:
            add(expand.SyntaxRules, "_transcribe", transcribe_with_occurrences)

        bind = Env.bind
        define = expand.Expander._define_global
        ref = expand.Expander._reference
        head = expand.Expander.head_binding
        syntax_def = expand.Expander._define_syntax_global

        def trace_bind(frame, identifier, binding):
            bind(frame, identifier, binding)
            self.record(identifier, binding, "definition")

        def trace_define(expander, identifier):
            name, options = define(expander, identifier)
            self.record(identifier, Global(expander.module, name), "definition")
            return name, options

        def trace_reference(expander, identifier, env, *args, **kwargs):
            result = ref(expander, identifier, env, *args, **kwargs)
            if type(result) is ir.LocalRef:
                self.record(identifier, result.variable, "reference")
            elif type(result) is ir.GlobalRef:
                binding = syntax.lookup(identifier, env)
                # The actual lookup is shared; no independent scope rules.
                self.record(identifier, binding, "reference")
            elif type(result) is ir.PyRef:
                self.record(identifier, ("python", result.module, result.attributes),
                            "reference")
            return result

        def trace_head(expander, form, env):
            binding = head(expander, form, env)
            if type(binding) in (*expand._MACROS, expand.Special):
                self.record(form.car, binding, "syntax-use")
            elif type(binding) is tuple and binding[0] == "method":
                self.record(form.car, ("python-method", binding[1]), "reference")
            return binding

        def trace_syntax_definition(expander, form, keyword):
            result = syntax_def(expander, form, keyword)
            self.syntax_definitions[id(result)] = (result, form.cdr.car)
            return result

        add(Env, "bind", trace_bind)
        add(expand.Expander, "_define_global", trace_define)
        add(expand.Expander, "_reference", trace_reference)
        add(expand.Expander, "head_binding", trace_head)
        add(expand.Expander, "_define_syntax_global", trace_syntax_definition)
        return self

    def stage(self, node, env):
        if type(node) is ir.DefineSyntax and node.rules is not None:
            data, macro = self.macros_by_rules[id(node.rules)]
            assert data is node.rules
            binding = expand.SyntaxParameter(macro.name, macro) if node.parameter else macro
            env.macros[node.name] = binding
            self.staged_macros += 1
            self.record(self.syntax_definitions[id(node)][1], binding, "definition")
        else:
            super().stage(node, env)

    def analyze(self, source, target=None, *, filename=None):
        target = target if target is not None else ModuleType("probe_consumer")
        filename = filename or target.__name__ + ".scm"
        self.sources[filename] = source
        env = ModuleEnv.of(vars(target))
        reader = OccurrenceSource(source, filename, self.provenance)
        forms = list(reader)
        env.upcoming = expand.written_definitions(forms, {})
        expander = expand.Expander(env, filename=filename, positions=reader.positions)
        nodes = []
        for form in forms:
            for node in expander.toplevel(form):
                nodes.append(node)
                self.stage(node, env)
        return env, nodes

    def at(self, filename, anchor, token, *, occurrence=0):
        source = self.sources[filename]
        if source.count(anchor) != 1:
            raise ValueError(f"anchor is not unique in {filename}: {anchor!r}")
        start = source.index(anchor)
        # The tests use unique anchors and explicit substring occurrences.
        relative = -1
        for _ in range(occurrence + 1):
            relative = anchor.index(token, relative + 1)
        start += relative
        return {event for event in self.events
                if event.span.file == filename and event.span.start == start
                and event.span.end == start + len(token)}

    def bindings_at(self, *args, **kwargs):
        return {event.binding for event in self.at(*args, **kwargs)}

    def binding_at(self, *args, **kwargs):
        bindings = self.bindings_at(*args, **kwargs)
        if len(bindings) != 1:
            raise AssertionError(f"expected one binding, found {len(bindings)}: {args}")
        return next(iter(bindings))


LIB = """
(define-library (probe macros)
  (export with-value with-temp nested with-many bind-twice)
  (import (scheme base))
  (begin
    (define-syntax with-value
      (syntax-rules ()
        ((_ name value body) (let ((name value)) body))))
    (define-syntax with-temp
      (syntax-rules ()
        ((_ expression) (let ((tmp 10)) (+ tmp expression)))))
    (define-syntax nested
      (syntax-rules ()
        ((_ name expression) (with-value name 42 expression))))
    (define-syntax with-many
      (syntax-rules ()
        ((_ ((name value) ...) body) (let ((name value) ...) body))))
    (define-syntax bind-twice
      (syntax-rules ()
        ((_ name)
         (list (let ((name 1)) name) (let ((name 2)) name)))))))
"""


def load_library(driver):
    library = ModuleType("probe_macros")
    driver.providers[MACROS] = library
    env, _ = driver.analyze(LIB, library, filename="macros.sld")
    return env


class ProvenanceTests(unittest.TestCase):
    def test_normal_reader_still_interns_symbols(self):
        datum, = read.SourceReader("(x x)")
        self.assertIs(datum.car, datum.cdr.car)
        self.assertIs(datum.car, string_to_symbol("x"))

    def test_fresh_occurrences_are_not_runtime_symbols(self):
        # This is why the carriers must not escape the compiler boundary.
        x = Symbol(str(string_to_symbol("x")))
        y = Symbol(str(string_to_symbol("x")))
        self.assertEqual(x, y)
        self.assertIsNot(x, y)
        self.assertFalse(eq_q(x, y))
        self.assertIs(canonical_root(x), canonical_root(y))

    def test_occurrences_resolve_to_actual_scopes(self):
        with Provenance() as driver:
            _, nodes = driver.analyze("""
(import (scheme base))
(define x 10)
(let ((x 20) (y x)) (+ x y))
(let* ((x 30) (y x)) (+ x y))
""")
        file = "probe_consumer.scm"
        a, b = nodes[-2:]
        self.assertIs(driver.binding_at(file, "(x 20)", "x"), a.variables[0])
        self.assertIs(driver.binding_at(file, "(let ((x 20) (y x)) (+ x y))", "x",
                                        occurrence=2), a.variables[0])
        self.assertEqual(driver.binding_at(file, "(define x 10)", "x"),
                         driver.binding_at(file, "((x 20) (y x))", "x", occurrence=1))
        self.assertIs(driver.binding_at(file, "((x 30) (y x))", "x", occurrence=1),
                      b.variables[0])

    def test_macro_argument_binder_and_reference_keep_their_written_spans(self):
        with Provenance() as driver:
            load_library(driver)
            _, nodes = driver.analyze("""
(import (scheme base) (probe macros))
(define x 100)
(with-value x 42 (+ x 1))
""")
        file = "probe_consumer.scm"
        node = nodes[-1]
        binder = driver.at(file, "with-value x 42", "x")
        reference = driver.at(file, "(+ x 1)", "x")
        self.assertEqual({e.role for e in binder}, {"definition"})
        self.assertEqual({e.role for e in reference}, {"reference"})
        self.assertIs(next(iter(binder)).binding, node.variables[0])
        self.assertIs(next(iter(reference)).binding, node.variables[0])
        self.assertNotEqual(next(iter(binder)).span, next(iter(reference)).span)
        self.assertNotEqual(driver.binding_at(file, "(define x 100)", "x"),
                            node.variables[0])
        # A macro use navigates to the very macro object stored by the library.
        self.assertIs(driver.binding_at(file, "(with-value x 42", "with-value"),
                      driver.binding_at("macros.sld", "(define-syntax with-value",
                                        "with-value"))

    def test_original_alias_cache_coalesces_different_template_locations(self):
        with Provenance(distinct_aliases=False) as driver:
            load_library(driver)
            _, nodes = driver.analyze("(import (scheme base) (probe macros))\n(with-temp 1)")
        binder = driver.at("macros.sld", "(tmp 10)", "tmp")
        ref = driver.at("macros.sld", "(+ tmp expression)", "tmp")
        self.assertEqual({event.role for event in binder}, {"definition", "reference"})
        self.assertFalse(ref)
        self.assertIs(nodes[-1].body.arguments[0].variable, nodes[-1].variables[0])

    def test_distinct_aliases_keep_hygiene_and_template_spans(self):
        with Provenance() as driver:
            load_library(driver)
            _, nodes = driver.analyze("""
(import (scheme base) (probe macros))
(let ((tmp 99)) (with-temp tmp))
""")
        outer = nodes[-1]
        inner = outer.body
        definition = driver.at("macros.sld", "(tmp 10)", "tmp")
        reference = driver.at("macros.sld", "(+ tmp expression)", "tmp")
        self.assertEqual({event.role for event in definition}, {"definition"})
        self.assertEqual({event.role for event in reference}, {"reference"})
        self.assertIs(next(iter(definition)).binding, inner.variables[0])
        self.assertIs(next(iter(reference)).binding, inner.variables[0])
        self.assertIs(driver.binding_at("probe_consumer.scm", "(with-temp tmp)", "tmp"),
                      outer.variables[0])
        self.assertIsNot(inner.variables[0], outer.variables[0])

    def test_nested_macro_and_ellipsis_keep_argument_locations(self):
        with Provenance() as driver:
            load_library(driver)
            _, nodes = driver.analyze("""
(import (scheme base) (probe macros))
(nested n (+ n 1))
(with-many ((a 10) (b 20)) (+ a b))
""")
        nested, repeated = nodes[-2:]
        file = "probe_consumer.scm"
        self.assertIs(driver.binding_at(file, "nested n", "n", occurrence=1),
                      nested.variables[0])
        self.assertIs(driver.binding_at(file, "(+ n 1)", "n"), nested.variables[0])
        for i, name in enumerate(("a", "b")):
            self.assertIs(driver.binding_at(file, f"({name} {(i+1)*10})", name),
                          repeated.variables[i])
            self.assertIs(driver.binding_at(file, "(+ a b)", name), repeated.variables[i])

    def test_one_written_argument_can_mean_multiple_bindings(self):
        with Provenance() as driver:
            load_library(driver)
            _, nodes = driver.analyze("""
(import (scheme base) (probe macros))
(bind-twice x)
""")
        event_set = driver.at("probe_consumer.scm", "(bind-twice x)", "x")
        variables = {node.variables[0] for node in nodes[-1].arguments}
        self.assertEqual(len(variables), 2)
        self.assertEqual({event.binding for event in event_set}, variables)
        self.assertEqual({event.role for event in event_set}, {"definition", "reference"})
        self.assertEqual(len(event_set), 4)
        self.assertEqual(len({event.span for event in event_set}), 1)

    def test_repeated_expansions_do_not_coalesce_generated_binders(self):
        with Provenance() as driver:
            load_library(driver)
            _, nodes = driver.analyze("""
(import (scheme base) (probe macros))
(with-temp 1)
(with-temp 2)
""")
        variables = {node.variables[0] for node in nodes[-2:]}
        self.assertEqual(len(variables), 2)
        self.assertEqual(driver.bindings_at("macros.sld", "(tmp 10)", "tmp"), variables)
        self.assertEqual(driver.bindings_at("macros.sld", "(+ tmp expression)", "tmp"), variables)

    def test_quoted_graphs_canonicalize_symbols(self):
        with Provenance() as driver:
            _, nodes = driver.analyze("""
(import (scheme base))
'(x x)
'#0=(x . #0#)
""")
        quoted = nodes[-2].value
        cycle = nodes[-1].value
        self.assertIs(quoted.car, quoted.cdr.car)
        self.assertIs(quoted.car, string_to_symbol("x"))
        self.assertIs(cycle.cdr, cycle)
        self.assertIs(cycle.car, quoted.car)
        self.assertFalse(driver.at("probe_consumer.scm", "'(x x)", "x"))

    def test_procedural_macro_sealing_has_its_own_coalescing_boundary(self):
        # _Seal itself is internal syntax manipulation, not user execution.
        # Demonstrate the independent provenance problem without running a
        # transformer. Procedural macro analysis is intentionally blocked.
        with Provenance() as driver:
            source = OccurrenceSource("(keyword x x)", "seal.scm", driver.provenance)
            form = next(source)
            env = ModuleEnv.of({"__name__": "probe"})
            seal = expand._Seal(form.car, env)
            sealed = seal.seal(form)
            first = sealed.cdr.car
            second = sealed.cdr.cdr.car
            self.assertIs(first, second)
            self.assertEqual(driver.span(first), driver.span(second))
            self.assertNotEqual(driver.span(form.cdr.car), driver.span(form.cdr.cdr.car))

    def test_python_reference_spans_and_lexical_imports(self):
        with Provenance() as driver:
            _, nodes = driver.analyze("""
(import (scheme base) ocotillo.lang.dot_syntax (only probe_python add-one))
(add-one 1)
(probe_python..add_one 2)
(.upper "hello")
""")
        file = "probe_consumer.scm"
        imported = driver.binding_at(file, "(add-one 1)", "add-one")
        self.assertIs(imported[0], driver.providers["probe_python"])
        self.assertEqual(driver.binding_at(file, "(probe_python..add_one 2)",
                                           "probe_python..add_one"),
                         ("python", "probe_python", ("add_one",)))
        self.assertEqual(driver.binding_at(file, '(.upper "hello")', ".upper"),
                         ("python-method", "upper"))
        self.assertIsInstance(nodes[-2].function, ir.PyRef)


if __name__ == "__main__":
    unittest.main(verbosity=2)
