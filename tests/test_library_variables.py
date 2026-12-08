"""A library's variables, as the modules that import them see them.

R7RS has an import share the library's binding, so a module sees what the
library assigns to a variable after the import. Each program is run twice.
The first run compiles the libraries it imports, and the second loads them
from the build directory.
"""

import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

# A library that assigns two of the variables it exports.
TALLY = """
(define-library (tally)
  (export total add! read-total handler install! handle (rename total sum))
  (import (scheme base))
  (begin
    (define total 0)
    (define (add! n) (set! total (+ total n)))
    (define (read-total) total)
    (define (handler x) (list 'first x))
    (define (install!) (set! handler (lambda (x) (vector 'second x))))
    (define-syntax handle (syntax-rules () ((_ x) (handler x))))))
"""

TALLY_PROGRAM = """
(import (scheme base) (scheme write) (tally))
(define (seen) total)
(define (handled x) (handler x))
(define (handled-by-macro x) (handle x))
(define before
  (list total sum (seen) (read-total) (handler 1) (handled 1) (handled-by-macro 1)))
(add! 5)
(install!)
(write (list before total sum (seen) (read-total)
             (handler 1) (handled 1) (handled-by-macro 1) (map handler '(2))))
(newline)
"""

IMPORT_SETS_PROGRAM = """
(import (scheme base) (scheme write)
        (only (tally) add!)
        (prefix (only (tally) total) t:)
        (rename (only (tally) total) (total count))
        (except (tally) add! read-total handler install! handle total))
(define before (list t:total count sum))
(add! 2)
(write (list before t:total count sum))
(newline)
"""

# A library that has the variable of another: in a procedure, in a template,
# and exported again under two names.
TALLY_VIEW = """
(define-library (tally view)
  (export total (rename total amount) shown doubled)
  (import (scheme base) (tally))
  (begin
    (define (shown) (list 'total total))
    (define-syntax doubled (syntax-rules () ((_) (* 2 total))))))
"""

TALLY_VIEW_PROGRAM = """
(import (scheme base) (scheme write) (only (tally) add!) (tally view))
(define (seen) amount)
(define before (list total amount (seen) (shown) (doubled)))
(add! 4)
(write (list before total amount (seen) (shown) (doubled)))
(newline)
"""

# A library that imports two variables and then defines the names itself,
# which R7RS has as an error. The variables are its own from then on.
TALLY_OWN = """
(define-library (tally own)
  (export total own-total add! handler install!)
  (import (scheme base) (tally))
  (begin
    (define total 'mine)
    (begin
      (define handler 'mine-too)
      (define unrelated 1))
    (define-syntax own-total (syntax-rules () ((_) total)))))
"""

TALLY_OWN_PROGRAM = """
(import (scheme base) (scheme write) (tally own))
(add! 1)
(install!)
(write (list total (own-total) handler))
(newline)
"""

# A later import of a name replaces a variable that a library shared: with
# a library's variable that isn't assigned, and with a value from Python.
LATER_IMPORT_PROGRAM = """
(import (scheme base) (scheme write) (only (tally) total add!))
(import (rename (only (greeter) punctuation) (punctuation total)))
(define (first) total)
(define first-total (first))
(import (only (tally) total))
(import (rename (only math pi) (pi total)))
(add! 1)
(write (list first-total (exact (floor total))))
(newline)
"""

EVAL_PROGRAM = """
(import (scheme base) (scheme write) (scheme eval) (tally))
(add! 3)
(define env (environment '(scheme base) '(tally)))
(write (list (eval 'total env) (eval '(begin (add! 1) total) env) total))
(newline)
"""

# R7RS has these two as errors. A definition gives the module a variable of
# its own, and an assignment is to the variable the library shares.
OWN_DEFINITION_PROGRAM = """
(import (scheme base) (scheme write) (tally))
(add! 1)
(define total 100)
(add! 1)
(write (list total (read-total) sum))
(newline)
"""

ASSIGNMENT_PROGRAM = """
(import (scheme base) (scheme write) (tally))
(define (seen) total)
(set! total 50)
(add! 1)
(write (list total (seen) (read-total)))
(newline)
"""

