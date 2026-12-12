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

## Provenance experiment

The research branch reuses the reader-only changes from draft #21; the existing scope and macro expansion implementation remains unchanged. `provenance.py` tests fresh compiler-only occurrence carriers and an identity side table. A research-only transcriber allocates separate but equal aliases with the same hygiene mark. The normal runtime reader and symbols are not replaced. It intercepts syntax-to-data conversion to restore interned symbols and retains parsed macro objects instead of round-tripping through the execution cache's encoding. This is deliberately a proof of concept, not a proposed production representation.

The experiment explicitly tests ambiguous source-to-binding relationships, including macro duplication. It also demonstrates provenance losses at the existing template alias cache and procedural transformer seal. A source span is not a binding identity, and the editor index cannot be a one-to-one map. Procedural macros, incomplete buffers, full expansion traces, and arbitrary source files remain outside this controlled spike.


## Explicit identifier representation (research revision)

Instead of fresh runtime Symbol instances, this revision introduces an opt-in `SyntaxSourceReader` returning `WrittenIdentifier(symbol, span)` for identifier tokens. The ordinary reader and runtime Symbol class are unchanged. The expander and syntax layer recognize that representation, use the existing binding keys and hygiene marks, and make occurrence-sensitive alias/sealing cache entries for annotated syntax. Quotation and encoding strip the metadata before data or executable Python is produced. The driver still intercepts declaration staging and retains parsed macros; this is not a production analyzer. The existing compile pipeline defaults to the ordinary reader. The fixed execution fixture exercises both readers, and CI runs the ordinary existing regression suites.

This is an architectural candidate, not a merge proposal. Includes, syntax objects serialized through cache loads, generated names, datum-label reference positions, effect-free library discovery, arbitrary procedural transformers, incomplete-buffer recovery, resource bounds, and editor protocol integration remain separate work. The annotated execution fixture is deliberately limited; it does not establish equivalence for every procedural macro's object-identity observations.


## Real project analysis (research revision)

`ocotillo.lang.analysis.ProjectAnalysis` drives the existing expander over actual source dependencies, using the compiler's import-plan, installation and export-registration machinery with inert metadata modules. Source-only library discovery skips executable package providers, Python names and signatures are collected from source, and declaration IR is staged without using the emitter. There is no independent implementation of `let`, lexical scope or hygiene. `WrittenIdentifier` and the expander's observation hooks preserve source and binding identity. Parsed macro objects remain available for declarative expansion. Only explicitly selected compiler-owned procedural transformers are invoked; arbitrary user transformers are kept as syntax but their uses are not expanded. `cond-expand` uses a source-availability callback instead of runtime import discovery. Unknown expansion/imports and incomplete buffers produce diagnostics, with the successfully analyzed prefix retained. This is not a complete analyzer for arbitrary native extensions, compiled-only libraries, dynamic macros or incomplete expressions. It is also not a hostile-input sandbox: a production server needs isolated, killable analysis workers and comprehensive resource limits. The snapshot currently has file-size, file-count and expansion-work limits. Runtime code is not evaluated.

The experimental query interface is:

```sh
uv run --locked python -m ocotillo.lang.analysis path/to/main.scm LINE COLUMN
```

It accepts `--stdin` for an unsaved document and repeatable `--library-path`. Coordinates are one-based Unicode code points. The JSON reports matching bindings, original definitions and initializer targets, import sites, same-file references and partial-analysis diagnostics. Multiple distinct bindings at one written occurrence are represented explicitly. See `project.py` for end-to-end tests against bundled Futures, Fetch, base libraries, Python source metadata, project library paths, includes, hygienic macros, and no-execution boundaries. No public `ocotillo` subcommand or LSP transport is proposed yet; the JSON interface is experimental and not a stable contract.


## LSP prototype

The research branch now accepts `ocotillo lsp` over stdio. With this branch installed in a trusted Python environment (e.g. `uv sync --locked`), the command starts a small editor-independent server. It uses the compiler-backed project analyzer in a separate, reusable Python subprocess, not an application execution session. A five-second default wall timeout, source/expansion limits, and a Linux address-space limit bound many pathological inputs; this is not a security sandbox. Completed snapshots are cached (up to four), and changed buffers invalidate only affected complete snapshots. Opening, closing, saving, and configuration/watch notifications invalidate conservatively. Known disk dependencies are checked on queries. Existing Scheme dependency files can have unsaved overlays. Newly created unsaved library files and Python buffer overlays are not yet discovered. Changes to untracked configuration/new dependencies may need a save, watched-file notification, or restart. There is no concurrent background analysis, incremental synchronization, cancellation, rename, semantic tokens, or project-wide reference search yet. The server returns UTF-16 LSP locations, hover, definition, implementation, same-document references, and document highlights (including the relevant import set). Unsupported expansion and recovered input are described in hover and versioned document diagnostics.

