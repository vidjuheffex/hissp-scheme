# Development

Run these commands from the repository root.

## Running tests

```sh
make test
```

`make test` runs the local Scheme suites, the pinned Chibi cases, and the Python
regression tests, including the language server. To run just the Scheme and
Chibi suites, use
`uv run python -m ocotillo.test`.
The [Chibi exclusion guide](../tests/chibi/README.md#why-some-upstream-cases-are-excluded)
explains which upstream cases are omitted and why.

To run the focused [Fetch and futures](fetch.md) suites, transport tests, and 100%
coverage check for both libraries and the Fetch runtime, run
`uv run --with coverage python tests/cover_fetch_futures.py`.

The language server's compiler-analysis and stdio regression suites run with:

```sh
make test-lsp
```

They cover source provenance, hygienic binding identity, no-execution
boundaries, cache invalidation, diagnostics, completion, signature help and
worker failure recovery. The suites live under `tests/lsp/` and also run
as part of `make test`. The [benchmark guide](benchmarks.md#compiler-and-language-server-comparisons)
describes optional performance comparisons.

## Versions and releases

Releases follow [Semantic Versioning](https://semver.org), and
[CHANGELOG.md](../CHANGELOG.md) lists what changed in each. While the version is
0.x, a change that breaks existing programs raises the minor number (0.1 to
0.2) and anything else raises the patch number.

`ocotillo --version` prints the version, Python reads it as
`ocotillo.__version__`, and Scheme sees it as a feature identifier, so
`(cond-expand (ocotillo-0.3.0 ...))` selects code for one release.

The number is written once, as `__version__` in `ocotillo/__init__.py`. To
make a release, run one of:

```sh
uv run release --patch
uv run release --minor
uv run release --major
```

The command requires a clean tree on `main` and a non-empty `## [Unreleased]`
section in [CHANGELOG.md](../CHANGELOG.md). It updates the version number,
promotes the unreleased notes into a new dated version section, commits the
result as `X.Y.Z`, tags it as `vX.Y.Z`, and pushes the branch and tag.

Use `--dry-run` to validate and preview the release without changing files or
writing git state, or `--no-push` to update, commit, and tag locally without
pushing.

After a change of the number, `uv sync --reinstall-package ocotillo-scheme`
gives the environment's copy the new one.

Pushing the tag runs the release workflow, which builds the distributions,
checks the wheel as [continuous integration](#continuous-integration) does,
publishes them to PyPI as `ocotillo-scheme`, and creates the matching GitHub
Release from the changelog entry. PyPI trusts the workflow `release.yml` in
the GitHub environment `pypi` as a publisher of that project, so no token is
kept.

## Building the browser REPL

Build and serve the page locally with Node 24 and uv.

```sh
npm ci --prefix web
UV_PROJECT_ENVIRONMENT=web/.venv uv run --python 3.12 --locked python web/build.py
python3 -m http.server 8765 --bind 127.0.0.1 --directory web/dist
```

Open `http://127.0.0.1:8765/`. The build packages Pyodide, the locked Python
dependencies, and the bundled libraries, compiled ahead as
[`ocotillo build`](repl.md#compiling-ahead) does, in `web/dist`.

The catalog and original release archives live under `web/akku/`, so a normal
site build uses the checked-in versions. To refresh the snapshot, install the
browser test dependencies and run `UV_PROJECT_ENVIRONMENT=web/.venv uv run --python 3.12 --locked python web/refresh_akku.py`.
The refresh reads Akku's public index, verifies Snow release hashes, and
tests individual R7RS libraries in Chromium. It repeats the imports with
only their selected dependencies before publishing the local snapshot.
You can supply an independently verified index with `--index Akku-index.scm`.
[Akku archive](https://archive.akkuscm.org/archive/)

## Generating the documentation

The browser build publishes the generated manual at `web/dist/docs/`, with
a Docs link in the REPL header. To build just the manual, install the site's
existing assets and run:

```sh
npm ci --prefix web
uv run --locked python -m web.build_docs web/dist/docs
```

Add `--markdown-only` and use a scratch destination to inspect the generated
Markdown and JSON inventory without MkDocs or npm assets. The renderer is
pinned to MkDocs 1.6.1 and runs in an isolated uvx tool environment; its first
use may download dependencies. No extra dependency is installed with the
Ocotillo runtime. The theme uses the REPL's own stylesheet, local font, logo
and colors.

The compiler discovers the actual library exports; the reader supplies
source signatures and binding origins. The existing guides and licensed
snapshot of R7RS supply reference material. The report's original TeX is
stored in a compressed, hash-verified archive; normal builds never fetch
standards. See the [snapshot maintenance instructions](../web/doc_sources/README.md).
SRFI pages link to the official specifications and include implementation
notes extracted directly from the Scheme source. Each SRFI family has one
reference page, including all of its bundled import names. Keep library-wide
notes immediately above `define-library`; place binding-specific notes above
the relevant definition. Optional long-form worked examples and guides live in
`docs/library-guides/` and are embedded into the corresponding reference page.
The generated coverage and credits pages track the sources of descriptions.

For an implementation-specific detail or Ocotillo extension, place a
Chibi-style documentation comment immediately above the relevant definition:

```scheme
;;> Return the square of \var{x}.
(define (square x) (* x x))
```

Library annotations use the same syntax:

```scheme
;;> This library stores its vectors in Python lists.
(define-library (example vectors)
  (export make-vector)
  (import (scheme base)))
```

The unchanged Chibi Scribble parser runs under Ocotillo. The renderer
supports `\var`, `\code`, `\bold`, `\italic`, `\emph`, `\codeblock`,
`\example` and `\hyperlink["https://example.com"]{label}`.
The same convention works for procedures, macros, syntax parameters and
named values. Scheme and Python docstrings provide a fallback.

Example blocks are displayed, not automatically evaluated. Add executable
examples to the Scheme tests using SRFI 64. All exports are listed, even
when their description is missing. Conditional and generated definitions,
complex report markup and browser-specific availability still need more
coverage. SRFI links require no network access to build. The JSON inventory
is an internal build artifact, not a stable public metadata format.

## Continuous integration

GitHub Actions runs the complete `make test` suite (including language-server
tests) on Python 3.12, 3.13, and 3.14, and exercises the built REPL in
Chromium on pull requests and pushes to `main`. It also
builds the wheel, installs it outside the checkout in an environment that
can't be written, and runs `tests/check_wheel.py` with it, which starts the
REPL, runs programs, and exercises the LSP over stdio as an installed
`ocotillo` would. Successful
runs on `main` deploy the tested artifact to GitHub Pages. With the local
server running, use Chromium to exercise the same page.

```sh
(cd web && npx playwright-core install chromium)
node web/smoke.mjs http://127.0.0.1:8765/
```
