# Binding inspection (experimental)

The source-only inspector is a first step toward editor integration. It does
not run the program, expand user macros, initialize imported Scheme libraries,
or import the Python modules it examines.

```sh
ocotillo inspect main.scm 4 3
```

The last two arguments are one-based line and Unicode code-point column.
For an unsaved buffer, pipe its text into the command with `--stdin`.
The file path still determines the project's library search paths. Explicit
`--library-path DIR` arguments work as in the normal command.

The command returns JSON containing:

- The written name, occurrence range, scope and role (definition, reference, write or export).
- The library or module supplying an import and its exact import-set range.
  This remains distinct from the original binding of a re-export.
- The binding's definition location, signature and documentation, when available.
- A written initializer/implementation chain for direct aliases, not a claim
  about their current runtime values. A Scheme alias of a Python function
  has its own Scheme binding identity.
- Other written occurrences of the same binding in the current buffer.
- A status of resolved, declared (e.g. an export with no known definition),
  unresolved, not-analyzed, or no-identifier, plus reader/import diagnostics.

All ranges are half-open; offsets and columns count Unicode code points,
not UTF-8 bytes or LSP's UTF-16 code units.

```scheme
(import (scheme base) (concurrency futures))
(define job (future (+ 1 2)))
(touch job)
(let ((touch display))
  (touch "local"))
```

The first `touch` points to the library's Scheme definition, its import
range and documentation. The second points to the local let binding.
With the dot syntax enabled, Python module attributes can resolve to Python
source; builtin math functions and methods on literal builtin receivers
can supply documentation without a source location.

The Python API is `ocotillo.lang.inspection.inspect_source(path, line, column, text=...)`.
An editor can construct an `Inspector` for a source snapshot and call its
`at` method for multiple positions.

## Scope of the prototype

This reuses Ocotillo's reader, import-set transformations and library lookup,
but is not yet compiler-backed macro analysis. It handles direct definitions,
nested import transformations, re-exports, procedure formals, ordinary let
forms, selected derived syntax, direct aliases and written record bindings.
The reader retains a partial last list when input is incomplete. Resolution
reflects the written declarations; it does not account for arbitrary macros
that introduce or change bindings, all forward global references, conditional
library declarations, quasiquote templates, or every Scheme binding form.
Unknown macro operands are left unanalyzed. A known declaration is not proof
that a program would run successfully.

Python information comes from ordinary .py/.pyi files and selected builtin
modules already used by the interpreter. Dynamic attributes, decorators,
arbitrary native extensions, Python import hooks and runtime modifications
are not evaluated. Only literal builtin method receivers are resolved.
Installed library-path providers that require executing Python are not loaded;
pass their directories explicitly. Inspection does not change the interpreter's
library settings or populate its Scheme build cache.

This is the semantic inspection interface, not an LSP server yet. Its ranges
and import metadata are intended for highlighting and concise hover/echo-area
documentation. Full hygienic macro provenance and editor protocol integration
are separate work.
