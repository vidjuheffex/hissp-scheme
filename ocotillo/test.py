"""Test runner for the bundled Scheme `.scm` SRFI-64 suites."""

from __future__ import annotations

import importlib
import subprocess
import sys
import types
from pathlib import Path
from typing import Any

from ocotillo.lang.module import Session, main_module
from ocotillo.runtime.printer import write_string

PROJECT_ROOT = Path(__file__).resolve().parents[1]
TEST_DIR = PROJECT_ROOT / "tests"

TEST_FILES = (
    # The suites share one program, so this one runs before any of them
    # imports `dot-syntax`.
    TEST_DIR / "test_dotted_identifiers.scm",
    TEST_DIR / "test_scheme_base.scm",
    TEST_DIR / "test_base_syntax.scm",
    TEST_DIR / "test_literals.scm",
    TEST_DIR / "test_ports.scm",
    TEST_DIR / "test_bytevectors.scm",
    TEST_DIR / "test_scheme_write.scm",
    TEST_DIR / "test_scheme_read.scm",
    TEST_DIR / "test_scheme_file.scm",
    TEST_DIR / "test_scheme_load.scm",
    TEST_DIR / "test_scheme_eval.scm",
    TEST_DIR / "test_scheme_r5rs.scm",
    TEST_DIR / "test_strings.scm",
    TEST_DIR / "test_scheme_python.scm",
    TEST_DIR / "test_library_imports.scm",
    TEST_DIR / "test_scheme_list.scm",
    TEST_DIR / "test_scheme_comparator_sort.scm",
    TEST_DIR / "test_scheme_bitwise.scm",
    TEST_DIR / "test_scheme_box_division.scm",
    TEST_DIR / "test_scheme_vector.scm",
    TEST_DIR / "test_scheme_adopted_facades.scm",
    TEST_DIR / "test_srfi1.scm",
    TEST_DIR / "test_srfi14.scm",
    TEST_DIR / "test_srfi18.scm",
    TEST_DIR / "test_futures.scm",
    TEST_DIR / "test_srfi27.scm",
    TEST_DIR / "test_srfi28.scm",
    TEST_DIR / "test_srfi48.scm",
    TEST_DIR / "test_srfi64.scm",
    TEST_DIR / "test_srfi69.scm",
    TEST_DIR / "test_srfi128.scm",
    TEST_DIR / "test_srfi132.scm",
    TEST_DIR / "test_srfi133.scm",
    TEST_DIR / "test_srfi135.scm",
    TEST_DIR / "test_srfi139.scm",
    TEST_DIR / "test_srfi151.scm",
    TEST_DIR / "test_srfi152.scm",
    TEST_DIR / "test_srfi158.scm",
    TEST_DIR / "test_srfi160.scm",
    TEST_DIR / "test_srfi170.scm",
    TEST_DIR / "test_srfi177.scm",
    TEST_DIR / "test_ocotillo_keywords.scm",
    TEST_DIR / "test_srfi180.scm",
    TEST_DIR / "test_srfi190.scm",
    TEST_DIR / "test_net_fetch.scm",
    TEST_DIR / "test_srfi192.scm",
    TEST_DIR / "test_srfi211.scm",
    TEST_DIR / "test_srfi215.scm",
    TEST_DIR / "test_srfi275.scm",
    TEST_DIR / "test_syntax_rules.scm",
    TEST_DIR / "test_reader.scm",
    TEST_DIR / "test_control.scm",
    TEST_DIR / "test_r7rs.scm",
)

