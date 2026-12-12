# Research spike: scheme-langserver and Ocotillo

**Do not merge.** This branch is an experiment, not a proposed dependency or
change to the compiler. The probe launches the checksum-pinned 2.3.0 server
in R7RS mode, with the explicit .scm/.sld filter and type inference and
automatic Chez macro expansion disabled. It sends real JSON-RPC/LSP requests
and saves results and a complete transcript. It never evaluates fixture code.

Four independent workspaces:

- `control`: plain Scheme library, imports, lexical shadowing, import
  transforms, macro-generated binding, and an incomplete buffer.
- `hybrid`: a Scheme library whose wrapper and alias point to a Python
  module; a direct Python import and shadowed variable.
- `hybrid-stub`: same example with a synthetic Scheme export stub and
  rewritten import shape, to test whether metadata can recover Scheme
  navigation. This is not actual Ocotillo source and does not establish
  navigation into the Python file.
- `ocotillo`: unmodified bundled library sources from 0.6.2 plus consumers
  exercising futures, Fetch, direct Python imports, and dot syntax.

Unsupported semantics are recorded as findings rather than asserted successes.
The pure Scheme control must resolve an imported identifier and a local shadow.
This is a compatibility probe, not a performance benchmark or a proof of
macro hygiene. The existing server's automatic macro expansion and type
inference are intentionally off to isolate identifier resolution.

Run locally with an appropriate executable:

```sh
python3 research/langserver/probe.py /path/to/scheme-langserver --output ./results
```

No packages are added to Ocotillo. CI runs the four scenarios independently.
