"""Syntax parameters, identifier macros and coroutine generators across libraries.

Each program is run twice. The first run compiles the libraries it imports.
The second loads them from the build directory, where each macro is made
again by the Python that was generated for its definition.
"""

import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

LOOPS = """
(define-library (loops)
  (export abort forever (rename abort leave))
  (import (scheme base) (srfi 139))
  (begin
    (define-syntax-parameter abort
      (syntax-rules ()
        ((_ . _) (syntax-error "abort used outside of a loop"))))
    (define-syntax forever
      (syntax-rules ()
        ((_ body1 body2 ...)
         (call-with-current-continuation
          (lambda (escape)
            (syntax-parameterize
                ((abort (syntax-rules ()
                          ((_ value (... ...)) (escape value (... ...))))))
              (let loop () body1 body2 ... (loop))))))))))
"""

# A library that has the parameter of another under a prefix: in a template,
# adjusted, and in a procedure of its own.
LOOP_TOOLS = """
(define-library (loop tools)
  (export abort-when quietly count-to)
  (import (scheme base) (srfi 139) (prefix (loops) l:))
  (begin
    (define-syntax abort-when
      (syntax-rules () ((_ test value) (when test (l:abort value)))))
    (define-syntax quietly
      (syntax-rules ()
        ((_ body ...)
         (syntax-parameterize
             ((l:abort (syntax-rules () ((_ value) (list 'ignored value)))))
           body ...))))
    (define (count-to n)
      (let ((i 0))
        (l:forever
          (set! i (+ i 1))
          (abort-when (= i n) i))))))
"""

LOOPS_PROGRAM = """
(import (scheme base) (scheme write) (srfi 139)
        (rename (loops) (abort stop))
        (loop tools))
(define n 0)
(write
 (list (forever (set! n (+ n 1)) (when (= n 3) (stop n)))
       (forever (leave 'left))
       (forever (abort-when #t 'tool))
       (count-to 5)
       (quietly (stop 1))
       (forever (stop (quietly (stop 2))))
       (syntax-parameterize ((stop (syntax-rules () ((_ value) (list 'mine value)))))
         (list (stop 1) (leave 2) (abort-when #t 3)))))
(newline)
"""

PLACES = """
(define-library (places)
  (export counter next! total answer (rename counter tally))
  (import (scheme base)
          (srfi 211 explicit-renaming)
          (srfi 211 identifier-syntax)
          (srfi 211 variable-transformer))
  (begin
    (define cell (vector 0))
    (define-syntax counter
      (identifier-syntax
       (_ (vector-ref cell 0))
       ((set! _ value) (vector-set! cell 0 value))))
    (define-syntax next!
      (identifier-syntax (begin (set! counter (+ counter 1)) counter)))
    (define-syntax total
      (make-variable-transformer
       (er-macro-transformer
        (lambda (form rename compare)
          (cond ((identifier? form)
                 (list (rename 'vector-ref) (rename 'cell) 0))
                ((compare (car form) (rename 'set!))
                 (list (rename 'vector-set!) (rename 'cell) 0 (car (cddr form))))
                (else (cons (rename 'list) (cdr form))))))))
    (define-syntax answer
      (er-macro-transformer
       (lambda (form rename compare)
         (if (identifier? form) 42 (cons (rename 'list) (cdr form))))))))
"""

PLACES_PROGRAM = """
(import (scheme base) (scheme write) (places))
(set! counter 10)
(write
 (list counter next! next! tally
       (begin (set! tally 1) counter)
       (begin (set! total 7) total)
       (total 1 2)
       answer
       (answer 3)))
(newline)
"""

# A library whose keywords' transformers are the values of expressions, and
# that exports a procedure returning one.
MAKERS = """
(define-library (makers)
  (export constant-transformer seven chosen settable (rename make-er er))
  (import (scheme base)
          (srfi 211 explicit-renaming)
          (srfi 211 variable-transformer))
  (begin
    (define make-er er-macro-transformer)
    (define (constant-transformer value)
      (er-macro-transformer
       (lambda (form rename compare) (list (rename 'quote) value))))
    (define-syntax seven (constant-transformer 7))
    (define-syntax chosen
      (let ((transformers (list (constant-transformer 'first)
                                (constant-transformer 'second))))
        (cadr transformers)))
    (define quoting
      (make-er (lambda (form rename compare) (list (rename 'quote) form))))
    (define-syntax settable (make-variable-transformer quoting))))
"""