COMPILE_ERROR_CASES = (
    (
        "define-library duplicate export",
        "(define-library (scheme test-duplicate-export)\n"
        "  (export value value)\n"
        "  (import (scheme base))\n"
        "  (begin (define value 1)))\n",
        SyntaxError,
        "duplicate define-library export",
    ),
    (
        "define-library unknown clause",
        "(define-library (scheme test-unknown-clause)\n"
        "  (export value)\n"
        "  (import (scheme base))\n"
        "  (frobnicate)\n"
        "  (begin (define value 1)))\n",
        SyntaxError,
        "unsupported define-library clause: frobnicate",
    ),
    (
        "syntax-error from a syntax-rules template",
        "(import (scheme base))\n"
        "(define-syntax test-rejects-everything\n"
        "  (syntax-rules ()\n"
        '    ((_ x) (syntax-error "test-rejects-everything: rejected" x))))\n'
        "(test-rejects-everything (a b))\n",
        SyntaxError,
        "test-rejects-everything: rejected (a b)",
    ),
    (
        "cond-expand invalid requirement",
        '(import (scheme base))\n(cond-expand (("not-a-feature") 1))\n',
        SyntaxError,
        "invalid feature requirement",
    ),
    (
        "typed vector literal requires numeric elements",
        "(import (scheme base))\n(define test-bad-samples #s16((+ 1 2)))\n",
        SyntaxError,
        "#s16(...) contains an invalid element",
    ),
    (
        "bytevector literal out of range",
        "(import (scheme base))\n(define test-bad-bytes #u8(1 256))\n",
        SyntaxError,
        "#u8(...) elements must be bytes",
    ),
    (
        "define-record-type bad field spec",
        "(import (scheme base))\n"
        "(define-record-type <bad> (make-bad) bad? field-without-accessor)\n",
        SyntaxError,
        "field specs must be",
    ),
    (
        "import empty declaration",
        "(import)\n",
        SyntaxError,
        "import requires",
    ),
    (
        "only rejects a missing export at import",
        "(import (scheme base) (scheme write) (only (scheme base) car no-such-name))",
        SyntaxError,
        "only import set has no binding for no-such-name",
    ),
    (
        "only rejects a missing Python attribute",
        "(import (only builtins __no_such_attribute__))",
        SyntaxError,
        "only import set has no binding for __no_such_attribute__",
    ),
    (
        "nested only respects the inner Python selection",
        "(import (only (only builtins getattr) __import__))",
        SyntaxError,
        "only import set has no binding for __import__",
    ),
    (
        "except checks the exports of the nested import set",
        "(import (except (only (scheme base) car) cdr))",
        SyntaxError,
        "except import set has no binding for cdr",
    ),
    (
        "rename checks names after prefixing",
        "(import (rename (prefix (scheme base) base-) (when my-when)))",
        SyntaxError,
        "rename import set has no binding for when",
    ),
    (
        "library import rejects a private binding",
        "(define-library (test private-import)\n"
        "  (import (only (srfi 177) call/kw-transformer)))",
        SyntaxError,
        "only import set has no binding for call/kw-transformer",
    ),
)

COMPILE_SUCCESS_CASES = (
    (
        "define-library import macro staging",
        "(define-library (scheme test-library-staging)\n"
        "  (export staged-value)\n"
        "  (import (scheme base))\n"
        "  (begin\n"
        "    (define staged-value (and #t 42))))\n",
        "staged__value",
        42,
    ),
)


def _record_result(name: str, passed: bool, expected, actual) -> None:
    _srfi64_attr("record__result")(name, passed, expected, actual)


def _srfi64_attr(name: str) -> Any:
    # `srfi64` is generated from Scheme source. Its Python attribute names are
    # munged from Scheme exports, so static analyzers cannot know them
    # from the `.sld` file. Keep the dynamic boundary explicit here.
    return getattr(importlib.import_module("srfi64"), name)


def _compile(reader, code: str, filename: Path) -> str:
    return reader.run(code, filename)


def _record_compile_error_checks(reader) -> None:
    for name, code, expected_type, expected_message in COMPILE_ERROR_CASES:
        try:
            _compile(reader, code, TEST_DIR / f"<{name}>.scm")
        except expected_type as error:
            actual = str(error)
            passed = expected_message in actual
            _record_result(name, passed, expected_message, actual)
        except BaseException as error:
            _record_result(name, False, expected_type, type(error))
        else:
            _record_result(name, False, expected_type, "no error")


def _record_compile_success_checks(reader) -> None:
    for name, code, binding, expected in COMPILE_SUCCESS_CASES:
        try:
            _compile(reader, code, TEST_DIR / f"<{name}>.scm")
            actual = reader.env.get(binding)
            _record_result(name, actual == expected, expected, actual)
        except BaseException as error:
            _record_result(name, False, expected, type(error))


SHADOWING_LIBRARY = """
(define-library (test shadowing)
  (export when when-ready)
  (import (scheme base))
  (begin
    (define (when x) (list 'my-when x))
    (define (when-ready) (when 1))))
"""


def _record_shadowing_library_checks(reader) -> None:
    # A library that defines a procedure named like a base macro uses and
    # exports the procedure. It needs its own module, since every test file
    # shares one.
    module = types.ModuleType("test_shadowing")
    module.__file__ = str(TEST_DIR / "test_shadowing.sld")
    sys.modules[module.__name__] = module
    try:
        Session(module.__dict__, filename=module.__file__).run(SHADOWING_LIBRARY)
        _compile(
            reader,
            "(import (scheme base)\n"
            "        (rename (test shadowing) (when shadowing-when)) "
            "(only (test shadowing) when-ready))\n"
            "(define test-shadowing-results\n"
            "  (list (when-ready) (shadowing-when 2) (when #t 'base-when)))\n",
            TEST_DIR / "<shadowing>.scm",
        )
        actual = reader.env["test__shadowing__results"]
        expected = "((my-when 1) (my-when 2) base-when)"
        actual = write_string(actual)
        _record_result("library define shadows base macro", actual == expected, expected, actual)
    except BaseException as error:
        _record_result("library define shadows base macro", False, "no error", type(error))
    finally:
        del sys.modules[module.__name__]


