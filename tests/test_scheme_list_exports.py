"""The adopted `(scheme list)` facade must mirror the canonical SRFI-1 API."""

import unittest

from ocotillo import libraries
from ocotillo.lang.read import read_source
from ocotillo.runtime import eval_runtime
from ocotillo.runtime.symbols import string_to_symbol


# Final SRFI-1 procedure index, including the two primitive side effects.
SRFI1_EXPORTS = frozenset(
    """
    cons list xcons cons* make-list list-tabulate list-copy circular-list iota
    pair? null? proper-list? circular-list? dotted-list? not-pair? null-list? list=
    car cdr caar cadr cdar cddr caaar caadr cadar caddr cdaar cdadr cddar cdddr
    caaaar caaadr caadar caaddr cadaar cadadr caddar cadddr cdaaar cdaadr cdadar
    cdaddr cddaar cddadr cdddar cddddr list-ref first second third fourth fifth
    sixth seventh eighth ninth tenth car+cdr take drop take-right drop-right take!
    drop-right! split-at split-at! last last-pair length length+ append concatenate
    reverse append! concatenate! reverse! append-reverse append-reverse! zip unzip1
    unzip2 unzip3 unzip4 unzip5 count fold unfold pair-fold reduce fold-right
    unfold-right pair-fold-right reduce-right append-map append-map! pair-for-each
    filter-map map-in-order map for-each map! filter partition remove filter!
    partition! remove! member memq memv find find-tail any every list-index
    take-while drop-while take-while! span break span! break! delete
    delete-duplicates delete! delete-duplicates! assoc assq assv alist-cons
    alist-copy alist-delete alist-delete! lset<= lset= lset-adjoin lset-union
    lset-union! lset-intersection lset-intersection! lset-difference
    lset-difference! lset-xor lset-xor! lset-diff+intersection
    lset-diff+intersection! set-car! set-cdr!
    """.split()
)


class SchemeListExportsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srfi1 = libraries.load(("srfi", 1))
        cls.scheme_list = libraries.load(("scheme", "list"))

    def test_facade_export_inventory_matches_srfi1_exactly(self):
        self.assertEqual(set(self.srfi1.__scheme_exports__), SRFI1_EXPORTS)
        self.assertEqual(set(self.scheme_list.__scheme_exports__), SRFI1_EXPORTS)
        self.assertEqual(len(SRFI1_EXPORTS), 149)

    def test_shared_exports_are_the_same_bindings(self):
        for name in set(self.srfi1.__scheme_exports__) & set(
            self.scheme_list.__scheme_exports__
        ):
            with self.subTest(name=name):
                self.assertIs(
                    self.srfi1.__scheme_exports__[name],
                    self.scheme_list.__scheme_exports__[name],
                )

    def test_base_procedures_are_shared_but_base_only_names_are_not_exported(self):
        base = libraries.load(("scheme", "base"))
        for name in (
            "cons",
            "list",
            "car",
            "cdr",
            "map",
            "member",
            "assoc",
            "set-car!",
            "set-cdr!",
        ):
            with self.subTest(name=name):
                self.assertIs(
                    base.__scheme_exports__[name],
                    self.scheme_list.__scheme_exports__[name],
                )
        for name in (
            "make-vector",
            "vector",
            "string-append",
            "display",
            "+",
            "call/cc",
            "list-tail",
            "list-set!",
            "list?",
        ):
            with self.subTest(name=name):
                self.assertNotIn(name, self.scheme_list.__scheme_exports__)

    def test_pair_mutators_resolve_from_isolated_only_imports(self):
        base = libraries.load(("scheme", "base")).__scheme_exports__
        for library in ("(srfi 1)", "(scheme list)"):
            for name, selector in (("set-car!", "car"), ("set-cdr!", "cdr")):
                with self.subTest(library=library, name=name):
                    (spec,) = read_source(f"(only {library} {name})")
                    # Unlike the shared Scheme suite, this environment has no
                    # implicit base import (not even cons or the other mutator).
                    env = eval_runtime.environment(spec)
                    procedure = eval_runtime.eval(string_to_symbol(name), env)
                    self.assertIs(procedure, base[name])
                    for absent in ("cons", "set-cdr!" if name == "set-car!" else "set-car!"):
                        with self.assertRaises(NameError):
                            eval_runtime.eval(string_to_symbol(absent), env)
                    pair = base["cons"]("before", "tail")
                    procedure(pair, "after")
                    self.assertEqual(base[selector](pair), "after")

    def test_isolated_list_imports_exclude_base_only_list_procedures(self):
        for library in ("(srfi 1)", "(scheme list)"):
            (spec,) = read_source(library)
            env = eval_runtime.environment(spec)
            for name in ("list-tail", "list-set!", "list?"):
                with self.subTest(library=library, name=name):
                    with self.assertRaises(NameError):
                        eval_runtime.eval(string_to_symbol(name), env)
            self.assertIs(
                eval_runtime.eval(string_to_symbol("drop"), env),
                self.srfi1.__scheme_exports__["drop"],
            )

    def test_base_retains_list_tail_and_list_set(self):
        base = libraries.load(("scheme", "base")).__scheme_exports__
        pair = base["list"](1, 2, 3)
        tail = base["list-tail"](pair, 1)
        self.assertIs(tail, base["cdr"](pair))
        base["list-set!"](pair, 1, 42)
        self.assertEqual(base["car"](tail), 42)


if __name__ == "__main__":
    unittest.main()
