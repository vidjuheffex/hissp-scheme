# SRFI 151

`(srfi 151)` operates on arbitrary-width exact integers. The adopted Tangerine
`(scheme bitwise)` import is available as a thin facade over the same canonical
SRFI-151 bindings; it adds no implementation or state. For example,
`(bit-field #x1234 4 12)` extracts `#x23` and `(bit-count -1)` returns zero.
`bit-field-reverse` reverses all bits in the selected fixed-width field,
including leading zeros, while preserving bits outside it; e.g.
`(bit-field-reverse 6 0 3)` returns `3`. The padding defect is corrected and
focused coverage includes dense/sparse, signed, offset, empty, and wide fields.
The 39-name SRFI-151 declaration and facade inventories are checked against the
selected API, along with canonical binding identity and import modifiers.