MAKERS_PROGRAM = """
(import (scheme base) (scheme write) (makers))
(define-syntax nine (constant-transformer 9))
(define-syntax ten (er (lambda (form rename compare) 10)))
(write (list (seven) (chosen) (set! settable 1) (nine) (ten)
             (let-syntax ((local (constant-transformer 'local))) (local))))
(newline)
"""

STREAMS = """
(define-library (streams)
  (export numbers yield-each (rename yield emit))
  (import (scheme base) (srfi 190))
  (begin
    (define-coroutine-generator (numbers n)
      (do ((i 0 (+ i 1)))
          ((= i n))
        (yield i)))
    (define-syntax yield-each
      (syntax-rules () ((_ items) (for-each yield items))))))
"""

STREAMS_PROGRAM = """
(import (scheme base) (scheme write) (srfi 158) (srfi 190) (streams))
(write
 (list (generator->list (numbers 3))
       (generator->list
        (coroutine-generator
          (yield-each '(a b))
          (emit 'c)
          (yield 'd)))))
(newline)
"""

# The first example of SRFI 139, as the document has it.
ABORT_EXAMPLE = """
 (import (scheme base)
         (scheme write)
         (srfi 139))

 (define-syntax-parameter abort
   (syntax-rules ()
     ((_ . _)
      (syntax-error "abort used outside of a loop"))))

 (define-syntax forever
   (syntax-rules ()
     ((forever body1 body2 ...)
      (call-with-current-continuation
       (lambda (escape)
  	 (syntax-parameterize
	     ((abort
	      (syntax-rules ()
	        ((abort value (... ...))
	 	 (escape value (... ...))))))
	   (let loop ()
 	     body1 body2 ... (loop))))))))

 (define i 0)
 (forever
   (display i)
   (newline)
   (set! i (+ 1 i))
   (when (= i 10)
     (abort)))
"""

# The second, with calls of `product` where the document has an ellipsis.
RETURN_EXAMPLE = """
 (import (scheme base)
         (scheme write)
         (srfi 1)
         (srfi 139))

 (define-syntax-parameter return
   (syntax-rules ()
     ((_ . _)
      (syntax-error "return used outside of a lambda^"))))

 (define-syntax lambda^
   (syntax-rules ()
     ((lambda^ formals body1 body2 ...)
      (lambda formals
        (call-with-current-continuation
         (lambda (escape)
          (syntax-parameterize
              ((return
                (syntax-rules ()
                  ((return value (... ...))
                   (escape value (... ...))))))
            body1 body2 ...)))))))

 (define product
   (lambda^ (list)
     (fold (lambda (n o)
             (if (zero? n)
                 (return 0)
                 (* n o)))
           1 list)))

 (display (product '(1 2 3 4)))
 (newline)
 (display (product '(1 2 0 4)))
 (newline)
"""

# The example of SRFI 211's second note on explicit renaming, as the document
# has it. `exit` is the name it uses, so a `loop` whose symbol isn't the one
# in the template of `foo` ends the program with status 42.
LOOP_EXAMPLE = """
    (import (scheme base) (scheme write) (srfi 211 explicit-renaming))

    (define-syntax loop
      (er-macro-transformer
        (lambda (x r c)
          (let ((body (cdr x)))
            `(,(r 'call-with-current-continuation)
              (,(r 'lambda) (exit)
               (,(r 'let) ,(r 'f) () ,@body (,(r 'f)))))))))

    (define-syntax foo
      (syntax-rules ()
        ((foo x) (loop (exit x)))))

    (write (foo 42))
    (newline)
    (write (let ((exit 42))
             (foo exit)))
    (newline)
"""


class MacroLibraryTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.lib = self.root / "lib"
        self.build = self.root / "build"
        (self.lib / "loop").mkdir(parents=True)
        (self.lib / "loops.sld").write_text(LOOPS, "utf8")
        (self.lib / "loop" / "tools.sld").write_text(LOOP_TOOLS, "utf8")
        (self.lib / "places.sld").write_text(PLACES, "utf8")
        (self.lib / "streams.sld").write_text(STREAMS, "utf8")
        (self.lib / "makers.sld").write_text(MAKERS, "utf8")

    def run_program(self, source, check=True):
        program = self.root / "program.scm"
        program.write_text(source, "utf8")
        env = {
            name: value
            for name, value in os.environ.items()
            if not name.startswith("OCOTILLO_") and name not in ("AKKU_ENV", "R7RS_PATH")
        }
        result = subprocess.run(
            [sys.executable, "-m", "ocotillo", "--library-path", str(self.lib),
             "--build-dir", str(self.build), str(program)],
            env=env,
            text=True,
            capture_output=True,
        )
        if check:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def run_twice(self, source, *modules):
        """The program's output, the same from compiled and from loaded libraries."""
        first = self.run_program(source).stdout
        manifests = [self.build / ".manifest" / f"{module}.json" for module in modules]
        compiled = [manifest.stat().st_mtime_ns for manifest in manifests]
        second = self.run_program(source).stdout
        # The second run compiled nothing.
        self.assertEqual([manifest.stat().st_mtime_ns for manifest in manifests], compiled)
        self.assertEqual(first, second)
        return first

    def test_low_level_templates_keep_their_lexical_bindings_on_reload(self):
        (self.lib / "singletons.sld").write_text("""
            (define-library (singletons)
              (export singleton matches? private via-local define-getter)
              (import (scheme base) (srfi 211 low-level))
              (begin
                (define (list-id) #'list)
                (define private 10)
                (define (helper)
                  (define-syntax bind-hidden (syntax-rules () ((_) (define hidden 4))))
                  (bind-hidden)
                  (let-syntax ((local (lambda (_) #'private))) #'(local)))
                (define-syntax via-local (lambda (_) (helper)))
                (define-syntax define-getter
                  (lambda (form)
                    (list #'define-syntax (cadr form) #'(syntax-rules () ((_) private)))))
                (define-syntax singleton
                  (lambda (form) (cons (list-id) (cdr (unwrap-syntax form)))))
                (define-syntax matches?
                  (lambda (form) (free-identifier=? (cadr form) #'private)))))
        """, "utf8")
        result = self.run_twice("""
            (import (scheme base) (scheme write)
                    (rename (singletons) (private renamed)))
            (define private 10)
            (write (let ((list #f) (x 42)) (singleton x)))
            (write (matches? renamed))
            (write (matches? private))
            (define-getter get)
            (write (list (via-local) (get)))
        """, "singletons")
        self.assertEqual(result, "(42)#t#f(10 10)")

    def test_a_syntax_parameter_across_libraries(self):
        self.assertEqual(
            self.run_twice(LOOPS_PROGRAM, "loops", "loop_tools"),
            "(3 left tool 5 (ignored 1) (ignored 2) ((mine 1) (mine 2) (mine 3)))\n",
        )

    def test_a_syntax_parameters_own_transformer_across_libraries(self):
        program = "(import (scheme base) (rename (loops) (abort stop)))\n(stop 1)\n"
        for _ in range(2):
            result = self.run_program(program, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("abort used outside of a loop", result.stderr)

    def test_identifier_macros_and_variable_transformers_across_libraries(self):
        self.assertEqual(
            self.run_twice(PLACES_PROGRAM, "places"),
            "(10 11 12 12 1 7 (1 2) 42 (3))\n",
        )

    def test_transformers_that_are_values_across_libraries(self):
        self.assertEqual(
            self.run_twice(MAKERS_PROGRAM, "makers"),
            "(7 second (set! settable 1) 9 10 local)\n",
        )

    def test_coroutine_generators_across_libraries(self):
        self.assertEqual(
            self.run_twice(STREAMS_PROGRAM, "streams", "srfi190"),
            "((0 1 2) (a b c d))\n",
        )

    def test_the_examples_of_srfi_139(self):
        self.assertEqual(
            self.run_program(ABORT_EXAMPLE).stdout, "".join(f"{i}\n" for i in range(10))
        )
        self.assertEqual(self.run_program(RETURN_EXAMPLE).stdout, "24\n0\n")

    def test_the_explicit_renaming_example_of_srfi_211(self):
        result = self.run_program(LOOP_EXAMPLE, check=False)
        self.assertEqual((result.returncode, result.stdout), (0, "42\n42\n"), result.stderr)


if __name__ == "__main__":
    unittest.main()
