"""Check an installed Ocotillo by running its command, as someone who installed it would.

Run this with the Python of the environment that the wheel is installed in:

    uv build --wheel --out-dir /tmp/dist
    uv venv /tmp/venv
    uv pip install --python /tmp/venv/bin/python /tmp/dist/*.whl
    chmod -R a-w /tmp/venv/lib
    /tmp/venv/bin/python tests/check_wheel.py

The environment is outside the checkout and can't be written, so this fails
if a run needs anything from the repository or writes beside the package.
"""

import io
import json
import os
import subprocess
import sys
from importlib.metadata import files, metadata, version
from pathlib import Path
from tempfile import TemporaryDirectory

BIN = Path(sys.executable).parent
CHECKOUT = Path(__file__).resolve().parents[1]

WORDS = """
(define-library (words)
  (export hello)
  (import (scheme base))
  (begin (define hello "Hello")))
"""
GREETING = """
(define-library (greeting)
  (export greet)
  (import (scheme base) (words))
  (begin (define (greet name) (string-append hello ", " name))))
"""
PROGRAM = """
(import (scheme base) (scheme write) (scheme process-context) (greeting))
(display (greet (cadr (command-line))))
"""
PACKAGED = """
(define-library (packed words)
  (export hello)
  (import (scheme base))
  (begin (define hello "Hello from Akku")))
"""
AKKU_PROGRAM = """
(import (scheme base) (scheme write) (packed words))
(display hello)
"""


def check_lsp(root, env, write, check):
    """Use the installed console script and real LSP frames, not a checkout."""
    helper = write("lsp/helper.py", '''
from pathlib import Path
Path(__file__).with_suffix(".ran").touch()

def combine(left, right):
    """Combine two values."""
    return left + right
''')
    source = (
        "(import (scheme base) (scheme python) (only helper combine))\n"
        '(define path (pathlib..Path "."))\n'
        "(combine 1 2)\n"
        "(.exists path)\n"
        "missing-name\n"
    )
    entry = write("lsp/main.scm", source)
    uri = entry.as_uri()

    def message(method, params=None, id_=None):
        result = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            result["params"] = params
        if id_ is not None:
            result["id"] = id_
        return result

    def query(method, id_, line, character):
        return message("textDocument/" + method, {
            "textDocument": {"uri": uri},
            "position": {"line": line, "character": character},
        }, id_)

    updated = "(import (scheme ba))\n"
    requests = [
        message("initialize", {
            "capabilities": {"textDocument": {"publishDiagnostics": {"versionSupport": True}}},
            "rootUri": entry.parent.as_uri(),
        }, 1),
        message("initialized", {}),
        message("textDocument/didOpen", {"textDocument": {
            "uri": uri, "languageId": "scheme", "version": 1, "text": source,
        }}),
        query("hover", 2, 3, 3),
        query("definition", 3, 2, 2),
        query("signatureHelp", 4, 2, 11),
        query("completion", 5, 3, 4),
        message("textDocument/didChange", {
            "textDocument": {"uri": uri, "version": 2},
            "contentChanges": [{"text": updated}],
        }),
        query("completion", 6, 0, len("(import (scheme ba")),
        message("textDocument/didClose", {"textDocument": {"uri": uri}}),
        message("shutdown", id_=7),
        message("exit"),
    ]
    frames = []
    for request in requests:
        body = json.dumps(request).encode("utf-8")
        frames.append(f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body)
    process = subprocess.run(
        [str(BIN / "ocotillo"), "lsp"], cwd=entry.parent, env=env,
        input=b"".join(frames), capture_output=True, timeout=60,
    )
    check(process.returncode == 0, f"installed LSP failed: {process.stderr!r}")
    stream = io.BytesIO(process.stdout)
    replies = {}
    notifications = []
    while header := stream.readline():
        check(header.startswith(b"Content-Length: "), f"unexpected LSP output: {header!r}")
        length = int(header.split(b":", 1)[1])
        check(stream.readline() == b"\r\n", "invalid LSP frame separator")
        body = stream.read(length)
        check(len(body) == length, "truncated LSP frame")
        response = json.loads(body)
        if "id" in response:
            check("error" not in response, f"LSP request failed: {response}")
            replies[response["id"]] = response["result"]
        else:
            notifications.append(response)
    check(set(replies) == set(range(1, 8)), f"missing LSP responses: {replies}")
    check(replies[1]["serverInfo"]["name"] == "Ocotillo", "LSP server identity")
    check("signatureHelpProvider" in replies[1]["capabilities"], "LSP initialization")
    check("exists" in replies[2]["contents"]["value"], "installed LSP receiver hover")
    check(any(item["uri"] == helper.as_uri() for item in replies[3]),
          f"installed LSP Python source definition: {replies[3]}")
    check(replies[4]["activeParameter"] == 1, "installed LSP signature help")
    check(".exists" in {item["label"] for item in replies[5]["items"]},
          "installed LSP receiver completion")
    check("base" in {item["label"] for item in replies[6]["items"]},
          "installed LSP library completion")
    check(any(
        note.get("method") == "textDocument/publishDiagnostics"
        and note["params"].get("version") == 1
        and any(item.get("code") == "unresolved-binding"
                for item in note["params"]["diagnostics"])
        for note in notifications
    ), "installed LSP diagnostics")
    check(not helper.with_suffix(".ran").exists(), "LSP executed a workspace Python module")
    check(not (entry.parent / ".scheme-build").exists(), "LSP created an execution cache")


