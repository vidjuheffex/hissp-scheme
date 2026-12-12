# Research: use the compiler as the semantic engine

**Research only. Do not merge.** This experiment does not change the
compiler, the public CLI, or PR #21. It is intended to answer the first
architecture question before designing an editor backend.

Can the existing expander resolve declarations, lexical variables, renamed
imports, and hygienic declarative macros without evaluating application code?

The probe drives the actual Expander and stages its declaration IR into
ModuleEnv. It supplies opaque values, not runtime values, and controlled
in-memory import providers. The compiler's real import installation and
export registration operate on those providers. The actual reader,
scope resolution, syntax-rules expander and IR are unchanged.

Only controlled fixtures are tested. The test harness patches execution,
procedural macro calls and dynamic library discovery to stop; it is **not**
a sandbox or a general safe analyzer. Disabling an evaluator alone would
not suffice: Python attribute optimization can invoke dynamic accessors,
procedural macros call procedures, and conditional library discovery may
import Python. A production analysis driver needs explicit effect boundaries
and resource limits, not test monkeypatches.

Tests cover parallel/sequential let, recursive/internal definitions,
macro-generated lexical binders, hygiene across library boundaries,
nested import transforms and literal identity, Python access IR, local
declarative macros, and refusing procedural macro execution. One test
demonstrates the remaining source provenance problem: interned symbols
cannot distinguish written occurrences, even though IR variable identity
is already correct.

Not tested: arbitrary bundled/installed libraries, incomplete buffers,
mapping individual identifier spans through expansions, procedural macro
analysis, performance, or editor protocols. These require design decisions.

Run from the checkout:

```sh
uv run --locked python research/compiler-analysis/probe.py
```
