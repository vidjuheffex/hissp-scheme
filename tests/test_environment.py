"""Regression tests for the environments `(scheme eval)` makes."""

import gc
import unittest
import weakref

from ocotillo.runtime import eval_runtime
from ocotillo.runtime.symbols import string_to_symbol

from scheme_pairs import scheme_list  # Importing `ocotillo` is what finds it.


def _datum(item):
    if isinstance(item, tuple):
        return scheme_list(*map(_datum, item))
    return string_to_symbol(item) if isinstance(item, str) else item


class EnvironmentTests(unittest.TestCase):
    def test_environment_lasts_as_long_as_its_procedures(self):
        env = eval_runtime.environment(_datum(("scheme", "base")))
        released = weakref.ref(env)
        # The macro's template reads `offset` from the environment it was defined in.
        eval_runtime.eval(_datum(("define", "offset", 1)), env)
        eval_runtime.eval(
            _datum(
                ("define-syntax", "add-offset",
                 ("syntax-rules", (), (("_", "x"), ("list", "x", "offset"))))
            ),
            env,
        )
        procedure = eval_runtime.eval(_datum(("lambda", ("offset",), ("add-offset", "offset"))), env)
        del env
        gc.collect()
        self.assertIsNotNone(released())
        self.assertEqual(str(procedure(4)), "(4 1)")
        del procedure
        gc.collect()
        self.assertIsNone(released())

    def test_empty_environment_binds_only_what_imports_libraries(self):
        env = eval_runtime.environment()
        variables = {name for name in env.bindings if not name.startswith("_")}
        self.assertEqual(variables, set())
        # `#t` and `#f` are data. Everything else is unbound, syntax included.
        self.assertIs(eval_runtime.eval(True, env), True)
        for name in ("car", "if", "define", "quote", "else", "lambda"):
            with self.subTest(name=name), self.assertRaises(NameError):
                eval_runtime.eval(_datum(name), env)
        eval_runtime.eval(_datum(("import", ("only", ("scheme", "base"), "+"))), env)
        self.assertEqual(eval_runtime.eval(_datum(("+", 1, 2)), env), 3)
        self.assertEqual(vars(env.bindings["_macro_"]), {})
