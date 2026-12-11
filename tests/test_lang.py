"""Tests of the reader, the expander's hygiene, and the compiled Python."""

import sys
import traceback
import types
import unittest
import warnings
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from ocotillo.lang.module import Session, transpile_scheme_file
from ocotillo.lang.read import IncompleteInput, SourceReader, read_source
from ocotillo.runtime.printer import write_string


def evaluate(source, *, base=True):
    """The written form of `result` after running `source` in a fresh module."""
    session = Session({"__name__": "test_lang_module"})
    if base:
        session.run("(import (scheme base))")
    session.run(source)
    return write_string(session.env["result"])


class ReaderTests(unittest.TestCase):
    def test_reads_one_datum_per_step(self):
        data = read_source("(a . b) #(1 \"x\") #u8(1 2) 'c #\\space 1/2 #t")
        self.assertEqual(
            [write_string(datum) for datum in data],
            ["(a . b)", '#(1 "x")', "#u8(1 2)", "(quote c)", "#\\space", "1/2", "#t"],
        )

    def test_interop_spellings_are_symbols(self):
        data = read_source("(math..sqrt 2) (.upper s) point.x")
        self.assertEqual(
            [write_string(datum) for datum in data],
            ["(math..sqrt 2)", "(.upper s)", "point.x"],
        )

    def test_comments_and_labels(self):
        (datum,) = read_source("#| block #| nested |# |# (1 #;(skipped) 2 ; line\n 3)")
        self.assertEqual(write_string(datum), "(1 2 3)")
        (shared,) = read_source("(#0=(a) #0#)")
        self.assertIs(shared.car, shared.cdr.car)

    def test_records_where_each_list_began(self):
        reader = SourceReader("(a)\n  (b (c\n d))", "example.scm")
        first, second = reader
        self.assertEqual(reader.location(first), (1, 1))
        self.assertEqual(reader.location(second), (2, 3))
        self.assertEqual(reader.location(second.cdr.car), (2, 6))

    def test_incomplete_input_and_errors(self):
        with self.assertRaises(IncompleteInput):
            read_source("(a (b)")
        with self.assertRaises(SyntaxError) as raised:
            read_source("(a))", "example.scm")
        self.assertNotIsInstance(raised.exception, IncompleteInput)
        self.assertEqual(raised.exception.lineno, 1)

    def test_fold_case_directive(self):
        data = read_source("Abc #!fold-case Abc #!no-fold-case Abc")
        self.assertEqual([str(datum) for datum in data], ["Abc", "abc", "Abc"])


