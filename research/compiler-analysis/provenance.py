"""Research source provenance through the *existing* syntax-rules expander.

Controlled inputs only. The opt-in WrittenIdentifier representation and the
occurrence-sensitive alias caches are compiler code on this research branch.
The remaining instrumentation observes bindings and retains macro objects.
This is not a security sandbox or an implementation of a second scope engine.
"""

from __future__ import annotations

import unittest
from dataclasses import dataclass
from types import ModuleType
from unittest.mock import patch

from ocotillo import names
from ocotillo.lang import expand, ir, module, read, syntax
from ocotillo.lang.syntax import Alias, Env, Global, Mark, ModuleEnv, SourceSpan, WrittenIdentifier
from ocotillo.runtime.pairs import Pair
from ocotillo.runtime.symbols import Symbol, string_to_symbol, symbol_q

from probe import Declarations, MACROS


@dataclass(frozen=True, slots=True)
class Event:
    span: SourceSpan
    role: str
    binding: object


def transcribe_with_coalesced_aliases(macro, template, bindings):
    """Negative control: the compiler's original alias-cache policy."""
    mark = Mark(macro.env)
    renames = {}

    def alias(identifier):
        renamed = renames.get(identifier)
        if renamed is None:
            renamed = renames[identifier] = Alias(identifier, mark)
        return renamed

    return macro._instantiate(template, bindings, alias)


class Provenance(Declarations):
    def __init__(self, *, distinct_aliases=True):
        super().__init__()
        self.distinct_aliases = distinct_aliases
        self.events = []
        self.macros_by_rules = {}
        self.sources = {}
        self.syntax_definitions = {}

    def span(self, identifier):
        return syntax.identifier_span(identifier)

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
        # Saving the actual SyntaxRules object avoids losing its source
        # locations at the compiler's execution-oriented serialization step.
        encoded = expand.SyntaxRules.encoded

        def keep_rules(macro, module):
            data = encoded(macro, module)
            self.macros_by_rules[id(data)] = (data, macro)
            return data

        add(expand.SyntaxRules, "encoded", keep_rules)
        if not self.distinct_aliases:
            add(expand.SyntaxRules, "_transcribe", transcribe_with_coalesced_aliases)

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
        reader = read.SyntaxSourceReader(source, filename)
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

    def test_written_identifiers_are_not_runtime_symbols(self):
        datum, = read.SyntaxSourceReader("(x x)", "example.scm")
        x, y = datum.car, datum.cdr.car
        self.assertIs(type(x), WrittenIdentifier)
        self.assertEqual(x, y)
        self.assertEqual(x, string_to_symbol("x"))
        self.assertEqual(string_to_symbol("x"), x)
        self.assertEqual(hash(x), hash(string_to_symbol("x")))
        self.assertIsNot(x, y)
        self.assertNotEqual(x.span, y.span)
        self.assertFalse(symbol_q(x))
        self.assertIs(syntax.root(x), syntax.root(y))
        self.assertIs(syntax.strip(x), string_to_symbol("x"))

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

    def test_sealing_and_opening_preserve_distinct_written_identifiers(self):
        # This exercises the compiler's syntax manipulation only, not an
        # arbitrary procedural transformer. Mark equality is independent
        # of occurrence identity in both explicit-renaming and low-level cases.
        for low_level in (False, True):
            with self.subTest(low_level=low_level):
                form, = read.SyntaxSourceReader("(keyword x x)", "seal.scm")
                env = ModuleEnv.of({"__name__": "probe"})
                seal = expand._Seal(form.car, env, low_level=low_level)
                sealed = seal.seal(form)
                first, second = sealed.cdr.car, sealed.cdr.cdr.car
                self.assertIsNot(first, second)
                self.assertEqual(first, second)
                self.assertNotEqual(syntax.identifier_span(first),
                                    syntax.identifier_span(second))
                opened = seal.open(sealed)
                self.assertIs(opened.cdr.car, form.cdr.car)
                self.assertIs(opened.cdr.cdr.car, form.cdr.cdr.car)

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


class ExecutionCompatibilityTests(unittest.TestCase):
    def test_compiler_and_emitter_accept_annotated_input(self):
        # This is a trusted, fixed execution fixture, unlike the analysis
        # harness. Compare actual Scheme results using the ordinary compiler
        # and Python emitter with both readers; don't enable it by default.
        text = """
(import (scheme base))
(define x 100)
(define-syntax with-value
  (syntax-rules ()
    ((_ var val body) (let ((var val)) body))))
(define answer (with-value x 42 (+ x 1)))
(define quoted '(x x))
(define circular '#0=(x . #0#))
(define from-case (case 'x ((x) 'correct) (else 'wrong)))
(define quasi (let ((x 7)) `(x ,x)))
(define hygienic
  (let-syntax ((with-tmp (syntax-rules ()
                          ((_ expr) (let ((tmp 10)) (+ tmp expr))))))
    (let ((tmp 99)) (with-tmp tmp))))
"""
        results = []
        for reader in (read.SourceReader, read.SyntaxSourceReader):
            session = module.Session(qualname="provenance_execution_fixture")
            with patch.object(module, "SourceReader", reader):
                session.run(text, filename="<provenance-execution>")
            env = session.env
            self.assertEqual(env["answer"], 43)
            self.assertEqual(env["hygienic"], 109)
            self.assertEqual(env[names.munge("from-case")], string_to_symbol("correct"))
            self.assertIs(env["quoted"].car, string_to_symbol("x"))
            self.assertIs(env["quoted"].cdr.car, env["quoted"].car)
            self.assertIs(env["circular"].cdr, env["circular"])
            self.assertIs(env["circular"].car, env["quoted"].car)
            self.assertIs(env["quasi"].car, env["quoted"].car)
            self.assertEqual(env["quasi"].cdr.car, 7)
            results.append(env["answer"])
        self.assertEqual(results, [43, 43])


if __name__ == "__main__":
    unittest.main(verbosity=2)
