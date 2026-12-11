# Scheme and Python

A Scheme library is a Python module, so each language imports the other.
This page covers importing Python from Scheme, the dot syntax, how Scheme
names are spelled in Python, and running Scheme from a Python program.

## Importing Python modules

`import` takes a Python module name where it takes a library name, with the
same import sets:

```scheme
(import (only os.path basename)
        (prefix json json-))

(basename "levels/forest.scm")       ; => "forest.scm"
(json-dumps (make-dict "level" 4))   ; => "{\"level\": 4}"
```

With a Python module, `only` looks up each requested attribute by name. For
example, `(import (only builtins __import__))` binds `__import__` in the
caller. Importing a whole Python module uses its public names.

Bare names shared by a bundled Scheme procedure and a Python builtin require
a binding. For example, `filter` raises an unbound-identifier error until it
is imported or defined. Use `builtins..filter` to access Python's iterator,
in a module that has the dot syntax.

## Keyword arguments

`(scheme python)` re-exports the three keyword forms from the withdrawn
[SRFI 177](https://srfi.schemers.org/srfi-177/) and the first-class
`apply/kw` procedure from
[`(ocotillo keywords)`](https://vidjuheffex.github.io/ocotillo/docs/reference/ocotillo_keywords/).

```scheme
(import (scheme base) (scheme python) (only json dumps))

(define data (make-dict "level" 4))
(call/kw dumps data (indent 2 sort-keys #t))

;; The final mapping is evaluated at runtime, like Python's **options.
(define options (make-dict "indent" 2 "sort_keys" #t))
(apply/kw dumps data options)

;; A Scheme association list works as well.
(apply/kw dumps data '((indent . 2) (sort-keys . #t)))
```

`apply/kw` accepts zero or more positional arguments followed by a required
keyword association list or Python mapping. An empty list means no keywords.
Association lists use Scheme symbols as keys; for Python procedures, hyphens
translate to underscores just as in `call/kw`. Python mapping keys are passed
unchanged to Python procedures. Duplicate alist keys (including collisions
after translation) raise an error.

For Scheme keyword procedures, association list symbols and mapping strings
name keywords by their Scheme source spelling, including distinct names such
as `wave-height` and `wave_height`. The extension can be used without importing
`(scheme python)`.

The old `(call/kw proc arg ... (** options))` unpacking syntax has been
replaced by `(apply/kw proc arg ... options)`. In SRFI 177, `**` is now
an ordinary keyword name, not an unpacking marker.

## The dot syntax

An identifier with a dot in it is an identifier like any other, as R7RS has
it: `(define point.x 1)` defines a variable, and `.x`, `a..b` and `a...` are
names too.

`(scheme python)` exports `dot-syntax`. A program or library that imports it
writes Python access with dots:

```scheme
(import (scheme base) (scheme python))

port.name             ; the attribute `name` of `port`
(.upper "abc")        ; the method `upper` of "abc"
(math..floor 3.5)     ; the name `floor` in the module `math`
math..floor.__name__  ; an attribute of it
```

`(import (only (scheme python) dot-syntax))` brings the syntax alone, and
`(import (except (scheme python) dot-syntax))` brings the library without it.

- It belongs to the module that imports it. A library with the dot syntax
  can be used from one without, and the other way round. A macro's template
  keeps the meaning it has in the library that wrote it.
- Only a name with one of those shapes reaches into Python. `a...` is still a
  variable. A name that does can't also be a variable there, so
  `(define a.b 1)` sets the attribute `b` of `a`.
- A quoted name is the same symbol either way: `'a.b` is
  `(string->symbol "a.b")`.
- `eval` reads its expression with the syntax when the environment has the
  binding, as with `(environment '(scheme base) '(scheme python))`.
- In a `syntax-rules` template, only what comes before the first dot is an
  identifier. With a pattern variable `object`, `object.name` is the
  attribute `name` of what `object` matched.

This is an extension, and R7RS programs don't see it. R7RS has no form that
changes how identifiers are read, so `dot-syntax` isn't a macro a library
could write. It is a binding the compiler looks for, like `else`.

## The `(scheme python)` library

Scheme lists are pairs and Scheme hash tables are SRFI 69 tables, so a
Python API that wants a `list`, `tuple` or `dict` needs a conversion.
`(scheme python)` exports:

- Keyword arguments: `call/kw`, `lambda/kw`, `define/kw`, and `apply/kw`.
- Conversions: `list->python-list`, `python-list->list`, `vector->python-list`,
  `python-list->vector`, `list->tuple`, `tuple->list`, `vector->tuple`,
  `tuple->vector`, `dict->hash-table` and `hash-table->dict`.
- Dictionaries: `make-dict`, `dict?`, `dict-ref`, `dict-ref/default`,
  `dict-set!`, `dict-delete!`, `dict-exists?`, `dict-keys`, `dict-values`,
  `dict-items`, `dict-copy` and `dict-update!`.
- Tuples and items: `make-tuple`, `tuple?`, `tuple-ref`, `tuple-length`,
  `item-ref`, `item-set!` and `item-delete!`.
- Objects and classes: `attribute-ref`, `attribute-ref/default`,
  `attribute-set!`, `attribute-delete!`, `attribute-exists?`, `method-ref`,
  `call-method`, `make-object`, `object?`, `class?`, `object-class`,
  `class-name`, `is-a?` and `subclass?`.
- `dot-syntax`, described above.

A vector is a Python list, a bytevector is a `bytearray`, and a string
literal is a `str`. [R7RS status](r7rs.md) has the details for strings,
symbols and numbers.

## Names in Python

A Scheme variable is a Python variable, so each name has a Python spelling
(`ocotillo/names.py`):

| Scheme | Python | |
| --- | --- | --- |
| `x`, `double_sided`, `__file__` | the same | A Python name is itself. |
| `count-down` | `count__down` | A hyphen between letters or digits is two underscores. |
| `null?` | `null_Zq_` | Any other character is a word between `_Z` and `_`. |
| `set-car!` | `set__car_Zbang_` | |
| `list->vector` | `list_Zto_vector` | |
| `*` | `_Zstar_` | |
| `a,b` | `a_Zx2c_b` | A character with no word is its code point. |
| `point.x` | `point_Zdot_x` | |
| `if` | `_Z_kw_if` | A Python keyword gets a prefix. |

No two names have one spelling. A name written with a spelling in it, such
as `count__down` or `null_Zq_`, is still its own identifier and symbol: its
underscores are spelled out (`count_Zu__Zu_down`). The compiler's own names
start with `_Z_`, which no Scheme name's spelling does.

`ocotillo.names.munge` gives the Python name of a Scheme name, and
`demunge` the Scheme name of a Python one.

## Using Scheme from Python

Importing `ocotillo` lets Python's `import` find Scheme libraries. The
bundled ones are modules such as `scheme_base` and `srfi1`, and a project's
own are named the same way, so `(shapes)` is `shapes` and `(world terrain)`
is `world_terrain`:

```python
import ocotillo
import shapes  # compiles src/shapes.sld the first time

shapes.area(3, 4)  # => 12
```

A name Python can't write, such as `unit-square?`, is an attribute under its
[Python spelling](#names-in-python), `shapes.unit__square_Zq_`.

Python looks for a project's libraries in the directories that its
`pyproject.toml` lists, each relative to that file:

```toml
[tool.ocotillo]
library-path = ["src"]
```

The project is looked for from the working directory.
[Where libraries are found](repl.md#where-libraries-are-found) has the rest
of the search, and [the cache](repl.md#the-cache) says where the compiled
libraries are kept. Libraries from Akku packages have private module names,
so Python doesn't import those by name.

`ocotillo.run` runs a program from a file as the `ocotillo` command does. The
program is `__main__`, and the list is the rest of its command line:

```python
ocotillo.run("src/main.scm", ["--level", "forest"])
```

Its libraries are looked for beside it and in the project around it.
`ocotillo.repl()` starts the REPL.

To run source text instead of a file, use a session:

```python
scheme = ocotillo.Session()
scheme.run("""
(import (scheme base))
(define (count-down n) (if (= n 0) 'liftoff (count-down (- n 1))))
""")
scheme.env["count__down"](100_000)  # => liftoff
```

`ocotillo.Session(globals).run(source)` compiles and runs source text in a
module's globals, as a console does.

`ocotillo.transpile_scheme_file(path, output_dir=directory)` compiles one
file and writes its Python to `directory`, or beside the source without one.
To reload a Scheme library already imported into Python, call
`importlib.reload(library_module)`. Scheme importers then see the current
values of its exported variables and procedures. Forms that use a changed
macro need to be compiled again.
