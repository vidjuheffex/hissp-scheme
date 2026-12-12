"""Source-preserving compilation of included forms, without a debugger."""

import traceback
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from ocotillo.lang.module import Session


class IncludedSourcesTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.script = self.root / "main.scm"

    def write(self, path, text):
        file = self.root / path
        file.write_text(text, encoding="utf8")
        return file

    def session(self, *, source_locations=True):
        return Session({"__name__": "included_sources_test"}, filename=str(self.script),
                       source_locations=source_locations)

    def test_nested_top_level_includes_and_traceback(self):
        first = self.write("first.scm", "\n(include \"second.scm\")\n"
                           "(define (first x)\n  (+ x 1))\n")
        second = self.write("second.scm", "\n\n(define (second x)\n  (car x))\n")
        program = "(import (scheme base))\n(include \"first.scm\")\n"
        session = self.session()
        session.run(program)
        env = session.env
        self.assertEqual(env["first"](5), 6)
        for name, path in (("first", first), ("second", second)):
            code = env[name].__code__
            self.assertEqual(code.co_filename, str(path))
            self.assertIn(4, {line for _, _, line in code.co_lines()})
        try:
            env["second"](7)
        except TypeError as error:
            frame = traceback.extract_tb(error.__traceback__)[-1]
            scheme = [frame for frame in traceback.extract_tb(error.__traceback__)
                      if frame.filename == str(second)]
            self.assertTrue(scheme, frame)
            self.assertEqual(scheme[-1].lineno, 4)
        else:
            self.fail("expected car to reject an integer")

        normal = self.session(source_locations=False)
        normal.run(program)
        self.assertEqual(normal.env["first"](5), 6)
        self.assertEqual(normal.env["first"].__code__.co_filename, str(self.script))

    def test_foreign_body_lines_do_not_become_owner_lines(self):
        self.write("body.scm", "\n" * 40 + "(+ x 2)\n")
        session = self.session()
        session.run("(import (scheme base))\n(define (f x)\n  (include \"body.scm\"))\n")
        f = session.env["f"]
        self.assertEqual(f(4), 6)
        self.assertEqual(f.__code__.co_filename, str(self.script))
        self.assertNotIn(41, {line for _, _, line in f.__code__.co_lines()})

    def test_expansion_error_uses_the_included_source(self):
        broken = self.write("broken.scm", "\n\n(define (bad x)\n  (if))\n")
        session = self.session()
        with self.assertRaises(SyntaxError) as caught:
            session.run("(import (scheme base))\n(include \"broken.scm\")\n")
        self.assertEqual(caught.exception.filename, str(broken))
        self.assertEqual(caught.exception.lineno, 4)


if __name__ == "__main__":
    unittest.main()
