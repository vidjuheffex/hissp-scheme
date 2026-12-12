"""Verify compiler binding and expansion semantics with inert fixture values.

The fixtures prohibit evaluation and dynamic import discovery while using
the compiler's real scope and import machinery.
"""

from __future__ import annotations

import sys
import unittest
from contextlib import ExitStack
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

from ocotillo import libraries, names
from ocotillo.lang import derived, expand, ir, module
from ocotillo.lang.read import SourceReader
from ocotillo.lang.syntax import MISSING, ModuleEnv, lookup, same_binding
from ocotillo.runtime.symbols import string_to_symbol


BASE = ("scheme", "base")
MACROS = ("probe", "macros")
DOT = "ocotillo.lang.dot_syntax"
PYTHON = "probe_python"

MACRO_LIBRARY = """
(define-library (probe macros)
  (export with-value with-temp uses-helper helper tag matches-tag)
  (import (scheme base))
  (begin
    (define (helper n) (+ n 1))
    (define tag 42)
    (define-syntax with-value
      (syntax-rules ()
        ((_ name value body) (let ((name value)) body))))
    (define-syntax with-temp
      (syntax-rules ()
        ((_ expression) (let ((tmp 10)) (+ tmp expression)))))
    (define-syntax uses-helper
      (syntax-rules ()
        ((_ x) (helper x))))
    (define-syntax matches-tag
      (syntax-rules (tag)
        ((_ tag) 1)
        ((_ other) 2)))))
"""


class UnsupportedExpansion(Exception):
    """A construct needs execution or information outside the fixture."""


def blocked(*args, **kwargs):
    raise UnsupportedExpansion("runtime execution or dynamic discovery is disabled")


def fixture_module(name, *, values=(), syntax=None):
    result = ModuleType(name)
    result.__scheme_exports__ = {name: object() for name in values}
    syntax = syntax or {}
    result.__scheme_macros__ = {name: names.munge(name) for name in syntax}
    result._macro_ = SimpleNamespace(
        **{names.munge(name): binding for name, binding in syntax.items()}
    )
    return result


class Declarations:
    """Stage the compiler's own declaration IR with opaque runtime values.

    All import targets are controlled in-memory fixture modules. The compiler
    still performs import-set transformations, installs macro bindings,
    records variable origins, and constructs its ordinary lexical frames.
    """

    def __init__(self):
        base = fixture_module("probe_scheme_base", values=("+", "list", "display", "error"),
                              syntax={name: binding for name, binding in expand.CORE.items()
                                      if type(binding) is expand.Special})
        dots = fixture_module(DOT, syntax={"dot-syntax": expand.DOT_SYNTAX})
        python = ModuleType(PYTHON)
        python.__all__ = ["add_one"]
        python.add_one = object()
        self.providers = {BASE: base, DOT: dots, PYTHON: python}
        self.original_import_tables = module._import_tables
        self.staged_macros = 0
        self.opaque_values = 0

    def __enter__(self):
        self.stack = ExitStack()
        # Narrow test seams, not proposed production monkeypatches.
        for owner, attribute in (
            (libraries, "load"),
            (module.Session, "_run"),
            (module.Session, "_value"),
            (module.Session, "run"),
            (module, "_execute"),
            (expand, "define_transformer"),
            (expand.Transformer, "_transcribe"),
            (derived, "cond_expand_body"),
        ):
            self.stack.enter_context(patch.object(owner, attribute, blocked))
        self.stack.enter_context(patch.object(module, "_import_tables", self.tables))
        # _application normally examines already-loaded Python objects to
        # optimize calls; a module's dynamic attribute hook could execute code.
        # The fixture declines all such runtime-value probes.
        self.stack.enter_context(patch.object(expand, "_python_value", return_value=MISSING))
        return self

    def __exit__(self, *exc):
        self.stack.close()

    def tables(self, spec, only=None, module=None):
        if module is not None or spec not in self.providers:
            raise UnsupportedExpansion(f"not a fixture import: {spec!r}")
        # This takes the existing compiler's import table path with an
        # already-supplied module, so it does not import a file.
        return self.original_import_tables(spec, only, self.providers[spec])

    def stage(self, node, env):
        kind = type(node)
        if kind is ir.Import:
            module.install_import(env.globals, *node.specs)
        elif kind is ir.Define:
            # Values are opaque and never evaluated, even if the RHS is a call.
            env.globals[node.name] = object()
            self.opaque_values += 1
        elif kind is ir.DefineSyntax:
            if node.rules is not None:
                expand.define_syntax(env.globals, node.name, node.rules,
                                     node.identifier, node.parameter)
                self.staged_macros += 1
            else:
                # Preserve its identity as syntax, but never invoke its body.
                macro = expand.Transformer(names.demunge(node.name), env, None)
                env.macros[node.name] = (
                    expand.SyntaxParameter(macro.name, macro) if node.parameter else macro
                )
        elif kind is ir.Exports:
            module.install_library_exports(env.globals, node.specs, node.assigned)
        # Expressions are only expanded. The Python emitter is never invoked.

    def analyze(self, source, target=None):
        target = target if target is not None else ModuleType("probe_consumer")
        env = ModuleEnv.of(vars(target))
        reader = SourceReader(source, "<binding-fixture>")
        forms = list(reader)
        env.upcoming = expand.written_definitions(forms, {})
        expander = expand.Expander(env, filename="<binding-fixture>", positions=reader.positions)
        result = []
        for form in forms:
            for node in expander.toplevel(form):
                result.append(node)
                self.stage(node, env)
        return env, result

    def load_macro_library(self):
        library = ModuleType("probe_macros")
        self.providers[MACROS] = library
        env, _ = self.analyze(MACRO_LIBRARY, library)
        return env


