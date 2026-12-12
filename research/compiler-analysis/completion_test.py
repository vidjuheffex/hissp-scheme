"""Compiler-backed completion through the real LSP transport."""

from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from lsp_test import Client
from ocotillo.lang.completion import complete
from ocotillo.lang.read import IncompleteInput, SourceReader, SyntaxSourceReader
from ocotillo.lang.source_cache import SourceCache
from ocotillo.lsp.server import Server


def marked(source):
    """Use a fixture-only marker to describe a UTF-16 completion cursor."""
    offset = source.index("¦")
    assert source.count("¦") == 1
    text = source.replace("¦", "")
    line = text.count("\n", 0, offset)
    prefix = text[text.rfind("\n", 0, offset) + 1:offset]
    return text, {"line": line, "character": len(prefix.encode("utf-16-le")) // 2}


class CompletionTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.path = self.root / "main.scm"
        self.cache = SourceCache()

    def candidates(self, source, **options):
        text, position = marked(source)
        response = complete({
            "path": str(self.path), "text": text,
            "completion": position, **options,
        }, source_cache=self.cache)["completion"]
        return {item["label"]: item for item in response["items"]}

    def test_actual_imports_and_incomplete_application(self):
        items = self.candidates(
            "(import (scheme base) (concurrency futures))\n(tou¦"
        )
        self.assertEqual(set(items), {"touch"})
        self.assertEqual(items["touch"]["kind"], 3)
        self.assertIn("await", items["touch"]["detail"])
        self.assertIn("Alias of", items["touch"]["documentation"]["value"])
        self.assertEqual(items["touch"]["textEdit"], {
            "range": {"start": {"line": 1, "character": 1},
                      "end": {"line": 1, "character": 4}},
            "newText": "touch",
        })

    def test_only_except_prefix_rename_reexports_actual_names(self):
        self.root.joinpath("helper.sld").write_text(
            "(define-library (helper) (export (rename touch wait-now)) "
            "(import (only (concurrency futures) touch)))",
            encoding="utf-8",
        )
        items = self.candidates(
            "(import (scheme base) (prefix (only (helper) wait-now) f:))\n(f:wa¦"
        )
        self.assertEqual(set(items), {"f:wait-now"})
        self.assertEqual(items["f:wait-now"]["kind"], 3)
        self.assertEqual(set(self.candidates(
            "(import (scheme base) (rename (except (concurrency futures) touch) "
            "(await wait-for)))\n(wai¦"
        )), {"wait-for"})
        self.assertFalse(self.candidates(
            "(import (scheme base) (only (concurrency futures) future))\n(tou¦"
        ))

    def test_parallel_and_sequential_let_have_different_initializer_scope(self):
        prefix = "(import (scheme base))\n(define abc-outer 1)\n"
        parallel = self.candidates(prefix + "(let ((abc-local 2) (y abc-¦)) y)")
        sequential = self.candidates(prefix + "(let* ((abc-local 2) (y abc-¦)) y)")
        self.assertEqual(set(parallel), {"abc-outer"})
        self.assertEqual(set(sequential), {"abc-outer", "abc-local"})

    def test_lambda_internal_definition_and_nested_incomplete_lists(self):
        items = self.candidates("""(import (scheme base))
(define (calculate input-value)
  (define intermediate 5)
  (let ((index 1))
    (+ in¦""")
        self.assertEqual(
            {label for label, item in items.items() if item["detail"] == "local binding"},
            {"input-value", "intermediate", "index"},
        )
        self.assertIn("integer?", items)
        self.assertIn("inexact", items)
        self.assertEqual(items["input-value"]["detail"], "local binding")

    def test_letrec_initializers_and_current_procedure_use_actual_bindings(self):
        prefix = "(import (scheme base))\n"
        for form in ("letrec", "letrec*"):
            with self.subTest(form=form):
                items = self.candidates(prefix + f"({form} ((abc-a (lambda () abc-¦)) (abc-b 42)) abc-a)")
                self.assertEqual(set(items), {"abc-a", "abc-b"})
        items = self.candidates(prefix + "(define (abc-recursive n) (abc-re¦")
        self.assertEqual(set(items), {"abc-recursive"})

    def test_shadowing_keeps_only_the_innermost_binding(self):
        items = self.candidates(
            "(import (scheme base) (concurrency futures))\n"
            "(let ((touch 42)) (tou¦"
        )
        self.assertEqual(set(items), {"touch"})
        self.assertEqual(items["touch"]["kind"], 6)
        self.assertEqual(items["touch"]["detail"], "local binding")

    def test_macro_hygiene_and_duplicated_argument_contexts(self):
        items = self.candidates("""(import (scheme base))
(define (visible x) x)
(define-syntax inside
  (syntax-rules () ((_ expr) (let ((hidden-temporary 1)) expr))))
(inside (vis¦""")
        self.assertEqual(set(items), {"visible"})
        hidden = self.candidates("""(import (scheme base))
(define-syntax inside
  (syntax-rules () ((_ expr) (let ((hidden-temporary 1)) expr))))
(inside (hid¦""")
        self.assertFalse(hidden)
        # The same written argument has different local variables in the
        # two expansion contexts. Neither generated name is writable here.
        items = self.candidates("""(import (scheme base))
(define (visible x) x)
(define-syntax twice
  (syntax-rules () ((_ expr) (list (let ((hidden 1)) expr)
                                  (let ((hidden 2)) expr)))))
(twice (vis¦""")
        self.assertEqual(set(items), {"visible"})

    def test_python_imported_names_and_module_access_without_execution(self):
        self.root.joinpath("helper.py").write_text(
            'from pathlib import Path\nPath(__file__).with_suffix(".ran").touch()\n'
            'def add_one(value: int) -> int:\n    """Adds one."""\n    return value + 1\n',
            encoding="utf-8",
        )
        items = self.candidates(
            "(import (scheme base) (prefix helper py-))\n(py-ad¦"
        )
        self.assertEqual(set(items), {"py-add-one"})
        self.assertEqual(items["py-add-one"]["kind"], 3)
        self.assertEqual(items["py-add-one"]["detail"], "add_one(value: int) -> int")
        self.assertIn("Adds one.", items["py-add-one"]["documentation"]["value"])
        items = self.candidates(
            "(import (scheme base) (scheme python))\n(helper..add_¦"
        )
        self.assertEqual(set(items), {"helper..add_one"})
        self.assertFalse(self.root.joinpath("helper.ran").exists())
        self.assertIn("math..floor", self.candidates(
            "(import (scheme base) (scheme python))\n(math..fl¦"
        ))
        self.assertFalse(self.candidates("(import (scheme base))\n(math..fl¦"))

    def test_no_completion_in_non_expression_data_and_binding_names(self):
        prefix = "(import (scheme base) (concurrency futures))\n"
        for expression in (
            "; tou¦", "#| tou¦ |#", '"tou¦"', "'tou¦", "'(tou¦)",
            "#; (tou¦)", "(let ((tou¦ 1)) 2)", "(define tou¦ 1)",
            "(define (tou¦ x) x)", "(let ((|tou¦| 1)) 2)",
            "(define-syntax opaque (lambda (x) x))\n(opaque tou¦)",
        ):
            with self.subTest(expression=expression):
                self.assertFalse(self.candidates(prefix + expression))

    def test_original_token_range_includes_suffix_and_utf16_offsets(self):
        items = self.candidates(
            '(import (scheme base) (concurrency futures))\n(list "😀" tou¦ch)'
        )
        self.assertEqual(set(items), {"touch"})
        self.assertEqual(items["touch"]["textEdit"], {
            "range": {"start": {"line": 1, "character": 11},
                      "end": {"line": 1, "character": 16}},
            "newText": "touch",
        })

    def test_empty_prefix_is_bounded_and_existing_reader_still_rejects_eof(self):
        text, position = marked("(import (scheme base))\n(¦")
        result = complete({"path": str(self.path), "text": text,
                           "completion": position}, source_cache=self.cache)
        self.assertGreater(len(result["completion"]["items"]), 0)
        self.assertLessEqual(len(result["completion"]["items"]), 200)
        self.assertTrue(result["completion"]["isIncomplete"])
        for reader in (SourceReader, SyntaxSourceReader):
            with self.assertRaises(IncompleteInput):
                list(reader("(unfinished"))


class LSPCompletionTests(unittest.TestCase):
    def test_stdio_completion_and_hover_keep_separate_snapshots(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            uri = (root / "main.scm").as_uri()
            client = Client(root)
            try:
                response = client.request("initialize", {"capabilities": {}})
                self.assertIn("completionProvider", response["capabilities"])
                client.notify("initialized", {})
                source, position = marked(
                    "(import (scheme base) (concurrency futures))\n(tou¦"
                )
                client.notify("textDocument/didOpen", {"textDocument": {
                    "uri": uri, "languageId": "scheme", "version": 1, "text": source,
                }})
                params = {"textDocument": {"uri": uri}, "position": position}
                result = client.request("textDocument/completion", params)
                self.assertEqual([item["label"] for item in result["items"]], ["touch"])
                source = source + "ch 1)"
                client.notify("textDocument/didChange", {
                    "textDocument": {"uri": uri, "version": 2},
                    "contentChanges": [{"text": source}],
                })
                hover = client.request("textDocument/hover", {
                    "textDocument": {"uri": uri},
                    "position": {"line": 1, "character": 2},
                })
                self.assertIn("Alias of", hover["contents"]["value"])
                self.assertNotIn("ocotillo-completion-probe", hover["contents"]["value"])
            finally:
                client.close()

    def test_completion_cache_reuses_worker_result_and_invalidates_on_edit(self):
        with TemporaryDirectory() as directory:
            path = str(Path(directory).resolve() / "main.scm")
            server = Server()
            try:
                uri = Path(path).as_uri()
                source, position = marked("(import (scheme base) (concurrency futures))\n(tou¦")
                server.put(path, uri, source, 1)
                result = server.completion(path, position)
                requests = server.worker.requests
                self.assertIs(result, server.completion(path, position))
                self.assertEqual(server.worker.requests, requests)
                new, pos = marked("(import (scheme base))\n(tou¦")
                server.put(path, uri, new, 2)
                self.assertFalse(server.completion(path, pos)["items"])
                self.assertEqual(server.worker.requests, requests + 1)
            finally:
                server.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
