"""Where a program's libraries are looked for and where they're compiled to."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

# Prints the settings chosen for the program in argv[1], or for the working
# directory when that's empty, with argv[2:] as its `--library-path`.
SETTINGS = """
import json, os, sys
from ocotillo import libraries
chosen = libraries.discover(sys.argv[1] or None, library_path=sys.argv[2:])
print(json.dumps({
    "library_path": [str(path) for path in chosen.library_path],
    "package_path": [str(path) for path in chosen.package_path],
    "build_dir": str(libraries.build_dir()),
    "environment": {
        name: os.environ.get(name)
        for name in ("OCOTILLO_LIBRARY_PATH", "OCOTILLO_BUILD_DIR")
    },
}))
"""

# Runs the program in argv[1] and prints the value of its `result`.
RUN = """
import sys
from ocotillo import libraries
from ocotillo.lang.module import Session, main_module
libraries.discover(sys.argv[1])
session = Session(main_module().__dict__)
session.run(open(sys.argv[1]).read(), sys.argv[1])
print(session.env["result"])
"""


def library(name, exports, *body, imports="(scheme base)"):
    return f"(define-library {name} (export {exports}) (import {imports}) (begin {' '.join(body)}))"


class ProjectTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.env = {
            name: value
            for name, value in os.environ.items()
            if name not in ("AKKU_ENV", "R7RS_PATH", "XDG_CACHE_HOME")
            and not name.startswith("OCOTILLO_")
        }
        # Nothing here writes to the cache of whoever runs the tests.
        self.env["HOME"] = self.env["LOCALAPPDATA"] = str(self.root / "home")

    def write(self, path, text=""):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
        return file

    def python(self, code, *args, cwd=None, **env):
        return subprocess.run(
            [sys.executable, "-c", code, *map(str, args)],
            cwd=cwd or self.root,
            env={**self.env, **env},
            text=True,
            capture_output=True,
        )

    def settings(self, script="", *library_path, cwd=None, **env):
        result = self.python(SETTINGS, script, *library_path, cwd=cwd, **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_a_project_is_the_nearest_directory_with_the_table(self):
        self.write("pyproject.toml", '[tool.ocotillo]\nlibrary-path = ["outer"]\n')
        project = self.root / "game"
        self.write("game/pyproject.toml", '[tool.ocotillo]\nlibrary-path = ["src", "vendor"]\n')
        # A file for some other tool doesn't end the search.
        self.write("game/app/pyproject.toml", '[tool.other]\nname = "x"\n')
        script = self.write("game/app/main.scm")
        chosen = self.settings(script, self.root / "flag")
        self.assertEqual(
            chosen["library_path"],
            [str(self.root / "flag"), str(project / "app"), str(project / "src"),
             str(project / "vendor")],
        )
        self.assertEqual(chosen["build_dir"], str(project / ".scheme-build"))
        self.assertEqual(
            chosen["environment"],
            {
                "OCOTILLO_LIBRARY_PATH": os.pathsep.join(chosen["library_path"]),
                "OCOTILLO_BUILD_DIR": chosen["build_dir"],
            },
        )
        # Without a program, the project is the one around the working directory.
        chosen = self.settings(cwd=project / "app")
        self.assertEqual(chosen["library_path"], [str(project / "src"), str(project / "vendor")])
        self.assertEqual(chosen["build_dir"], str(project / ".scheme-build"))

    def test_an_akku_project(self):
        for marker in ("Akku.manifest", ".akku/lib/placeholder"):
            with self.subTest(marker=marker):
                project = self.root / marker.replace("/", "-")
                self.write(project / marker)
                script = self.write(project / "bin/main.scm")
                chosen = self.settings(script)
                self.assertEqual(chosen["library_path"], [str(project / "bin")])
                self.assertEqual(chosen["build_dir"], str(project / ".scheme-build"))
                packages = [str(project / ".akku/lib")] if marker.startswith(".akku") else []
                self.assertEqual(chosen["package_path"], packages)

        other = self.root / "other"
        (other / ".akku/lib").mkdir(parents=True)
        chosen = self.settings(
            script, AKKU_ENV=str(other), R7RS_PATH=os.pathsep.join(["/one", "/two"])
        )
        self.assertEqual(
            chosen["package_path"],
            [str(other / ".akku/lib"), str(Path("/one").resolve()), str(Path("/two").resolve())],
        )

    def test_installed_provider_and_project_override(self):
        self.write("site/demo.py", "from pathlib import Path\nROOT = Path(__file__).parent / 'scheme'")
        self.write("site/demo-1.dist-info/METADATA", "Name: demo\nVersion: 1\n")
        self.write("site/demo-1.dist-info/entry_points.txt",
                   "[ocotillo.library_paths]\ndemo = demo:ROOT\n")
        source = library("(demo state)", "value", "(define value 7)")
        self.write("site/scheme/demo/state.sld", source)
        script = self.write("app/main.scm", "(import (scheme base) (demo state)) (define result value)")
        env = {"PYTHONPATH": str(self.root / "site")}
        for expected in (7, 9):
            result = self.python(RUN, script, **env)
            self.assertEqual(result.stdout, f"{expected}\n", result.stderr)
            if expected == 7:
                self.write("app/demo/state.sld", source.replace("value 7", "value 9"))

    def test_without_a_project_the_cache_is_the_users(self):
        self.write("pyproject.toml", '[project]\nname = "not-ocotillo"\n')
        script = self.write("main.scm")
        chosen = self.settings(script)
        self.assertEqual(chosen["library_path"], [str(self.root)])
        if sys.platform == "darwin":
            caches = self.root / "home/Library/Caches"
        elif os.name == "nt":
            caches = self.root / "home"
        else:
            caches = self.root / "home/.cache"
        cache = Path(chosen["build_dir"])
        self.assertEqual(cache.parent, caches / "ocotillo")
        self.assertRegex(cache.name, r"\A[0-9a-f]{16}\Z")
        self.assertIsNone(chosen["environment"]["OCOTILLO_BUILD_DIR"])

        self.write("main.scm", "(import (scheme base) (helper))\n(define result (help 1))\n")
        self.write("helper.sld", library("(helper)", "help", "(define (help x) (+ x 1))"))
        result = self.python(RUN, script)
        self.assertEqual(result.stdout, "2\n", result.stderr)
        self.assertTrue((cache / "helper.py").is_file())
        self.assertTrue((cache / "scheme_base.py").is_file())
        self.assertFalse((self.root / ".scheme-build").exists())

    def test_the_cache_can_be_chosen(self):
        self.write("pyproject.toml", "[tool.ocotillo]\n")
        chosen = self.settings(OCOTILLO_BUILD_DIR=str(self.root / "elsewhere"))
        self.assertEqual(chosen["build_dir"], str(self.root / "elsewhere"))

    def test_settings_that_cannot_be_read(self):
        for table, message in [
            ('[tool.ocotillo]\nlibrary_path = ["src"]\n', "unknown [tool.ocotillo] setting: library_path"),
            ('[tool.ocotillo]\nlibrary-path = "src"\n', "library-path must be a list of directories"),
            ("[tool.ocotillo\n", "pyproject.toml"),
        ]:
            with self.subTest(table=table):
                file = self.write("pyproject.toml", table)
                result = self.python(SETTINGS, "")
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(str(file), result.stderr)
                self.assertIn(message, result.stderr)
        # Another tool's broken file isn't in the way.
        self.write("pyproject.toml", "[tool.other\n")
        self.settings()

    def test_where_a_library_is_found_and_what_its_module_is(self):
        self.write("pyproject.toml", '[tool.ocotillo]\nlibrary-path = ["src"]\n')
        self.write("src/shapes/half-area.sld",
                   library("(shapes half-area)", "half-area", "(define (half-area x) (/ x 2))"))
        self.write("src/shapes_sides.sld", library("(shapes sides)", "sides", "(define sides 4)"))
        # In one directory, the file in the library's own directory is the one.
        self.write("src/shapes/sides.sld", library("(shapes sides)", "sides", "(define sides 3)"))
        # An earlier directory comes first, whichever way its file is named.
        self.write("app/shapes_name.sld", library("(shapes name)", "name", "(define name 'app)"))
        self.write("src/shapes/name.sld", library("(shapes name)", "name", "(define name 'src)"))
        # The bundled libraries can't be replaced, and Python's modules aren't.
        self.write("src/scheme/base.sld", library("(scheme base)", "car", "(define car 0)", imports=""))
        self.write("src/random.sld", library("(random)", "chosen", "(define chosen 7)"))
        self.write(".akku/lib/packed/thing.sld",
                   library("(packed thing)", "thing", "(define thing 5)"))
        script = self.write(
            "app/main.scm",
            "(import (scheme base) (shapes half-area) (shapes sides) (shapes name)\n"
            "        (random) (packed thing) (only random Random))\n"
            "(define result (list (half-area 8) sides name chosen thing (car '(1 2))\n"
            "                     (procedure? Random)))\n",
        )
        for run in ("compiled", "cached"):
            with self.subTest(run=run):
                result = self.python(RUN, script)
                self.assertEqual(result.stdout, "(4 3 app 7 5 1 #t)\n", result.stderr)
        compiled = sorted(file.stem for file in (self.root / ".scheme-build").glob("*.py"))
        private = [name for name in compiled if name.startswith("_ocotillo_library_")]
        self.assertEqual(len(private), 2, compiled)
        self.assertEqual(
            [name for name in compiled if name not in private],
            ["scheme_base", "shapes_half_area", "shapes_name", "shapes_sides"],
        )

        # Python finds the project's libraries by their module names.
        result = self.python(
            "import ocotillo, shapes_half_area, shapes_sides, random\n"
            "print(shapes_half_area.half__area(8), shapes_sides.sides, random.Random.__name__)",
            cwd=self.root / "app",
        )
        self.assertEqual(result.stdout, "4 3 Random\n", result.stderr)

    def test_a_child_process_finds_the_same_libraries(self):
        self.write("pyproject.toml", '[tool.ocotillo]\nlibrary-path = ["src"]\n')
        self.write("src/helper.sld", library("(helper)", "help", "(define (help x) (+ x 1))"))
        script = self.write("main.scm")
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        result = self.python(
            "import subprocess, sys\n"
            "from ocotillo import libraries\n"
            "libraries.discover(sys.argv[1])\n"
            "child = 'import ocotillo, helper; print(helper.help(1), helper.__file__)'\n"
            "subprocess.run([sys.executable, '-c', child], cwd=sys.argv[2], check=True)\n",
            script,
            elsewhere,
        )
        self.assertEqual(
            result.stdout, f"2 {self.root / '.scheme-build' / 'helper.py'}\n", result.stderr
        )
