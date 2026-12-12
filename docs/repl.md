# The command and the REPL

## The `ocotillo` command

```sh
ocotillo                           # start the REPL
ocotillo main.scm --level forest   # run a program
ocotillo build main.scm -o build   # compile its libraries ahead
ocotillo lsp                       # language server
ocotillo dap                       # debug adapter (requires debugpy)
```

`python -m ocotillo` is the same command, and `ocotillo --help` lists its
options.

For editor configuration, see the [language server guide](lsp.md).

### Debugging a program

For Python debug adapters, run a program with `--source-libraries` to retain
the Scheme filenames and line tables of its libraries, even when a normal
compiled cache exists. This mode uses the same library discovery rules as an
ordinary run, but neither reads nor writes the generated library cache.
A library's Python module has its source file as `__file__` in this mode.
It cannot be combined with `OCOTILLO_PREBUILT`, which may have no sources.

Install debugpy in the same Python environment as Ocotillo:

```sh
pip install debugpy
ocotillo dap
```

The latter command serves the Debug Adapter Protocol (DAP) on standard input
and output; it is meant to be started by a DAP client, not a terminal REPL.
Send a standard debugpy launch request, using the same interpreter for the
adapter and program, for example:

```json
{
  "request": "launch",
  "module": "ocotillo",
  "args": ["--source-libraries", "/path/to/main.scm", "arg"],
  "cwd": "/path/to/project",
  "console": "internalConsole",
  "redirectOutput": true,
  "justMyCode": true,
  "subProcess": false
}
```

Breakpoints in programs, libraries and their directly written top-level
included forms use the original Scheme filenames and executable line numbers.
This includes `include-ci` and forms in included library declarations. A
single Python code object has one filename: an include inside a procedure
cannot yet expose separate line locations for both files in that procedure.
Macro-generated forms also do not necessarily have their own executable
locations. The adapter currently exposes Python frame and variable names,
and stepping may enter runtime helpers. This is line-level debugging,
not Scheme expression evaluation or expression-level stepping. Proper tail calls do not retain the frames they replace.
The debugger is optional and is not part of the browser build.

### Running a program

`ocotillo FILE` runs the top-level forms of a file in order. What follows
the file's name is the program's own command line, so `(command-line)` there
is `("main.scm" "--level" "forest")`. The status of the command is the one
the program gives `exit`, or 1 after an error that nothing handled, which
prints a traceback.

The program is Python's `__main__` module. It can import the Python modules
beside it as well as the Scheme libraries.

### The REPL

`ocotillo` alone imports `(scheme base)` and evaluates Scheme forms
interactively. Use `--no-base` to start with only `import` and
`define-library`, or `--show-python` to echo compiled Python before each form
is evaluated.

### Where libraries are found

`(import (world terrain))` looks for the library in this order:

1. The libraries bundled with Ocotillo, which nothing replaces.
2. Each `--library-path DIR`.
3. The program's directory, or the working directory for the REPL.
4. The directories of the project's `library-path`.
5. The directories in `OCOTILLO_LIBRARY_PATH`.
6. The Akku project's libraries, then each directory in `R7RS_PATH`.
7. Scheme directories advertised by installed Python packages.

A Python package can ship Scheme files in its wheel and advertise the
directory containing them in its own `pyproject.toml`:

```toml
[project.entry-points."ocotillo.library_paths"]
reactive = "ocotillo_reactive:LIBRARY_DIR"
```

The referenced Python attribute must be an absolute directory path (a string
or path-like object). Ocotillo imports that module during discovery, so keep
its initialization lightweight. Installing the package makes its libraries
available to ordinary Scheme imports. Providers are searched by entry-point
name, then by value.

A project is the nearest directory, at or above the program's, that has a
`pyproject.toml` with a `[tool.ocotillo]` table, an `Akku.manifest`, or an
`.akku` directory. The table lists the directories of the project's
libraries, relative to the file:

```toml
[tool.ocotillo]
library-path = ["src"]
```

In a directory, `(world terrain)` is the file `world/terrain.sld`. In the
directories of 2 to 4 it can also be `world_terrain.sld`, named for the
Python module that the library is. [Scheme and Python](python.md#using-scheme-from-python)
covers importing that module from Python.

### The cache

A library is compiled the first time it's imported, and its Python is kept
for later runs. It's compiled again when its source, a file it includes, a
library it imports, or Ocotillo itself has changed.

The compiled libraries are in `.scheme-build` in the project. Outside a
project they're in the user's cache directory: `~/Library/Caches/ocotillo` on
macOS, `$XDG_CACHE_HOME/ocotillo` or `~/.cache/ocotillo` on Linux, and
`%LOCALAPPDATA%\ocotillo` on Windows. `--build-dir DIR` or the environment
variable `OCOTILLO_BUILD_DIR` chooses another directory. Any of them can be
deleted, and where the directory can't be written, the libraries are
compiled on each run.

A run exports its library path and cache directory as `OCOTILLO_LIBRARY_PATH`
and `OCOTILLO_BUILD_DIR`, so the processes it starts find the same libraries.

### Compiling ahead

`ocotillo build ENTRY ... -o DIR` compiles every library that the entries
import and writes the Python to `DIR`. An entry is a program, which is read
and not run, or a library's source file. Compiling a library evaluates it,
as importing it does.

```sh
ocotillo build src/main.scm -o build
OCOTILLO_PREBUILT=build ocotillo src/main.scm
```

With `OCOTILLO_PREBUILT` set, a library that is in the directory is loaded
from it as it is. Its source isn't read and needn't be there, so build again
after changing one. This is for a run that can't compile at start, such as
one in the browser.

The build follows the imports that a file declares. Name a library as an
entry when the program imports it only as it runs, with `eval` or
`environment`. Libraries from Akku packages aren't written to the directory
and are compiled from their sources as usual.

### Akku packages

Akku handles package selection, version locking, and installation for a project.
Programs and the REPL can import the R7RS source libraries Akku installs.
From an Akku project with Ocotillo on your path, install SRFI 8 and start the REPL.

```sh
akku install '(srfi 8)'
ocotillo
```

```scheme
(import (srfi 8))
(receive (a b) (values 19 23) (+ a b)) ; => 42
```

Ocotillo uses the activated project (`AKKU_ENV`) or finds the nearest ancestor's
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
