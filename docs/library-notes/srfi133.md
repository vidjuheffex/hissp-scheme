# SRFI 133

`(srfi 133)` provides the complete 43-procedure ordinary-vector interface;
`(scheme vector)` is an exact thin re-export with the same procedure objects.
Shared R7RS-small operations retain their canonical `(scheme base)` bindings,
including string conversions using Scheme characters. Ordinary vectors use
Python lists, while Scheme lists use pairs and typed numeric vectors use
separate storage. The added operations include multi-seed unfolds, folds,
searches, cumulative mapping, stable partition (returning a vector and count),
and range/reverse conversions and mutation. Traversal helpers use iterative
Python loops; copies are shallow and overlapping copies preserve the source.
The contracts follow the [final specification and incorporated errata through
2024-01-26](https://srfi.schemers.org/srfi-133/srfi-133.html).

Existing base procedures retain their generally
permissive argument checking (except `vector-copy!` now checks bounds to avoid
resizing a vector); new operations diagnose common range/type errors, not
all erroneous callback behavior.
