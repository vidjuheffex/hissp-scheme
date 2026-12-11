"""Export inventories and canonical binding checks for new adopted libraries."""

import unittest

from ocotillo import libraries


GENERATOR_EXPORTS = set("""
generator circular-generator make-iota-generator make-range-generator
make-coroutine-generator list->generator vector->generator
reverse-vector->generator string->generator bytevector->generator
make-for-each-generator make-unfold-generator gcons* gappend gcombine
gfilter gremove gtake gdrop gtake-while gdrop-while gflatten ggroup
gmerge gmap gstate-filter gdelete gdelete-neighbor-dups gindex gselect
generator->list generator->reverse-list generator->vector generator->vector!
generator->string generator-fold generator-map->list generator-for-each
generator-find generator-count generator-any generator-every generator-unfold
make-accumulator count-accumulator list-accumulator reverse-list-accumulator
vector-accumulator reverse-vector-accumulator vector-accumulator!
string-accumulator bytevector-accumulator bytevector-accumulator!
sum-accumulator product-accumulator
""".split())

QUEUE_EXPORTS = set("""
make-list-queue list-queue list-queue-copy list-queue-unfold
list-queue-unfold-right list-queue? list-queue-empty? list-queue-front
list-queue-back list-queue-list list-queue-first-last list-queue-add-front!
list-queue-add-back! list-queue-remove-front! list-queue-remove-back!
list-queue-remove-all! list-queue-set-list! list-queue-append
list-queue-append! list-queue-concatenate list-queue-map list-queue-map!
list-queue-for-each
""".split())

BYTEVECTOR_EXPORTS = set("""
bytevector bytevector-append bytevector? make-bytevector bytevector-length bytevector=? bytevector-fill!
bytevector-copy bytevector-copy! bytevector-u8-ref bytevector-u8-set!
bytevector-s8-ref bytevector-s8-set! bytevector-uint-ref bytevector-sint-ref
bytevector-uint-set! bytevector-sint-set! bytevector->u8-list u8-list->bytevector
bytevector->uint-list bytevector->sint-list uint-list->bytevector sint-list->bytevector
bytevector-u16-ref bytevector-s16-ref bytevector-u16-set! bytevector-s16-set!
bytevector-u16-native-ref bytevector-s16-native-ref bytevector-u16-native-set!
bytevector-s16-native-set! bytevector-u32-ref bytevector-s32-ref bytevector-u32-set!
bytevector-s32-set! bytevector-u32-native-ref bytevector-s32-native-ref
bytevector-u32-native-set! bytevector-s32-native-set! bytevector-u64-ref
bytevector-s64-ref bytevector-u64-set! bytevector-s64-set! bytevector-u64-native-ref
bytevector-s64-native-ref bytevector-u64-native-set! bytevector-s64-native-set!
bytevector-ieee-single-ref bytevector-ieee-single-set! bytevector-ieee-single-native-ref
bytevector-ieee-single-native-set! bytevector-ieee-double-ref bytevector-ieee-double-set!
bytevector-ieee-double-native-ref bytevector-ieee-double-native-set!
string->utf8 utf8->string string->utf16 string->utf32 utf16->string utf32->string
""".split())
BYTEVECTOR_EXPORTS.add("native-endianness")


class SchemeAdoptedExportsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = libraries.load(("scheme", "base")).__scheme_exports__
        cls.srfi158 = libraries.load(("srfi", 158)).__scheme_exports__
        cls.generator = libraries.load(("scheme", "generator")).__scheme_exports__
        cls.queue = libraries.load(("scheme", "list-queue")).__scheme_exports__
        cls.bytevector = libraries.load(("scheme", "bytevector")).__scheme_exports__
        cls.u8 = libraries.load(("scheme", "vector", "u8")).__scheme_exports__

    def test_exact_export_inventories(self):
        self.assertEqual(set(self.generator), GENERATOR_EXPORTS)
        self.assertEqual(set(self.srfi158), GENERATOR_EXPORTS)
        self.assertEqual(set(self.queue), QUEUE_EXPORTS)
        self.assertEqual(set(self.bytevector), BYTEVECTOR_EXPORTS)

    def test_generator_is_exact_srfi_158_facade(self):
        for name, binding in self.generator.items():
            with self.subTest(name=name):
                self.assertIs(binding, self.srfi158[name])

    def test_bytevector_reuses_base_and_u8_bindings(self):
        for name in (
            "bytevector",
            "bytevector?",
            "make-bytevector",
            "bytevector-length",
            "bytevector-u8-ref",
            "bytevector-u8-set!",
            "bytevector-copy",
            "bytevector-copy!",
            "bytevector-append",
            "utf8->string",
            "string->utf8",
        ):
            with self.subTest(name=name):
                self.assertIs(self.bytevector[name], self.base[name])
        self.assertIs(self.bytevector["bytevector?"], self.base["bytevector?"])
        self.assertIs(self.bytevector["bytevector-copy!"], self.base["bytevector-copy!"])

    def test_import_modifiers_resolve_facade_bindings(self):
        from ocotillo.lang.module import Session

        session = Session()
        session.run(
            "(import (scheme base) (scheme vector u8) "
            "(only (scheme generator) generator->list make-range-generator) "
            "(prefix (scheme list-queue) q-) "
            "(rename (only (scheme bytevector) bytevector-copy!) (bytevector-copy! copy!)))\n"
            "(define q (q-list-queue 1 2))\n"
            "(define q-items (q-list-queue-list q))\n"
            "(define bv (make-bytevector 2 0))\n"
            "(copy! bv 0 (bytevector 7 8))"
        )
        from ocotillo import names
        from ocotillo.runtime.pairs import list_to_py

        self.assertEqual(list_to_py(session.env[names.munge("q-items")])[0], [1, 2])
        self.assertEqual(list(session.env["bv"]), [7, 8])

    def test_facades_do_not_leak_base_names(self):
        for facade in (self.generator, self.queue, self.bytevector):
            for name in ("+", "display", "call/cc", "make-vector"):
                with self.subTest(facade=facade, name=name):
                    self.assertNotIn(name, facade)


if __name__ == "__main__":
    unittest.main()