class HygieneTests(unittest.TestCase):
    def test_template_binding_does_not_capture_an_argument(self):
        self.assertEqual(
            evaluate(
                """
                (define-syntax swap!
                  (syntax-rules () ((_ a b) (let ((tmp a)) (set! a b) (set! b tmp)))))
                (define result
                  (let ((tmp 1) (other 2)) (swap! tmp other) (list tmp other)))
                """
            ),
            "(2 1)",
        )

    def test_template_reference_ignores_a_binding_at_the_use(self):
        self.assertEqual(
            evaluate(
                """
                (define-syntax my-or
                  (syntax-rules () ((_ a b) (let ((t a)) (if t t b)))))
                (define-syntax pair-up (syntax-rules () ((_ a b) (list a b))))
                (define result
                  (let ((t 5) (list vector) (if #f) (let 0))
                    (cons (my-or #f t) (pair-up 1 2))))
                """
            ),
            "(5 1 2)",
        )

    def test_macro_assigns_the_local_variable_of_its_caller(self):
        # A `set!` that a macro expands into is an assignment to the local
        # variable, as one written in its scope is.
        self.assertEqual(
            evaluate(
                """
                (define-syntax bump! (syntax-rules () ((_ v) (set! v (+ v 1)))))
                (define counter 100)
                (define (count-twice)
                  (let ((counter 0))
                    (bump! counter)
                    (bump! counter)
                    (let ((read (lambda () counter)))
                      (bump! counter)
                      (list counter (read)))))
                (define result (list (count-twice) counter))
                """
            ),
            "((3 3) 100)",
        )

    def test_local_macro_assigns_the_variable_where_it_is_defined(self):
        self.assertEqual(
            evaluate(
                """
                (define result
                  (let ((x 1))
                    (let-syntax ((set-x! (syntax-rules () ((_ v) (set! x v)))))
                      (let ((inner (let ((x 10)) (set-x! 2) x)))
                        (list inner x)))))
                """
            ),
            "(10 2)",
        )

    def test_name_passed_as_data_keeps_its_spelling(self):
        # `car` is bound in the module of the template that hands it on.
        self.assertEqual(
            evaluate(
                """
                (define-syntax name-of (syntax-rules () ((_ name) 'name)))
                (define-syntax names
                  (syntax-rules () ((_ extra) (list (name-of car) (name-of extra) '(car . extra)))))
                (define result (names cdr))
                """
            ),
            "(car cdr (car . cdr))",
        )

    def test_auxiliary_keywords_are_matched_by_binding(self):
        self.assertEqual(
            evaluate(
                """
                (define-syntax my-cond
                  (syntax-rules (else)
                    ((_ (else e)) e)
                    ((_ (c e) rest ...) (if c e (my-cond rest ...)))))
                (define-syntax otherwise
                  (syntax-rules () ((_ e) (cond (#f 0) (else e)))))
                (define result
                  (list (my-cond (#f 1) (else 2))
                        (let ((else #f)) (my-cond (#f 1) (else 2) (#t 3)))
                        (let ((else #f)) (otherwise 4))
                        (let ((=> #f)) (cond (1 => 5)))))
                """
            ),
            "(2 3 4 5)",
        )

    def test_macro_defining_macros_and_nested_ellipses(self):
        self.assertEqual(
            evaluate(
                """
                (define-syntax define-getter
                  (syntax-rules ()
                    ((_ name value)
                     (define-syntax name (syntax-rules () ((_) value))))))
                (define-getter seven 7)
                (define-syntax flatten
                  (syntax-rules () ((_ (a b ...) ...) '(a ... (b ...) ...))))
                (define-syntax be-like-begin
                  (syntax-rules ()
                    ((_ name)
                     (define-syntax name
                       (syntax-rules () ((_ expr (... ...)) (begin expr (... ...))))))))
                (be-like-begin sequence)
                (define result (list (seven) (flatten (1 2 3) (4) (5 6)) (sequence 1 2 3)))
                """
            ),
            "(7 (1 4 5 (2 3) () (6)) 3)",
        )

    def test_top_level_definitions_of_a_template_are_its_own(self):
        self.assertEqual(
            evaluate(
                """
                (define helper 'mine)
                (define-syntax define-counter
                  (syntax-rules ()
                    ((_ next)
                     (begin
                       (define (next) (set! count (+ count 1)) (helper count))
                       (define (helper n) (* n 10))
                       (define count 0)))))
                (define-counter next-a)
                (define-counter next-b)
                (next-a)
                (define result (list (next-a) (next-b) helper))
                """
            ),
            "(20 10 mine)",
        )

    def test_local_syntax_scope(self):
        self.assertEqual(
            evaluate(
                """
                (define result
                  (let ((x 'outer))
                    (let-syntax ((m (syntax-rules () ((_) x))))
                      (let ((x 'inner))
                        (define-syntax n (syntax-rules () ((_) x)))
                        (list (m) (n)
                              (letrec-syntax
                                  ((even? (syntax-rules ()
                                            ((_) #t) ((_ a rest ...) (odd? rest ...))))
                                   (odd? (syntax-rules ()
                                           ((_) #f) ((_ a rest ...) (even? rest ...)))))
                                (even? 1 2 3)))))))
                """
            ),
            "(outer inner #f)",
        )

    def test_er_macro_transformer(self):
        self.assertEqual(
            evaluate(
                """
                (import (only ocotillo.lang.core er-macro-transformer))
                (define-syntax my-unless
                  (er-macro-transformer
                    (lambda (form rename compare)
                      (list (rename 'if) (cadr form) #f (cons (rename 'begin) (cddr form))))))
                (define-syntax is-else?
                  (er-macro-transformer
                    (lambda (form rename compare) (compare (cadr form) (rename 'else)))))
                (define result
                  (let ((if list) (begin list))
                    (list (my-unless #f 1 2) (is-else? else) (is-else? other)
                          (let ((else 1)) (is-else? else)))))
                """
            ),
            "(2 #t #f #f)",
        )

    def test_definition_shadows_a_macro(self):
        self.assertEqual(
            evaluate(
                """
                (define before (when #t 1))
                (define (when x) (list 'my-when x))
                (define result
                  (list before (when 2) ((lambda (unless) (unless 3)) list)
                        (let ((if (lambda (a b c) 'my-if))) (if 1 2 3))))
                """
            ),
            "(1 (my-when 2) (3) my-if)",
        )

    def test_syntax_keyword_is_not_a_variable(self):
        with self.assertRaisesRegex(SyntaxError, "syntax keyword used as a variable"):
            evaluate("(define result (list if))")
        with self.assertRaisesRegex(SyntaxError, "no syntax-rules pattern matched for two"):
            evaluate(
                "(define-syntax two (syntax-rules () ((_ a b) 2)))\n(define result (two 1))"
            )

    def test_empty_case_clause_fails_before_python_compilation(self):
        session = Session({"__name__": "test_lang_module"})
        session.run("(import (scheme base))")
        with warnings.catch_warnings(record=True) as emitted:
            warnings.simplefilter("always", SyntaxWarning)
            with patch("ocotillo.lang.module._code") as compile_python:
                with self.assertRaisesRegex(SyntaxError, "a case clause needs an expression"):
                    list(session.units("(define result (case 1 ((1))))"))
            compile_python.assert_not_called()
        self.assertFalse(
            [warning for warning in emitted if issubclass(warning.category, SyntaxWarning)]
        )

    def test_malformed_identifier_syntax_fails_before_python_compilation(self):
        session = Session({"__name__": "test_lang_module"})
        session.run("(import (scheme base) (srfi 211 identifier-syntax))")
        with warnings.catch_warnings(record=True) as emitted:
            warnings.simplefilter("always", SyntaxWarning)
            with patch("ocotillo.lang.module._code") as compile_python:
                with self.assertRaisesRegex(SyntaxError, "identifier-syntax requires"):
                    list(
                        session.units(
                            "(define-syntax k "
                            "(identifier-syntax (5 1) ((set! id v) v)))"
                        )
                    )
            compile_python.assert_not_called()
        self.assertFalse(
            [warning for warning in emitted if issubclass(warning.category, SyntaxWarning)]
        )

    def test_calling_a_literal_does_not_emit_a_syntax_warning(self):
        session = Session({"__name__": "test_lang_module"})
        with warnings.catch_warnings(record=True) as emitted:
            warnings.simplefilter("always", SyntaxWarning)
            session.run("(import (scheme base))")
            with self.assertRaises(TypeError):
                session.run("(define result (1 2))")
        self.assertFalse(
            [warning for warning in emitted if issubclass(warning.category, SyntaxWarning)]
        )

    def test_errors_carry_the_source_position(self):
        session = Session({"__name__": "test_lang_module"}, filename="example.scm")
        with self.assertRaises(SyntaxError) as raised:
            session.run("(import (scheme base))\n(define (f x)\n  (let ((y)) y))\n")
        self.assertEqual(raised.exception.filename, "example.scm")
        self.assertEqual(raised.exception.lineno, 3)

    def test_a_form_keeps_its_position_through_a_transformer_in_a_template(self):
        # `guard` has a transformer procedure, and here a template wrote its
        # keyword, so the procedure gets the form with its symbols sealed.
        session = Session({"__name__": "test_lang_module"}, filename="example.scm")
        with self.assertRaises(SyntaxError) as raised:
            session.run(
                "(import (scheme base))\n"
                "(define-syntax try\n"
                "  (syntax-rules () ((_ body) (guard (e (#t #f)) body))))\n"
                "(define (f x)\n"
                "  (try\n"
                "    (list 1\n"
                "      (let ((y)) y))))\n"
            )
        self.assertEqual(raised.exception.lineno, 7)

    def test_a_form_keeps_its_position_beside_a_circular_literal(self):
        # The form that `guard`'s procedure gets has a cycle in it, directly
        # and from a template, and a part that the template has twice.
        for use in ("(guard (e (#t #f))", "(try", "(try-twice"):
            session = Session({"__name__": "test_lang_module"}, filename="example.scm")
            with self.subTest(use=use), self.assertRaises(SyntaxError) as raised:
                session.run(
                    "(import (scheme base))\n"
                    "(define-syntax try\n"
                    "  (syntax-rules () ((_ body ...) (guard (e (#t #f)) body ...))))\n"
                    "(define-syntax try-twice\n"
                    "  (syntax-rules () ((_ body ...) (guard (e (#t #f)) body ... body ...))))\n"
                    "(define (f x)\n"
                    f"  {use}\n"
                    "    (car '#0=(a . #0#))\n"
                    "    (list 1\n"
                    "      (let ((y)) y))))\n"
                )
            self.assertEqual(raised.exception.lineno, 10)