# A library whose procedures assign none of its variables. A module that
# uses one of its macros does.
SWITCH = """
(define-library (switch)
  (export state turn! state-now times retarget!)
  (import (scheme base))
  (begin
    (define state 'off)
    (define (state-now) state)
    (define-syntax turn! (syntax-rules () ((_ value) (set! state value))))
    (define times *)
    (define-syntax retarget! (syntax-rules () ((_ f) (set! times f))))))
"""

SWITCH_WATCHER = """
(define-library (switch watcher)
  (export watched (rename state watched-state))
  (import (scheme base) (switch))
  (begin
    (define (watched) state)))
"""

SWITCH_PROGRAM = """
(import (scheme base) (scheme write) (switch) (switch watcher))
(define (seen) state)
(define (product) (times 2 3))
(define before (list state (seen) (watched) watched-state (state-now) (product)))
(turn! 'on)
(retarget! +)
(write (list before state (seen) (watched) watched-state (state-now)
             (product) (times 2 3)))
(newline)
"""

# The same, with a macro whose procedure makes the assignment, so that the
# library's source doesn't show it.
DIAL = """
(define-library (dial)
  (export level level-now raise!)
  (import (scheme base) (srfi 211 explicit-renaming))
  (begin
    (define level 0)
    (define (level-now) level)
    (define-syntax raise!
      (er-macro-transformer
       (lambda (form rename compare)
         (list (rename 'set!) (rename 'level)
               (list (rename '+) (rename 'level) (cadr form))))))))
"""

DIAL_WATCHER = """
(define-library (dial watcher)
  (export watched (rename level watched-level))
  (import (scheme base) (dial))
  (begin
    (define (watched) level)))
"""

DIAL_PROGRAM = """
(import (scheme base) (scheme write) (dial) (dial watcher))
(define (seen) level)
(define before (list level (seen) (watched) watched-level (level-now)))
(define (raise-twice!) (raise! 1) (raise! 1))
(raise-twice!)
(raise! 3)
(write (list before level (seen) (watched) watched-level (level-now)))
(newline)
"""

# Whether each program's Python tells importing modules of an assignment.
PUBLISHED = """
import sys

import ocotillo

ocotillo.libraries.configure(library_path=[sys.argv[1]], build_dir=sys.argv[2])
for source in sys.argv[3:]:
    print("publish(" in ocotillo.Session({"__name__": "program"}).run(source))
"""

# A variable whose value is a procedure of `(scheme base)` that calls
# compile to an operator.
OPS = """
(define-library (ops)
  (export plus flip! times)
  (import (scheme base))
  (begin
    (define plus +)
    (define (flip!) (set! plus -))
    (define times *)))
"""

OPS_PROGRAM = """
(import (scheme base) (scheme write) (ops))
(define (sum) (plus 1 2))
(define before (sum))
(flip!)
(write (list before (sum) (plus 1 2)))
(newline)
"""

# A library that defines a name that `(scheme base)` gave it, which R7RS has
# as an error, and has a macro whose use calls the variable.
OPS_OWN = """
(define-library (ops own)
  (export add-three flip!)
  (import (scheme base))
  (begin
    (define + +)
    (define (flip!) (set! + -))
    (define-syntax add-three (syntax-rules () ((_ x) (+ x 3))))))
"""

OPS_OWN_PROGRAM = """
(import (scheme base) (scheme write) (ops own))
(define (sum) (add-three 1))
(define before (sum))
(flip!)
(write (list before (sum)))
(newline)
"""

# A module that defines and assigns names that `(scheme base)` gave it. A
# procedure compiled before the assignment is made calls each.
OWN_OPERATORS_PROGRAM = """
(import (scheme base) (scheme write))
(import (rename (only (scheme base) + *) (+ add) (* times)))
(define add add)
(define (sum) (add 1 2))
(define (retarget!) (set! times +))
(define (product) (times 2 3))
(define before (list (sum) (product)))
(set! add -)
(retarget!)
(write (list before (sum) (product)))
(newline)
"""

# A session has `times` from `(scheme base)` and then from a library, whose
# variable is assigned later by source evaluated in the library's module.
LATER_OPERATOR = """
import sys

import ocotillo

ocotillo.libraries.configure(library_path=[sys.argv[1]], build_dir=sys.argv[2])
scheme = ocotillo.Session()
scheme.run('''
(import (scheme base) (rename (only (scheme base) *) (* times)))
(import (only (ops) times))
(define (product) (times 2 3))
''')
before = scheme.env["product"]()
ocotillo.Session(vars(sys.modules["ops"])).run("(set! times -)")
print(before, scheme.env["product"]())
"""