def _record_import_helper_error_checks() -> None:
    from ocotillo.lang.module import install_import

    try:
        install_import({}, ("rename", "json", ("dumps",)))
    except SyntaxError as error:
        actual = str(error)
        _record_result(
            "import bad rename clause",
            "rename clauses must be" in actual,
            "rename clauses must be",
            actual,
        )
    except BaseException as error:
        _record_result("import bad rename clause", False, SyntaxError, type(error))
    else:
        _record_result("import bad rename clause", False, SyntaxError, "no error")


# (name, source, Python the compiled source contains, Python it doesn't
# contain, {Python: how many times it occurs}).
COMPILED_CODE_CASES = (
    (
        "a template's vector-ref compiles to an index",
        "(import (scheme base))\n"
        "(define-syntax test-third (syntax-rules () ((_ v) (vector-ref v 2))))\n"
        "(define (test-third-of v) (test-third v))\n",
        ("v[2]",),
        ("['vector__ref'](",),
        {},
    ),
    (
        "a template's arithmetic compiles to operators",
        "(import (scheme base))\n"
        "(define-syntax test-mean (syntax-rules () ((_ a b) (* 0.5 (+ a b)))))\n"
        "(define (test-mean-of a b) (test-mean a b))\n",
        ("0.5 * (a + b)",),
        (),
        {},
    ),
    (
        "a local macro's comparison compiles to an operator",
        "(import (scheme base))\n"
        "(define (test-below a b)\n"
        "  (let-syntax ((below (syntax-rules () ((_ x y) (< x y))))) (below a b)))\n",
        ("return a < b",),
        (),
        {},
    ),
    (
        "a module interns a quoted symbol once",
        "(import (scheme base))\n"
        "(define (test-quoted-kind peak?)\n"
        "  (if peak? 'ziggurat (lambda () (list 'ziggurat 'ziggurat))))\n",
        (),
        (),
        {"intern('ziggurat')": 1, "_Z_symbol_ziggurat": 4},
    ),
    (
        "a procedure is a def, and a loop a while",
        "(import (scheme base))\n"
        "(define (test-sum-to n)\n"
        "  (let loop ((i 0) (sum 0)) (if (= i n) sum (loop (+ i 1) (+ sum i)))))\n",
        ("def test__sum__to(n):", "while True:", "return sum", "i, sum = (i + 1, sum + i)"),
        ("lambda", "_Z_scheme_procedure", "run_do"),
        {},
    ),
    (
        "a closure assigns an outer variable with nonlocal",
        "(import (scheme base))\n"
        "(define (test-counter)\n"
        "  (let ((count 0)) (lambda () (set! count (+ count 1)) count)))\n",
        ("nonlocal count", "count = count + 1"),
        ("__setitem__",),
        {},
    ),
    (
        "a loop whose variable a closure captures calls a step for each iteration",
        "(import (scheme base))\n"
        "(define (test-thunks n)\n"
        "  (do ((i 0 (+ i 1)) (thunks '() (cons (lambda () i) thunks))) ((= i n) thunks)))\n",
        ("run_do(",),
        ("while True:",),
        {},
    ),
    (
        "only a procedure that makes a tail call gets the trampoline",
        "(import (scheme base))\n"
        "(define (test-plain n) (+ n 1))\n"
        "(define (test-tail n) (test-unknown-procedure n))\n",
        ("@_Z_scheme_procedure\ndef test__tail(n):",),
        ("@_Z_scheme_procedure\ndef test__plain(n):",),
        {"@_Z_scheme_procedure": 1},
    ),
    (
        "case compares its key with each label in place",
        "(import (scheme base))\n"
        "(define (test-case-kind v)\n"
        "  (case v ((a b) 'letter) ((5) 'five) ((#\\a) 'char) (else 'other)))\n",
        (" is ", "== 5 if "),
        ("case_match_q", "lambda"),
        {"eqv_q(": 2},
    ),
)


def _record_compiled_code_checks(reader) -> None:
    for name, code, required, forbidden, counts in COMPILED_CODE_CASES:
        try:
            reader.filename = str(TEST_DIR / f"<{name}>.scm")
            python = reader.run(code)
        except BaseException as error:
            _record_result(name, False, "no error", type(error))
            continue
        problems = [f"missing {text!r}" for text in required if text not in python]
        problems += [f"contains {text!r}" for text in forbidden if text in python]
        problems += [
            f"{python.count(text)} of {text!r}, expected {count}"
            for text, count in counts.items()
            if python.count(text) != count
        ]
        _record_result(name, not problems, "the expected Python", "; ".join(problems))


