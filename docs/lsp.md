# Language server (experimental)

Ocotillo includes a Language Server Protocol (LSP) server for local editors.
It uses the same reader, macro expander and binding rules as the compiler,
with source-only metadata in place of executable application values.

## Start the server

Install Ocotillo into the Python environment that contains the Python packages
your project uses. From that environment, the command is:

```sh
ocotillo lsp
```

The server communicates over standard input and output using LSP JSON-RPC.
It is a desktop tool, not part of the browser REPL. The command waits for
messages from an editor; it does not start an interactive Scheme session.

Choose the project's virtual environment rather than a global executable if
you need metadata from its Python dependencies. The server does not activate
a different Python environment when an editor changes projects.

## Emacs and Eglot

Eglot is included in Emacs 29 and later. Add the server to your configuration:

```elisp
(require 'eglot)
(add-to-list 'eglot-server-programs
             '(scheme-mode . ("ocotillo" "lsp")))
```

Open a Scheme source or library file and run M-x eglot. If the executable is
not on Emacs's PATH, replace "ocotillo" with its absolute path inside your
project's virtual environment. For an editable checkout, that is typically
/path/to/ocotillo/.venv/bin/ocotillo on Unix-like systems.

| Feature | Emacs command |
| --- | --- |
| Hover and signature information | Eldoc (usually automatic); M-x eldoc-doc-buffer |
| Go to definition | M-. |
| Go to implementation | M-x eglot-find-implementation |
| References | M-? |
| Complete at point | C-M-i |
| Diagnostics | M-x flymake-show-buffer-diagnostics |
| Inspect protocol traffic | M-x eglot-events-buffer |
| Restart after updating Ocotillo | M-x eglot-reconnect |

Other LSP clients can use the same stdio command for .scm and .sld files.
The server supports UTF-16 LSP positions and full-document synchronization.
The exact editor UI and key bindings vary by client.

## What the server knows

```scheme
(import (scheme base) (scheme python))

(define (greet name)
  (string-append "Hello, " name))

(greet "world")

(define path (pathlib..Path "README.md"))
(.exists path)
(.read_text path)
```

Try hover, definition navigation and completion on greet or the Python method
names. Signature help describes known positional and keyword parameters;
Python keyword arguments use the existing call/kw syntax. Completion can
also suggest source-visible libraries and their exported identifiers in import
sets, including only, except and rename.

The server knows Scheme lexical scopes, hygienic declarative macros, import
transformations and source locations. Python metadata comes from source
declarations and selected interpreter-owned builtins. Receiver hints follow
some single initializers and aliases; they are conservative editor metadata,
not a static type system or proof of runtime dispatch.

A .scm fragment included by a single source library or program is analyzed
in that owner's compiler environment, preserving the fragment's own source
positions. Discovery follows direct, literal top-level include and include-ci
forms (including those in a top-level begin) in bounded project/source
search directories. It uses unsaved Scheme buffers when available. If more
than one context is found, or the search cannot establish one safely, the
server reports incomplete context instead of guessing imports. Dynamically
generated, conditional, and indirect include ownership is not inferred.

References and highlights are local to the analyzed document; a definition
may live in another file. Diagnostics cover recognized syntax and unresolved
Scheme names where analysis is sufficiently complete. They are not a
substitute for compiling and running the program.

## Project libraries and limits

The server uses the same source-search conventions as the runtime for bundled
libraries, source files beside the program, [tool.ocotillo] library-path,
OCOTILLO_LIBRARY_PATH, Akku and R7RS_PATH. It accepts repeated explicit
library directories:

```sh
ocotillo lsp --library-path /path/to/libraries
```

Unlike normal execution, it does not load Python entry-point library-path
providers. Add their source directories explicitly. Save newly created
libraries before importing them. Restart the server if changing project
configuration or introducing a dependency that it has not discovered.

Analysis runs in a separate, reusable process with a default five-second
wall-clock timeout, source/work limits, bounded caches, and an additional
address-space limit on Linux. Use --analysis-timeout SECONDS to change the
timeout (greater than zero, at most 60 seconds).

The analyzer does not intentionally execute workspace programs, import their
Python modules, or run arbitrary procedural macro transformers. Some trusted
compiler-owned transformers are supported. This is not a security sandbox:
use it with trusted workspaces and Python environments.

Unsupported or incomplete expressions may have partial results. Opaque
procedural macros, dynamic Python attributes, native/compiled-only libraries,
arbitrary Python return types and custom runtime mutation may not resolve.
Project-wide rename and references, semantic tokens, incremental compilation
and a general Python type checker are outside the initial release scope.
New library overlays, unsaved Python buffers, and automatic diagnostics for
all dependent files are also not supported. The editor integration is
experimental; report reproducible cases with the source, editor, Python
version, and Ocotillo version.
