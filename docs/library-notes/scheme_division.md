# (scheme division)

`(scheme division)` provides SRFI 141's six three-procedure families:
`floor`, `ceiling`, `truncate`, `round`, `euclidean`, and `balanced`, each with
`/`, `-quotient`, and `-remainder` forms. Floor and truncate forms retain the
canonical `(scheme base)` bindings. Operands supported here are exact integers
and finite inexact integral floats; complex numbers and non-integral rationals
are rejected. Inexact operands generally produce inexact results, except an
exact zero numerator whose result is provably unaffected. `balanced/` follows
SRFI 141's half-open remainder range, including its directional tie behavior;
`round/` instead breaks ties by an even quotient.
