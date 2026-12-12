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

        # Source inspection must work from the wheel without running a program
        # or creating a Scheme compilation cache.
        inspect_program = write("plain/inspect.scm", """(import (scheme base) (concurrency futures))
(touch 42)
""")
        inspected = json.loads(run("ocotillo", "inspect", inspect_program, "2", "2"))
        check(inspected["imported_from"] == "(concurrency futures)", "inspect import origin")
        check(inspected["binding"]["name"] == "touch", "inspect binding")
        check(Path(inspected["binding"]["definition"]["file"]).is_relative_to(package),
              "inspect did not use installed source")
        check(not compiled(home), "source inspection created the user's cache")
        check(not (root / "plain/.scheme-build").exists(), "inspection wrote a project cache")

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

        check(sorted(package.rglob("*")) == installed, f"a run wrote in {package}")
    print(f"Ocotillo {version('ocotillo-scheme')} runs as installed in {package}.")


if __name__ == "__main__":
    main()
