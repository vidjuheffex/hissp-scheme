# SRFI 132

`(srfi 132)` provides `list-sort`, `vector-sort`, `vector-sort!`, merging,
neighbor-duplicate deletion, median finding, and selection. Sorting is backed
by Python's Timsort through
`ocotillo/runtime/srfi132_runtime.py`; Timsort is stable, so every sort is
stable and the `stable` variants are aliases. Destructive vector sorts follow
SRFI-132's comparator-first argument order, with optional start/end bounds after
the vector. `vector-find-median`, `vector-select!`, and `vector-separate!` use
deterministic median-of-medians selection with worst-case O(n) comparator work;
`vector-find-median!` sorts the input and remains O(n log n). The adopted
`(scheme sort)` re-exports the 22 declared SRFI-132 names.
