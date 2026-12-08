# The REPL

## Native REPL

```sh
uv run scheme-repl
```

The REPL caches the bundled libraries in `.scheme-build`. Later launches reuse
them when the compiler, source files, includes, and generated modules still match.
It then imports `(scheme base)` and evaluates Scheme forms interactively. Use `--no-base` to
start with only `import` and `define-library`, or `--show-python` to echo compiled
Python before each form is evaluated.

### Akku packages

Akku handles package selection, version locking, and installation for a project.
The native Ocotillo REPL can import the R7RS source libraries Akku installs.
From an Akku project with Ocotillo on your path, install SRFI 8 and start the REPL.

```sh
akku install '(srfi 8)'
scheme-repl
```

```scheme
(import (srfi 8))
(receive (a b) (values 19 23) (+ a b)) ; => 42
```

The REPL uses the activated project (`AKKU_ENV`) or finds the nearest ancestor's
`.akku/lib`. You can also pass `--library-path DIR` more than once, or use
`R7RS_PATH`. Explicit directories come first among external sources. Bundled
libraries retain their usual bindings. Source imports follow symlinks, resolve
relative includes, and load dependencies and macros on demand.

Compatibility is per library. The source must use R7RS forms and imports that
Ocotillo implements. R6RS libraries, shared-library FFI extensions, and
branches requiring another implementation need a port. Akku's upstream
implementation scanner has no Ocotillo target. [Akku manual](https://akkuscm.org/docs/manpage.html)

## Browser REPL

[Open the browser REPL](https://vidjuheffex.github.io/ocotillo/)

The browser runs the same console in a Pyodide WebAssembly worker. Press
**Enter** to evaluate a form or **Shift + Enter** to insert a newline. An
unfinished form gets a continuation prompt. Definitions and files last for
the session. **Restart** interrupts running code and starts a fresh session. In a demo it replays the steps and restores the example.
The editor supplies Scheme forms. Reads from the default input port return EOF.

The page opens with one session, which prints the Ocotillo version above an
empty prompt. Each session is a tab with its own interpreter. Press **+** to
add another, and close a tab to end its session.

The demo strip opens Scheme packages, Python packages, pattern macros, and
lazy streams as new session tabs. A demo enters its steps one at a time, each
followed by its output, and then leaves an expression to edit. An error stops
the remaining steps.

### Scheme packages

The browser preloads `(web repl)`. Paste these forms together to install an
Akku-indexed Scheme package, import its macro, and use it in the current session.

```scheme
(available-scheme-packages)              ; package names accepted by the installer
(scheme-package-libraries '(srfi 8))     ; => ((srfi 8))
(install-scheme-package '(srfi 8))
(import (srfi 8))
(receive (a b) (values 19 23) (+ a b))   ; => 42
```

The installer also accepts a printed package name such as `"(srfi 8)"`.
It fetches the pinned release and its dependencies from the Pages site, checks
their SHA-256 digests, and makes their libraries available together. Restart
starts a fresh package session. The catalog lists the libraries that
imported in Pyodide when the snapshot was made, which checked their
initialization and macro expansion during loading. CI doesn't import them
again: a package that isn't R7RS fails where it's imported or used.
Individual procedures may have additional host requirements.

### Python packages

Use `install-python-package` for Python packages on PyPI.

```scheme
(install-python-package "humanize")
(import (only humanize intcomma))
(intcomma 1234567)  ; => "1,234,567"
```

Use the installer as a top-level form. The REPL waits before compiling the
next form, and an installation error stops the submission. The first install
loads micropip on demand. Packages need a pure-Python or compatible Pyodide
wheel and are installed for the current session.

[Development](development.md#building-the-browser-repl) covers building and
serving the page locally and refreshing the Akku snapshot.