# A session's module assigns and defines again, in a later source, a variable
# that a procedure it compiled before calls.
LATER_SOURCES = """
import ocotillo

scheme = ocotillo.Session()
scheme.run('''
(import (scheme base))
(define plus +)
(define minus -)
(define (sum) (plus 1 2))
(define (difference) (minus 1 2))
''')
before = [scheme.env["sum"](), scheme.env["difference"]()]
scheme.run("(set! plus -)")
scheme.run("(define minus +)")
print(before, scheme.env["sum"](), scheme.env["difference"]())
"""

GREETER = """
(define-library (greeter)
  (export greet punctuation)
  (import (scheme base))
  (begin
    (define punctuation "{punctuation}")
    (define (greet name) (string-append "{greeting}, " name punctuation))))
"""

GREETER_TOOLS = """
(define-library (greeter tools)
  (export greet (rename greet welcome) greet-all)
  (import (scheme base) (greeter))
  (begin
    (define (greet-all names) (map greet names))))
"""

# A session imports a library, the library's source changes, and Python
# reloads the module.
RELOAD = """
import importlib
import sys
from pathlib import Path

import ocotillo
from ocotillo.runtime.printer import write_string

ocotillo.libraries.configure(library_path=[sys.argv[1]], build_dir=sys.argv[2])
source = Path(sys.argv[1]) / "greeter.sld"
template = sys.argv[3]

scheme = ocotillo.Session()
scheme.run('''
(import (scheme base) (greeter) (rename (greeter tools) (greet tools-greet)))
(define (hello name) (greet name))
(define (results)
  (list (greet "Ada") (hello "Ada") (tools-greet "Ada") (welcome "Ada")
        (greet-all '("Ada")) punctuation))
''')
other = ocotillo.Session()
other.run('''
(import (scheme base) (greeter))
(define (greet name) "mine")
(define punctuation ".")
(define (results) (list (greet "Ada") punctuation))
''')


def results():
    return [scheme.env["results"](), other.env["results"]()]


before = results()
source.write_text(template.format(greeting="Goodbye", punctuation="?"), "utf8")
importlib.reload(sys.modules["greeter"])
for result in before + results():
    print(write_string(result))
"""

# A library is loaded again from a source that can't be compiled, and then
# from one that no longer exports a name of one of the session's import sets.
RELOAD_LESS = """
import importlib
import sys
from pathlib import Path

import ocotillo
from ocotillo.runtime.printer import write_string

ocotillo.libraries.configure(library_path=[sys.argv[1]], build_dir=sys.argv[2])
source = Path(sys.argv[1]) / "greeter.sld"
scheme = ocotillo.Session()
scheme.run('''
(import (scheme base) (only (greeter) punctuation) (only (greeter) greet))
(define (results) (list (greet "Ada") punctuation))
''')
greeter = sys.modules["greeter"]


def show():
    print(write_string(scheme.env["results"]()))


show()
source.write_text('''
(define-library (greeter)
  (export greet)
  (import (scheme base))
  (begin
    (define (greet name) (if))))
''', "utf8")
try:
    importlib.reload(greeter)
except SyntaxError as error:
    print("SyntaxError")
show()
ocotillo.Session(vars(greeter)).run('(define (greet name) "patched")')
show()
source.write_text('''
(define-library (greeter)
  (export greet)
  (import (scheme base))
  (begin
    (define (greet name) (string-append "Hi, " name))))
''', "utf8")
importlib.reload(greeter)
show()
"""

# A session imports a library, and source evaluated in the library's module
# defines one of its variables again and assigns another.
LATER_SOURCE = """
import sys

import ocotillo
from ocotillo.runtime.printer import write_string

ocotillo.libraries.configure(library_path=[sys.argv[1]], build_dir=sys.argv[2])
scheme = ocotillo.Session()
scheme.run('''
(import (scheme base) (greeter) (only (greeter tools) welcome))
(define (results) (list (greet "Ada") (welcome "Ada") punctuation))
''')
print(write_string(scheme.env["results"]()))
library = ocotillo.Session(vars(sys.modules["greeter"]))
library.run('''
(begin
  (define (greet name) (string-append "Patched, " name punctuation))
  (define unrelated 1))
''')
library.run('(set! punctuation "...")')
print(write_string(scheme.env["results"]()))
library.run('(define (hush!) (set! punctuation "") #t)')
library.run("(hush!)")
print(write_string(scheme.env["results"]()))
"""