class CompilerAnalysisTests(unittest.TestCase):
    def test_shared_lexical_resolution(self):
        with Declarations() as driver:
            env, nodes = driver.analyze("""
                (import (scheme base))
                (define x 10)
                (let ((x 20) (y x)) (+ x y))
                (let* ((x 20) (y x)) (+ x y))
            """)
        simultaneous, sequential = nodes[-2:]
        self.assertIsInstance(simultaneous.values[1], ir.GlobalRef)
        self.assertEqual(simultaneous.values[1].name, "x")
        self.assertIs(simultaneous.body.arguments[0].variable, simultaneous.variables[0])
        self.assertIs(simultaneous.body.arguments[1].variable, simultaneous.variables[1])
        inner = sequential.body
        self.assertIs(inner.values[0].variable, sequential.variables[0])
        self.assertIs(inner.body.arguments[0].variable, sequential.variables[0])
        self.assertIs(inner.body.arguments[1].variable, inner.variables[0])
        self.assertIn("x", env.globals)

    def test_internal_definition_and_letrec_use_real_binding_objects(self):
        with Declarations() as driver:
            _, nodes = driver.analyze("""
                (import (scheme base))
                (define (outer n)
                  (define (a) (b))
                  (define (b) n)
                  (a))
                (letrec ((recur (lambda (x) (recur x)))) (recur 0))
            """)
        outer = nodes[-2].value
        body = outer.body
        a, b = body.variables
        self.assertIs(body.items[0][1].body.function.variable, b)
        self.assertIs(body.items[1][1].body.variable, outer.parameters[0])
        self.assertIs(body.items[-1][1].function.variable, a)
        recursive = nodes[-1]
        variable = recursive.variables[0]
        self.assertIs(recursive.items[0][1].body.function.variable, variable)
        self.assertIs(recursive.items[-1][1].function.variable, variable)

    def test_user_macro_introduces_a_binding_without_a_second_scope_engine(self):
        with Declarations() as driver:
            driver.load_macro_library()
            _, nodes = driver.analyze("""
                (import (scheme base) (probe macros))
                (define x 100)
                (with-value x 42 (+ x 1))
            """)
            self.assertEqual(driver.staged_macros, 4)
        result = nodes[-1]
        self.assertIsInstance(result, ir.Let)
        self.assertEqual(result.values[0].value, 42)
        self.assertIs(result.body.arguments[0].variable, result.variables[0])

    def test_hygiene_and_definition_environment_across_libraries(self):
        with Declarations() as driver:
            driver.load_macro_library()
            _, nodes = driver.analyze("""
                (import (scheme base) (probe macros))
                (let ((tmp 99)) (with-temp tmp))
                (let ((helper 99)) (uses-helper 3))
            """)
        outer, other = nodes[-2:]
        inner = outer.body
        self.assertIsInstance(inner, ir.Let)
        self.assertIsNot(inner.variables[0], outer.variables[0])
        self.assertIs(inner.body.arguments[0].variable, inner.variables[0])
        self.assertIs(inner.body.arguments[1].variable, outer.variables[0])
        helper = other.body.function
        self.assertIsInstance(helper, ir.GlobalRef)
        self.assertEqual(helper.module, "probe_macros")
        self.assertEqual(helper.name, "helper")

    def test_import_transforms_and_literal_identity_are_the_real_compilers(self):
        with Declarations() as driver:
            home = driver.load_macro_library()
            env, nodes = driver.analyze("""
                (import (scheme base)
                        (prefix (rename (only (probe macros) tag matches-tag)
                                        (tag label))
                                p:))
                (p:matches-tag p:label)
                (let ((p:label 0)) (p:matches-tag p:label))
            """)
            self.assertTrue(same_binding(string_to_symbol("p:label"), env,
                                         string_to_symbol("tag"), home))
        self.assertEqual(nodes[-2].value, 1)
        self.assertEqual(nodes[-1].body.value, 2)

    def test_imported_python_values_and_dot_access_need_no_actual_python_values(self):
        with Declarations() as driver:
            env, nodes = driver.analyze("""
                (import (scheme base)
                        ocotillo.lang.dot_syntax
                        (prefix (only probe_python add-one) py-))
                (define callback py-add-one)
                (py-add-one 1)
                (probe_python..add_one 2)
                (.upper "hello")
            """)
            origin, internal = env.origins[names.munge("py-add-one")]
            self.assertIs(origin, driver.providers[PYTHON])
            self.assertEqual(names.demunge(internal), "add-one")
        self.assertIsInstance(nodes[-4].value, ir.GlobalRef)
        self.assertIsInstance(nodes[-3].function, ir.GlobalRef)
        dotted = nodes[-2].function
        self.assertIsInstance(dotted, ir.PyRef)
        self.assertEqual((dotted.module, dotted.attributes), (PYTHON, ("add_one",)))
        self.assertIsInstance(nodes[-1], ir.MethodCall)
        self.assertEqual(nodes[-1].method, "upper")

    def test_declarative_local_macro_does_not_need_an_evaluator(self):
        with Declarations() as driver:
            _, nodes = driver.analyze("""
                (import (scheme base))
                (let-syntax ((bind (syntax-rules ()
                                     ((_ v body) (let ((v 42)) body)))))
                  (bind x x))
            """)
        result = nodes[-1]
        self.assertIs(result.body.variable, result.variables[0])

    def test_procedural_macro_is_opaque_not_an_ordinary_function(self):
        with Declarations() as driver:
            target = ModuleType("probe_procedural")
            env, _ = driver.analyze("""
                (import (scheme base))
                (define-syntax arbitrary
                  (lambda (form) (error "must never execute")))
            """, target)
            binding = lookup(string_to_symbol("arbitrary"), env)
            self.assertIsInstance(binding, expand.Transformer)
            with self.assertRaises(UnsupportedExpansion):
                driver.analyze("(arbitrary 1)", target)

    def test_local_procedural_macro_requires_evaluation(self):
        with Declarations() as driver:
            with self.assertRaisesRegex(SyntaxError, "can't be evaluated here"):
                driver.analyze("""
                    (import (scheme base))
                    (let-syntax ((arbitrary (lambda (form) form)))
                      (arbitrary 1))
                """)

    def test_unknown_import_and_dynamic_feature_discovery_stop_analysis(self):
        with Declarations() as driver:
            with self.assertRaises(UnsupportedExpansion):
                driver.analyze("(import unknown_python)")
            with self.assertRaises(UnsupportedExpansion):
                driver.analyze("""
                    (define-library (probe feature)
                      (cond-expand ((library (unknown lib)) (begin))))
                """)

    def test_default_reader_preserves_interned_symbols_and_form_positions(self):
        # The reader records a form's opening parenthesis, not an individual
        # Symbol occurrence. Macro-generated pairs don't have positions.
        reader = SourceReader("(let ((x 42)) x)", "<binding-fixture>")
        form = next(reader)
        binder = form.cdr.car.car.car
        reference = form.cdr.cdr.car
        self.assertIs(binder, reference)
        self.assertIsNone(reader.location(binder))
        self.assertIsNone(reader.location(reference))
        self.assertEqual(reader.location(form), (1, 1))
        with Declarations() as driver:
            driver.load_macro_library()
            _, nodes = driver.analyze("""
                (import (scheme base) (probe macros))
                (with-value x 42 x)
            """)
        result = nodes[-1]
        self.assertIs(result.body.variable, result.variables[0])
        self.assertIsNone(result.body.pos)


if __name__ == "__main__":
    unittest.main(verbosity=2)