TEMPLATE_LIBRARY = """
(define-library (test templates)
  (export second-slot add-pair first-of-each)
  (import (scheme base))
  (begin
    (define-syntax second-slot (syntax-rules () ((_ v) (vector-ref v 1))))
    (define-syntax add-pair (syntax-rules () ((_ a b) (+ a b))))
    (define-syntax first-of-each
      (syntax-rules () ((_ vs) (map vector-ref vs '(0 0)))))))
"""


def _record_template_library_checks() -> None:
    # A macro's `vector-ref` and `+` are its library's, also where the
    # importing module has its own. Each side needs a module of its own.
    names = ("test_templates", "test_templates_user", "test_templates_own")
    modules = [types.ModuleType(name) for name in names]
    for module in modules:
        module.__file__ = str(TEST_DIR / f"{module.__name__}.scm")
        sys.modules[module.__name__] = module
    library, user, own = modules
    name = "an imported macro keeps its library's vector-ref and +"
    try:
        Session(library.__dict__, filename=library.__file__).run(TEMPLATE_LIBRARY)
        Session(user.__dict__, filename=user.__file__).run(
            "(import (only (scheme base) define vector list quote) (test templates))\n"
            "(define (vector-ref v i) 'mine)\n"
            "(define (+ a b) 'mine)\n"
            "(define (results v)\n"
            "  (list (second-slot v) (add-pair 1 2) (first-of-each (list v v))\n"
            "        (vector-ref v 1) (+ 1 2)))\n"
            "(define template-results (results (vector 7 8 9)))\n"
        )
        actual = write_string(user.__dict__["template__results"])
        expected = "(8 3 (7 7) mine mine)"
        _record_result(name, actual == expected, expected, actual)
    except BaseException as error:
        _record_result(name, False, "no error", type(error))
    # A module that defines its own `*` after a macro that uses it, or
    # assigns `-` from a template, gets its own from then on, as a call
    # written in the module would.
    name = "a template's * and - follow its module's later definition and assignment"
    try:
        Session(own.__dict__, filename=own.__file__).run(
            "(import (scheme base))\n"
            "(define-syntax product (syntax-rules () ((_ a b) (* a b))))\n"
            "(define product-before (product 3 4))\n"
            "(define (* a b) (list 'times a b))\n"
            "(define product-results\n"
            "  (list product-before (product 3 4)\n"
            "        (let-syntax ((products (syntax-rules () ((_ xs ys) (map * xs ys)))))\n"
            "          (products '(1) '(2)))))\n"
            "(define-syntax replace-minus! (syntax-rules () ((_ f) (set! - f))))\n"
            "(define-syntax difference (syntax-rules () ((_ a b) (- a b))))\n"
            "(define difference-before (difference 3 4))\n"
            "(replace-minus! (lambda (a b) (list 'minus a b)))\n"
            "(define product-results\n"
            "  (append product-results (list difference-before (- 3 4) (difference 3 4))))\n"
        )
        actual = write_string(own.__dict__["product__results"])
        expected = "(12 (times 3 4) ((times 1 2)) -1 (minus 3 4) (minus 3 4))"
        _record_result(name, actual == expected, expected, actual)
    except BaseException as error:
        _record_result(name, False, "no error", type(error))
    finally:
        for module in modules:
            del sys.modules[module.__name__]


def run_suites(files, *, check_compiler=False) -> int:
    """Run the selected SRFI-64 suites."""
    sys.path.insert(0, str(TEST_DIR))  # Scheme suites can import local fixtures.

    env = main_module().__dict__
    env["__file__"] = str(TEST_DIR / "<scheme-tests>")

    reader = Session(env, filename=str(TEST_DIR / "<scheme-tests>"))
    _compile(
        reader,
        '(import (scheme base) (srfi 64))\n(test-begin "scheme")\n',
        TEST_DIR / "<begin>.scm",
    )

    for test_file in files:
        _compile(reader, test_file.read_text(encoding="utf8"), test_file)

    if check_compiler:
        _record_compile_error_checks(reader)
        _record_compile_success_checks(reader)
        _record_shadowing_library_checks(reader)
        _record_compiled_code_checks(reader)
        _record_template_library_checks()
        _record_import_helper_error_checks()

    _compile(reader, '(test-end "scheme")\n', TEST_DIR / "<end>.scm")

    return _srfi64_attr("test__exit__code")()


def main() -> int:
    local_result = run_suites(TEST_FILES, check_compiler=True)
    chibi_result = subprocess.run([sys.executable, str(TEST_DIR / "chibi" / "run.py")])
    export_result = subprocess.run(
        [
            sys.executable,
            "-m",
            "unittest",
            "discover",
            "-s",
            str(TEST_DIR),
            "-p",
            "test_*_exports.py",
        ]
    )
    return local_result or chibi_result.returncode or export_result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