For an experimental Emacs configuration, install the research checkout in its own environment and use its absolute executable path, so Eglot does not select the released Ocotillo by mistake:

```elisp
(with-eval-after-load 'eglot
  (add-to-list 'eglot-server-programs
               '(scheme-mode . ("/absolute/path/to/checkout/.venv/bin/ocotillo" "lsp"))))
```

Open a `.scm` or `.sld` buffer in scheme-mode and run `M-x eglot`. The editor can request documentation, definitions and highlights using ordinary LSP. This is a research-only command, not a supported released API. Existing ordinary execution defaults to the regular reader. The separate performance job compares the pinned release commit with this branch on one Linux runner and one CPython interpreter, alternating processes, checking the generated Python and expected workload answers. Compile timing includes loading definitions after bootstrap; runtime timing is a repeated call of each existing workload's `run`. The macro-heavy synthetic compilation and cold base-library cache timings amplify compilation overhead. CI timing is noisy, not an absolute performance guarantee.


## Performance and caching revision

The worker keeps up to 128 source-input entries (four million source characters in total), matched by exact text, path and reader options. It reuses complete dependency reader graphs and source-only Python metadata, never expanded module environments or bindings. Each snapshot creates fresh lexical state. The main edited buffer and its unsaved dependency overlays are not cached as parsed graphs. The worker is restarted after 32 analyses or a failed/timed-out request, and closed on LSP shutdown. Ordinary compilation uses a nullable binding observer and skips callbacks when no observer is installed. Source locations and preceding documentation no longer copy the entire source prefix/suffix for each definition. File stamps include identity, change time, modification time and size, taken at the actual read rather than after expansion. The cache is intentionally conservative, not incremental semantic compilation. It does not make any stronger claim of sandbox isolation, full Python analysis, or support for concurrent cancellation. The performance job additionally uses the pinned initial LSP commit in a separate environment and compares real hover latency before/after edits in small and generated multi-library projects.


## Completion experiment

The experimental server now advertises `textDocument/completion`. Each request uses a temporary source copy with an identifier probe at the cursor. The existing compiler resolves it in the actual lexical environment; candidates come from visible bindings and the existing import transformations. Only that temporary reader may close up to 64 unfinished lists at EOF. Normal compilation still rejects incomplete input. Results contain the source spelling, kind, signature/detail, documentation, and a UTF-16 replacement range for the whole token. Local shadowing and hygienic macro-generated names are respected; ambiguous expanded occurrences conservatively intersect their binding sets. With `dot-syntax`, explicit `module..attribute` completion uses the existing source-only Python metadata, without importing workspace modules. Unknown procedural macro operands, quoted data, strings/comments, binder names and unrecognized contexts return no speculative candidates. Only simple unescaped identifier tokens and EOF list recovery are supported; general Python receiver-type inference, library-name/import-list completion, snippets and forward-definition suggestions are not implemented. Requests use the reusable worker and its dependency source cache; repeated requests for the same position and unchanged inputs are cached separately from actual document snapshots. A response is capped at 200 items and sets `isIncomplete` if truncated or partial. Editor-side completion can be tested with `M-x completion-at-point` (`C-M-i`) in a managed Scheme buffer.


## Error recovery and diagnostics experiment

The analysis-only reader skips up to 64 stray top-level delimiter tokens and can close up to 64 lists at EOF, with diagnostics at the written error or innermost unmatched opening. It does not repair strings, dotted tails, arbitrary broken datum syntax, or guess missing mandatory expressions. Complete dependencies use the strict reader. The analysis expander can recover at expression boundaries using inert placeholder IR, so later siblings in established lexical scopes can still be inspected. It never runs the resulting IR. Malformed declarations and unsupported macro operands are not given invented scopes. The normal compiler and reader remain strict. Syntax errors are errors, source-only limitations are informational, and unavailable imports, analysis limits and unresolved written Scheme globals are warnings. Unresolved-name lint is suppressed when any part of analysis is incomplete; Python dynamic resolution is not treated as a confirmed error. Only the entry file's diagnostics are published, with UTF-16 ranges, stable codes, and the document version for clients that support it.