class CircularProgramTests(unittest.TestCase):
    """A cycle in a program's text outside a literal is a syntax error (R7RS 2.4).

    The forms here are a module's own, which the compiler reads before it
    expands them. `tests/test_literals.scm` has the forms that `eval` is given.
    """

    def _error(self, text):
        session = Session({"__name__": "test_lang_circular"}, filename="circular.scm")
        with self.assertRaises(SyntaxError) as raised:
            session.run("(import (scheme base))\n" + text)
        return raised.exception.msg

    def test_a_begin_that_is_one_of_its_own_forms(self):
        self.assertEqual(
            self._error("#0=(begin (define x 1) #0#)"),
            "#0=(begin (define x 1) #0#) is a part of itself, "
            "and only a literal can be circular",
        )

    def test_a_begin_whose_forms_are_a_circular_list(self):
        self.assertEqual(
            self._error("(begin . #0=((define x 1) . #0#))"),
            "begin can't be a circular list",
        )

    def test_a_library_with_such_a_begin(self):
        self.assertEqual(
            self._error(
                "(define-library (circular one) (import (scheme base))\n"
                "  #0=(begin (define x 1) #0#))"
            ),
            "#0=(begin (define x 1) #0#) is a part of itself, "
            "and only a literal can be circular",
        )

    def test_a_library_whose_declarations_are_a_circular_list(self):
        self.assertEqual(
            self._error("(define-library (circular two) . #0=((begin (define x 1)) . #0#))"),
            "define-library can't be a circular list",
        )

    def test_a_circular_literal_in_a_module(self):
        env = {"__name__": "test_lang_circular"}
        Session(env, filename="circular.scm").run(
            "(import (scheme base))\n"
            "(begin (define ring '#0=(a b . #0#)))\n"
            "(define third (car (cddr ring)))\n"
        )
        self.assertEqual(str(env["third"]), "a")

    def test_a_begin_that_is_written_once_and_is_two_forms(self):
        # It's in the program twice and isn't a part of itself.
        env = {"__name__": "test_lang_circular"}
        Session(env, filename="circular.scm").run(
            "(import (scheme base))\n"
            "(define n 0)\n"
            "(begin #0=(begin (set! n (+ n 1)) (define x n)) (define (get) x) #0#)\n"
            "(define got (get))\n"
        )
        self.assertEqual(env["got"], 2)

    def test_the_libraries_a_file_names_when_a_declaration_is_there_twice(self):
        from ocotillo.lang.module import entry_libraries

        with TemporaryDirectory() as directory:
            path = Path(directory) / "twice.sld"
            path.write_text(
                "(define-library (circular five)"
                " #0=(cond-expand (else (import (scheme base)))) #0#)"
            )
            self.assertEqual(
                list(entry_libraries(path)),
                [
                    (("circular", "five"), True),
                    (("scheme", "base"), False),
                    (("scheme", "base"), False),
                ],
            )

    def test_the_libraries_a_file_names_when_its_declarations_have_a_cycle(self):
        from ocotillo.lang.module import entry_libraries

        with TemporaryDirectory() as directory:
            for text in (
                "(define-library (circular three) #0=(cond-expand (else #0#)))",
                "(define-library (circular four) . #0=((import (scheme base)) . #0#))",
                "(import . #0=((scheme base) . #0#))",
            ):
                path = Path(directory) / "circular.sld"
                path.write_text(text)
                with self.subTest(text=text), self.assertRaises(SyntaxError):
                    list(entry_libraries(path))