# A library is loaded again from a source that no longer assigns a variable.
RELOAD_SAME = """
import importlib
import sys
from pathlib import Path

import ocotillo

ocotillo.libraries.configure(library_path=[sys.argv[1]], build_dir=sys.argv[2])
scheme = ocotillo.Session()
scheme.run("(import (scheme base) (tally))")
(Path(sys.argv[1]) / "tally.sld").write_text(sys.argv[3], "utf8")
importlib.reload(sys.modules["tally"])
"""

TALLY_LATER = """
(define-library (tally)
  (export total add! read-total)
  (import (scheme base))
  (begin
    (define total 0)
    (define (add! n) (+ total n))
    (define (read-total) total)))
"""


class LibraryVariableTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.lib = self.root / "lib"
        self.build = self.root / "build"
        for name, source in (
            ("tally.sld", TALLY),
            ("tally/view.sld", TALLY_VIEW),
            ("tally/own.sld", TALLY_OWN),
            ("switch.sld", SWITCH),
            ("switch/watcher.sld", SWITCH_WATCHER),
            ("dial.sld", DIAL),
            ("dial/watcher.sld", DIAL_WATCHER),
            ("ops.sld", OPS),
            ("ops/own.sld", OPS_OWN),
            ("greeter.sld", GREETER.format(greeting="Hello", punctuation="!")),
            ("greeter/tools.sld", GREETER_TOOLS),
        ):
            file = self.lib / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(source, "utf8")

    def run_python(self, *arguments):
        env = {
            name: value
            for name, value in os.environ.items()
            if not name.startswith("OCOTILLO_") and name not in ("AKKU_ENV", "R7RS_PATH")
        }
        result = subprocess.run(
            [sys.executable, *arguments], env=env, text=True, capture_output=True, cwd=self.root
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def run_program(self, source, build=None):
        program = self.root / "program.scm"
        program.write_text(source, "utf8")
        return self.run_python(
            "-m", "ocotillo", "--library-path", str(self.lib),
            "--build-dir", str(build or self.build), str(program),
        )

    def run_twice(self, source, *modules):
        """The program's output, the same from compiled and from loaded libraries."""
        first = self.run_program(source)
        manifests = [self.build / ".manifest" / f"{module}.json" for module in modules]
        compiled = [manifest.stat().st_mtime_ns for manifest in manifests]
        second = self.run_program(source)
        # The second run compiled nothing.
        self.assertEqual([manifest.stat().st_mtime_ns for manifest in manifests], compiled)
        self.assertEqual(first, second)
        return first

    def test_a_module_sees_what_a_library_assigns(self):
        self.assertEqual(
            self.run_twice(TALLY_PROGRAM, "tally"),
            "((0 0 0 0 (first 1) (first 1) (first 1))"
            " 5 5 5 5 #(second 1) #(second 1) #(second 1) (#(second 2)))\n",
        )

    def test_under_every_kind_of_import_set(self):
        self.assertEqual(
            self.run_twice(IMPORT_SETS_PROGRAM, "tally"), "((0 0 0) 2 2 2)\n"
        )

    def test_through_a_library_that_exports_it_again(self):
        self.assertEqual(
            self.run_twice(TALLY_VIEW_PROGRAM, "tally", "tally_view"),
            "((0 0 0 (total 0) 0) 4 4 4 (total 4) 8)\n",
        )

    def test_a_library_that_defines_the_name_has_its_own_variable(self):
        self.assertEqual(
            self.run_twice(TALLY_OWN_PROGRAM, "tally", "tally_own"),
            "(mine mine mine-too)\n",
        )

    def test_a_later_import_of_the_name_replaces_the_shared_variable(self):
        self.assertEqual(
            self.run_twice(LATER_IMPORT_PROGRAM, "tally", "greeter"), '("!" 3)\n'
        )

    def test_in_an_environment_made_for_eval(self):
        self.assertEqual(self.run_twice(EVAL_PROGRAM, "tally"), "(3 4 4)\n")

    def test_a_module_that_defines_the_name_has_its_own_variable(self):
        self.assertEqual(self.run_twice(OWN_DEFINITION_PROGRAM, "tally"), "(100 2 2)\n")

    def test_a_module_that_assigns_the_name_assigns_the_librarys_variable(self):
        self.assertEqual(self.run_twice(ASSIGNMENT_PROGRAM, "tally"), "(51 51 51)\n")

    def test_a_modules_use_of_a_macro_assigns_a_librarys_variable(self):
        self.assertEqual(
            self.run_twice(SWITCH_PROGRAM, "switch", "switch_watcher"),
            "((off off off off off 6) on on on on on 5 5)\n",
        )

    def test_a_modules_use_of_a_macro_whose_procedure_assigns(self):
        self.assertEqual(
            self.run_twice(DIAL_PROGRAM, "dial", "dial_watcher"),
            "((0 0 0 0 0) 5 5 5 5 5)\n",
        )

    def test_only_an_assignment_the_library_doesnt_show_is_published(self):
        # The library knows of the assignment in a `syntax-rules` template,
        # so its importers read its variable and have no copies to replace.
        self.assertEqual(
            self.run_python(
                "-c", PUBLISHED, str(self.lib), str(self.build),
                "(import (scheme base) (tally)) (add! 1) (set! total 2)",
                "(import (scheme base) (switch)) (turn! 'on) (retarget! +)",
                "(import (scheme base) (dial)) (raise! 1)",
            ),
            "False\nFalse\nTrue\n",
        )

    def test_a_call_follows_a_variable_that_had_a_procedure_of_base(self):
        self.assertEqual(self.run_twice(OPS_PROGRAM, "ops"), "(3 -1 -1)\n")

    def test_a_call_follows_a_name_of_base_that_a_library_defines(self):
        self.assertEqual(self.run_twice(OPS_OWN_PROGRAM, "ops_own"), "(4 -2)\n")

    def test_a_call_follows_a_name_of_base_that_a_module_defines_or_assigns(self):
        self.assertEqual(self.run_program(OWN_OPERATORS_PROGRAM), "((3 6) -1 5)\n")

    def test_a_call_follows_a_later_assignment_in_the_librarys_module(self):
        self.assertEqual(
            self.run_python("-c", LATER_OPERATOR, str(self.lib), str(self.build)), "6 -1\n"
        )

    def test_a_call_follows_a_later_sources_assignment_and_definition(self):
        self.assertEqual(self.run_python("-c", LATER_SOURCES), "[3, -1] -1 3\n")

    def test_a_reloaded_librarys_importers_have_its_new_values(self):
        for _ in range(2):
            (self.lib / "greeter.sld").write_text(
                GREETER.format(greeting="Hello", punctuation="!"), "utf8"
            )
            output = self.run_python(
                "-c", RELOAD, str(self.lib), str(self.build), GREETER
            ).splitlines()
            self.assertEqual(
                output,
                [
                    '("Hello, Ada!" "Hello, Ada!" "Hello, Ada!" "Hello, Ada!" ("Hello, Ada!") "!")',
                    '("mine" ".")',
                    '("Goodbye, Ada?" "Goodbye, Ada?" "Goodbye, Ada?" "Goodbye, Ada?"'
                    ' ("Goodbye, Ada?") "?")',
                    '("mine" ".")',
                ],
            )

    def test_a_library_reloaded_from_a_broken_source_and_with_fewer_exports(self):
        self.assertEqual(
            self.run_python("-c", RELOAD_LESS, str(self.lib), str(self.build)),
            '("Hello, Ada!" "!")\n'
            "SyntaxError\n"
            '("Hello, Ada!" "!")\n'
            '("patched" "!")\n'
            '("Hi, Ada" "!")\n',
        )

    def test_source_evaluated_in_a_librarys_module_later(self):
        self.assertEqual(
            self.run_python("-c", LATER_SOURCE, str(self.lib), str(self.build)),
            '("Hello, Ada!" "Hello, Ada!" "!")\n'
            '("Patched, Ada..." "Patched, Ada..." "...")\n'
            '("Patched, Ada" "Patched, Ada" "")\n',
        )

    def test_a_reloaded_library_compiles_to_the_python_it_does_at_first(self):
        self.run_python("-c", RELOAD_SAME, str(self.lib), str(self.build), TALLY_LATER)
        other = self.root / "other"
        self.run_program("(import (tally))", other)
        self.assertEqual(
            (self.build / "tally.py").read_text("utf8"), (other / "tally.py").read_text("utf8")
        )


if __name__ == "__main__":
    unittest.main()