Clients advertising `textDocument.publishDiagnostics` receive push diagnostics on open/change/save. The existing worker and snapshots are reused, with no separate analysis process per diagnostic request. Client-side edit debounce (e.g. Eglot's idle delay) controls request frequency. Close clears diagnostics. Edits that invalidate another file's snapshot clear that file's stale diagnostics; they are refreshed when that file is queried or saved. Analysis is still synchronous and time-bounded; there is no full-workspace scan or automatic reanalysis of all affected buffers. Worker failures clear stale diagnostics and log the failure rather than fabricating a source error. In Emacs, use `M-x flymake-show-buffer-diagnostics` in a managed Scheme buffer; Eglot forwards LSP diagnostics to Flymake.


## Python class namespace experiment

Source-only Python metadata now includes written class members, nested classes, class-level assignments, property getters, method signatures and an explicit constructor signature where available. Explicit dot-syntax paths (for example `pathlib..Path.cwd`) can resolve and complete through class namespaces, simple import aliases and source-resolvable re-exports. Star imports are followed only for a source module with a literal `__all__`; declarations remain cached separately from resolution so dependencies are stamped in every snapshot. Inheritance uses C3 order when all written bases are resolvable classes; otherwise only the class's own written members are offered. No workspace Python is imported, and dynamic base expressions, arbitrary metaclasses, instance attributes, and receiver-type inference remain unsupported. This is written metadata, not a guarantee of runtime attributes or decorated signatures. Python dependency lookup and alias/inheritance traversal are bounded.


## Python receiver-method experiment

The analysis expander now observes the compiler's actual `MethodCall` IR, rather than treating a written dot-method name as an unqualified Python identifier. Hover and completion use exact interpreter-owned literal types (such as native strings and integers), or a directly called source-known Python class reached through explicit dot syntax. Written instance methods have a separate bound signature; class and static method signatures preserve their calling convention. The existing source-only inheritance/re-export metadata supplies the declaring class, documentation and source location. Method completion requires an existing receiver expression to the right of the cursor, and uses a temporary syntactically valid dot-method probe. Unknown receivers, property values, arbitrary functions, and variables of unestablished type are not guessed. This is source-indicated metadata, not runtime dispatch prediction; custom construction or dynamic attributes can differ. Ordinary execution and reader behavior are unchanged.


## Receiver binding hints

The analysis pass now also follows the actual compiler IR variable identities for single-initializer module definitions, parallel/sequential lexical bindings and sequential internal definitions. Aliases of known values and constructors imported as immutable Python bindings are supported. The pass never guesses lambda/named-let parameters or forward references; assignments anywhere in expanded code, repeated definitions and import rebinding conservatively invalidate dependent hints. Opaque expansion, missing imports or malformed source suppress binding-based inference (bounded EOF list recovery still permits completion); direct literal/constructor metadata remains independent. The pass examines the entry module, not arbitrary exported Scheme values in other modules. It does not prove runtime types, analyze arbitrary returns, or model runtime mutation via Python/eval. This is advisory editor metadata; execution compilation is unchanged.


## Signature help and import completion — 0.7.0 feature freeze

Signature help uses actual compiler-observed call sites and the located reader's
written argument positions. Scheme procedures, statically known Python functions,
constructors, receiver methods, and compiler-recognized call/kw forms can expose
their signatures, documentation and active parameter. Python parameter metadata
is parsed without evaluation; missing/dynamic signatures remain unavailable.
Library completion discovers bundled and source-visible project/package libraries
under bounded filesystem limits, including numeric SRFI components. Bare Python
imports suggest top-level source-visible module names. Export completion uses
the existing compiler import planner for only, except and the old name in rename,
including nested import transformations. It does not suggest fabricated exports
or execute package providers. Both requests reuse the bounded worker and separate
position-query cache. Incomplete or opaque source may limit results.

The intended first public LSP release is an experimental command in 0.7.0.
Feature scope is frozen here: hover, definitions/implementations, references,
document highlights, diagnostics, expression/import completion, signature help
and conservative Python receiver metadata. Rename, workspace-wide indexing,
semantic tokens, general type inference, executable procedural macro analysis,
and full Python package/type discovery are deferred. Remaining work is release
hardening: audit execution boundaries and cache/resource behavior, integrate
tests into regular CI, validate supported Python versions and the installed
wheel, document editor setup and limitations, and smoke-test actual projects.


## Release integration

The research artifacts above document the original experiment, not the final
public interface. The supported entry point for the first experimental
release is `ocotillo lsp`; see [the editor guide](../../docs/lsp.md).
`make test-lsp` now runs the regression suites in regular CI for all supported
CPython versions, and the existing installed-wheel check exercises the actual
stdio command. Performance measurements remain in the research workflow.


## Included source buffers

The editor keeps its requested document separate from the compiler entry
module. Importless .scm fragments with a unique direct literal include owner
are expanded from that owner using the existing compiler, including its
imports, source order and reader options. Source coordinates, diagnostics,
completion and signature queries remain anchored to the edited fragment.
Bounded discovery reads only source files in project/library roots and stamps
candidate files and directories. Multiple or unverified owners are reported
as partial context rather than selecting arbitrary bindings. No runtime
library is loaded. Conditional, generated and transitive include ownership
remain outside this initial discovery contract.