def main():
    with TemporaryDirectory() as temporary:
        root = Path(temporary).resolve()
        env = {
            name: value
            for name, value in os.environ.items()
            if name not in ("AKKU_ENV", "R7RS_PATH", "PYTHONPATH")
            and not name.startswith("OCOTILLO_")
        }
        home = root / "home"
        env.update(HOME=str(home), XDG_CACHE_HOME=str(home / ".cache"))

        def run(command, *args, cwd=root, input=None):
            result = subprocess.run(
                [str(BIN / command), *map(str, args)],
                cwd=cwd, env=env, input=input, text=True, capture_output=True,
            )
            if result.returncode:
                raise SystemExit(f"{command} {args} failed:\n{result.stdout}\n{result.stderr}")
            return result.stdout

        def write(path, text):
            file = root / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(text)
            return file

        def compiled(directory):
            return {
                str(file.relative_to(directory)): file.stat().st_mtime_ns
                for file in directory.rglob("*")
                if file.suffix in (".py", ".json")
            }

        def check(condition, message):
            if not condition:
                raise SystemExit(message)

        package = Path(
            run("python", "-c", "import ocotillo; print(ocotillo.__file__)").strip()
        ).parent
        check(CHECKOUT not in package.parents, f"{package} is the checkout, not an installation")
        installed = sorted(package.rglob("*"))

        for command in ("ocotillo", "ocotillo-scheme"):
            expected = f"Ocotillo {version('ocotillo-scheme')}\n"
            check(run(command, "--version") == expected, f"{command} --version")

        check(
            metadata("ocotillo-scheme")["License-Expression"] == "MIT",
            "the license the wheel declares",
        )
        check(
            any(file.name == "LICENSE" for file in files("ocotillo-scheme")),
            "the wheel has no LICENSE file",
        )

        output = run("ocotillo", input="(+ 1 2)\n")
        check("scm> 3\n" in output, f"the REPL printed:\n{output}")

        # A program with two libraries, outside any project.
        write("plain/words.sld", WORDS)
        write("plain/greeting.sld", GREETING)
        program = write("plain/main.scm", PROGRAM)
        check(run("ocotillo", program, "World") == "Hello, World", "the program's output")
        keywords = write("plain/keywords.scm", """
(import (scheme base) (scheme write) (ocotillo keywords) (scheme python))
(define/kw (answer (n)) n)
(display (apply/kw answer '((n . 42))))
""")
        check(run("ocotillo", keywords) == "42", "the installed keyword extension")
        charset = write("plain/charset.scm", """
(import (scheme base) (scheme write) (scheme charset))
(display (char-set-size (string->char-set "aλa")))
""")
        check(run("ocotillo", charset) == "2", "the installed character set library")
        texts = write("plain/texts.scm", """
(import (scheme base) (scheme write) (scheme text) (only (srfi 152) string-join))
(display (textual-append (string-join '("a" "λ") "") (text #\\x1f600)))
""")
        check(run("ocotillo", texts) == "aλ😀", "installed string and text libraries")
        formatting = write("plain/formatting.scm", """
(import (scheme base) (scheme write) (srfi 48))
(display (format "~a ~x ~0,2F" "format" 255 1/3))
""")
        check(run("ocotillo", formatting) == "format ff 0.33", "installed SRFI 48")
        identifiers = write("plain/identifiers.scm", """
(import (scheme base) (scheme write) (srfi 275 uri) (srfi 275 iri)
        (srfi 275 normalize) (srfi 275 path) (srfi 275 utils))
(display (uri->string (resolve-uri (string->uri "https://example.org/a/b")
                                   (string->uri "../c"))))
""")
        check(run("ocotillo", identifiers) == "https://example.org/c", "installed SRFI 275")
        fetch_url = write("plain/fetch-url.scm", """
(import (scheme base) (scheme write) (net fetch))
(display (request-url (make-request "HTTPS://FAß.example:443/a/../caf%C3%A9/%FF%GG?#fragment")))
""")
        check(run("ocotillo", fetch_url) == "https://xn--fa-hia.example/caf%C3%A9/%FF%GG?#fragment", "installed Fetch URL profile")
        first = compiled(home)
        check(
            {Path(name).name for name in first} >= {"greeting.py", "words.py", "scheme_base.py"},
            f"the user's cache has {sorted(first)}",
        )
        check(run("ocotillo", program, "again") == "Hello, again", "the second run's output")
        check(compiled(home) == first, "the second run compiled a library again")
        check(not (root / "plain/.scheme-build").exists(), "a cache beside the program")

        # The same in an Akku project, which keeps its own cache.
        write("akku/.akku/lib/packed/words.sld", PACKAGED)
        program = write("akku/main.scm", AKKU_PROGRAM)
        check(run("ocotillo", program) == "Hello from Akku", "the Akku program's output")
        cache = root / "akku/.scheme-build"
        project = compiled(cache)
        check(
            any(name.startswith("_ocotillo_library_") for name in project),
            f"the project's cache has {sorted(project)}",
        )
        check(run("ocotillo", program) == "Hello from Akku", "the second Akku run's output")
        check(compiled(cache) == project, "the second Akku run compiled a library again")
        check(compiled(home) == first, "the Akku project wrote to the user's cache")

        check_lsp(root, env, write, check)
        check(compiled(home) == first, "the LSP wrote to the execution cache")
        check(sorted(package.rglob("*")) == installed, f"a run wrote in {package}")
    print(f"Ocotillo {version('ocotillo-scheme')} runs as installed in {package}.")


if __name__ == "__main__":
    main()
