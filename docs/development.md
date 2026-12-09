# Development

Run these commands from the repository root.

## Running tests

```sh
make test
```

`make test` runs the local Scheme suites, the pinned Chibi cases, and the Python
regression tests. To run just the Scheme and Chibi suites, use
`uv run python -m ocotillo.test`.
The [Chibi exclusion guide](../tests/chibi/README.md#why-some-upstream-cases-are-excluded)
explains which upstream cases are omitted and why.

To run the focused [Fetch and futures](fetch.md) suites, transport tests, and 100%
coverage check for both libraries and the Fetch runtime, run
`uv run --with coverage python tests/cover_fetch_futures.py`.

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

## Continuous integration

GitHub Actions runs `make test` on Python 3.12, 3.13, and 3.14 and exercises
the built REPL in Chromium on pull requests and pushes to `main`. It also
builds the wheel, installs it outside the checkout in an environment that
can't be written, and runs `tests/check_wheel.py` with it, which starts the
REPL and runs programs as an installed `ocotillo` would. Successful
runs on `main` deploy the tested artifact to GitHub Pages. With the local
server running, use Chromium to exercise the same page.

```sh
(cd web && npx playwright-core install chromium)
node web/smoke.mjs http://127.0.0.1:8765/
```