class ModuleTests(unittest.TestCase):
    LIBRARY = """
    (define-library (test-lang cached)
      (export tally define-tallier unless-zero (rename internal-name external-name))
      (import (scheme base))
      (begin
        (define calls 0)
        (define (note!) (set! calls (+ calls 1)) calls)
        (define internal-name 'internal)
        (define-syntax tally (syntax-rules () ((_ e) (begin (note!) (list calls e)))))
        (define-syntax unless-zero
          (syntax-rules (else)
            ((_ n (else e)) (if (= n 0) e 'non-zero))
            ((_ n e) (if (= n 0) 'zero e))))
        (define-syntax define-tallier
          (syntax-rules ()
            ((_ name) (define-syntax name (syntax-rules () ((_ e) (tally e)))))))))
    """

    USER = """
    (import (only (scheme base) define list quote let else) (test-lang cached))
    (define-tallier tallied)
    (define (note!) 'mine)
    (define calls 'mine)
    (define result
      (list (tally 'a) (tallied 'b) (unless-zero 0 (else 'other)) (unless-zero 1 2)
            (let ((else 0)) (unless-zero 0 (else 3)))
            external-name (note!) calls))
    """

    def test_declaration_module_uses_the_callers_scope(self):
        macros = types.ModuleType("owner_macros")
        Session(vars(macros)).run("""
            (define-library (owner macros)
              (export define-owner)
              (import (scheme base) (scheme cxr) (srfi 211 explicit-renaming)
                      (only ocotillo.lang.core declaration-module))
              (begin
                (define-syntax define-owner
                  (er-macro-transformer
                    (lambda (form rename compare)
                      (list (rename 'define) (cadr form) (declaration-module)))))))
        """)
        with patch.dict(sys.modules, owner_macros=macros):
            imports = "(import (scheme base) (owner macros))"
            for _ in range(2):
                for suffix in ("one", "two"):
                    owner = f"owner_{suffix}"
                    session = Session({"__name__": owner})
                    session.run(f"""
                        (define-library (owner {suffix})
                          (export count) {imports} (begin (define-owner count)))
                    """)
                    self.assertEqual(session.env["count"], owner)
                program = Session({"__name__": "__main__"})
                program.run(imports + """
                    (begin (define-owner count))
                    (define (local) (define-owner count) count)
                    (define result (list count (local) (let () (define-owner count) count)))
                """)
                self.assertEqual(write_string(program.env["result"]), '("__main__" #f #f)')

    def test_macros_survive_the_build_cache(self):
        with TemporaryDirectory() as directory:
            source = Path(directory) / "test_lang_cached.sld"
            source.write_text(self.LIBRARY, "utf8")
            sys.path.insert(0, directory)
            try:
                python = transpile_scheme_file(source, output_dir=directory).read_text("utf8")
                expected = "((1 a) (2 b) other 2 zero internal mine mine)"
                # Once with the module the compiler made, once with one made
                # from the Python it wrote.
                for fresh in (False, True):
                    if fresh:
                        module = types.ModuleType("test_lang_cached")
                        module.__file__ = str(source.with_suffix(".py"))
                        exec(compile(python, module.__file__, "exec"), module.__dict__)
                    else:
                        module = types.ModuleType("test_lang_cached")
                        session = Session(module.__dict__, filename=str(source))
                        session.run(self.LIBRARY)
                    sys.modules["test_lang_cached"] = module
                    try:
                        with self.subTest(fresh=fresh):
                            self.assertEqual(evaluate(self.USER, base=False), expected)
                    finally:
                        del sys.modules["test_lang_cached"]
            finally:
                sys.path.remove(directory)

    def test_each_iteration_has_fresh_bindings(self):
        self.assertEqual(
            evaluate(
                """
                (define (collect)
                  (do ((i 0 (+ i 1))
                       (thunks '() (cons (lambda () i) thunks)))
                      ((= i 3) (map (lambda (thunk) (thunk)) thunks))))
                (define (collect-named)
                  (let loop ((i 0) (thunks '()))
                    (if (= i 3)
                        (map (lambda (thunk) (thunk)) thunks)
                        (loop (+ i 1) (cons (lambda () i) thunks)))))
                (define result (list (collect) (collect-named)))
                """
            ),
            "((2 1 0) (2 1 0))",
        )

    def test_tail_calls_do_not_grow_the_stack(self):
        self.assertEqual(
            evaluate(
                """
                (define (even? n) (if (= n 0) #t (odd? (- n 1))))
                (define (odd? n) (if (= n 0) #f (even? (- n 1))))
                (define (count n acc) (cond ((= n 0) acc) (else (count (- n 1) (+ acc 1)))))
                (define (apply-k n k) (if (= n 0) (k 'done) (apply-k (- n 1) (lambda (v) (k v)))))
                (define result
                  (list (even? 100000) (count 100000 0) (apply-k 100000 (lambda (v) v))
                        (let loop ((i 0)) (if (< i 100000) (loop (+ i 1)) i))))
                """
            ),
            "(#t 100000 done 100000)",
        )

    def test_internal_definitions(self):
        self.assertEqual(
            evaluate(
                """
                (define (f x)
                  (define-syntax double (syntax-rules () ((_ e) (* 2 e))))
                  (define (even? n) (if (= n 0) #t (odd? (- n 1))))
                  (define (odd? n) (if (= n 0) #f (even? (- n 1))))
                  (begin (define y (double x)))
                  (define-values (q r) (floor/ y 7))
                  (list (even? y) q r))
                (define result (f 25))
                """
            ),
            "(#t 7 1)",
        )
        with self.assertRaisesRegex(SyntaxError, "duplicate internal define name"):
            evaluate("(define (f) (define a 1) (define a 2) a)\n(define result 1)")

    def test_compiled_python_is_plain(self):
        session = Session({"__name__": "test_lang_module"})
        session.run("(import (scheme base))")
        python = session.run(
            """
            (define (fib n) (if (< n 2) n (+ (fib (- n 1)) (fib (- n 2)))))
            (define (sum n) (let loop ((i 0) (acc 0)) (if (< i n) (loop (+ i 1) (+ acc i)) acc)))
            """
        )
        self.assertIn(
            "def fib(n):\n"
            "    if n < 2:\n"
            "        return n\n"
            "    return fib(n - 1) + fib(n - 2)\n",
            python,
        )
        self.assertIn(
            "def sum(n):\n"
            "    i = 0\n"
            "    acc = 0\n"
            "    while True:\n"
            "        if i < n:\n"
            "            i, acc = (i + 1, acc + i)\n"
            "            continue\n"
            "        return acc\n",
            python,
        )
        self.assertEqual(session.env["fib"](15), 610)
        self.assertEqual(session.env["sum"](1000), 499500)

    def test_compiled_code_has_the_lines_of_its_source(self):
        session = Session({"__name__": "test_lang_module"}, filename="lines.scm")
        session.run(
            "(import (scheme base))\n"
            "\n"
            "(define (inner x)\n"
            "  (let ((y (+ x 1)))\n"
            "    (car y)))\n"
            "\n"
            "(define (outer x)\n"
            "  (let loop ((i 0))\n"
            "    (if (< i x)\n"
            "        (loop (+ i 1))\n"
            "        (+ 1\n"
            "           (inner i)))))\n"
        )
        self.assertEqual(session.env["inner"].__code__.co_firstlineno, 3)
        self.assertEqual(session.env["outer"].__code__.co_firstlineno, 7)
        try:
            session.env["outer"](2)
        except TypeError as error:
            # assertRaises drops the traceback.
            frames = [
                (frame.filename, frame.name, frame.lineno)
                for frame in traceback.extract_tb(error.__traceback__)
                if frame.filename == "lines.scm"
            ]
        self.assertEqual(frames, [("lines.scm", "outer", 12), ("lines.scm", "inner", 5)])


if __name__ == "__main__":
    unittest.main()
