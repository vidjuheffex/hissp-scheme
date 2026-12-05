"""Scheme reader extensions for this project.

The important boundary in this repo is:

    Lissp source text -> reader -> Hissp forms -> compiler -> Python

Most of the Scheme surface is implemented as normal Hissp macros in
`src/scheme_base.sld`. A macro can only see forms after the reader has already
parsed tokens, though. That means reader-level conflicts cannot be solved by
ordinary prelude bindings.

The concrete conflict that forced this file is SRFI-1's `list=` procedure.
Raw Hissp uses a trailing `=` token for keyword-argument syntax:

    (foo x= 1)  ; roughly foo(x=1)

So bare `(list= = xs ys)` is not read as "call the symbol `list=`"; the first
token becomes a `Kwarg(k='list', v='=')`. By the time macros run, the damage is
done. This wrapper keeps Hissp behavior everywhere except the one context where
Scheme needs a trailing-`=` symbol: operator position.
"""

from __future__ import annotations

import re
import sys
from contextvars import ContextVar
from hashlib import sha256
from pathlib import Path, PurePath

from hissp.compiler import Compiler
from hissp.reader import TOKENS, Comment, Kwarg, Lexer, Lissp, Parser, _Unquote

from hissp_scheme import names
from hissp_scheme.compiler import SchemeCompiler
from hissp_scheme.macro.quote import (
    BYTEVECTOR_LITERAL,
    QUOTE,
    VECTOR_LITERAL,
    is_string_literal_form,
    list_form,
)
from hissp_scheme.runtime.numeric_syntax import number_literal
from hissp_scheme.runtime.scheme_bootstrap_runtime import compiling_source, library_forms


SCHEME_PRELUDE_TAG = "scheme..prelude#:"
SCHEME_BOOTSTRAP_PRELUDE_TAG = "scheme_bootstrap..prelude#:"
SCHEME_PRELUDE_TAGS = (SCHEME_PRELUDE_TAG, SCHEME_BOOTSTRAP_PRELUDE_TAG)
SCHEME_SOURCE_SUFFIXES = {".scm", ".sld"}
_LITERAL_PREFIXES = {"#", "#u8"}
source_dependencies: ContextVar[dict[str, str] | None] = ContextVar(
    "source_dependencies", default=None
)


def _uses_scheme_language(code: str, filename: str | None = None) -> bool:
    """Return true when source should use Scheme reader semantics."""

    return _is_scheme_source_filename(filename) or any(
        tag in code for tag in SCHEME_PRELUDE_TAGS
    )


def _is_scheme_source_filename(filename: str | None) -> bool:
    """Return true for ordinary Scheme source files."""

    return bool(filename and Path(filename).suffix in SCHEME_SOURCE_SUFFIXES)


def _needs_implicit_scheme_prelude(code: str, filename: str | None = None) -> bool:
    """Return true when a `.scm`/`.sld` file needs the reader prelude injected."""

    return _is_scheme_source_filename(filename) and not any(
        tag in code for tag in SCHEME_PRELUDE_TAGS
    )


def _source_text(path: Path) -> str:
    """Read UTF-8 source, skipping an initial interpreter line."""
    source = path.read_text("utf8")
    if (dependencies := source_dependencies.get()) is not None:
        dependencies[str(path.absolute())] = sha256(source.encode("utf8")).hexdigest()
    return re.sub(r"^#!.*\n", "", source)


def read_scheme_source_forms(path: Path | str) -> tuple:
    """Read a Scheme source fragment as forms without evaluating it."""

    path = Path(path)
    reader = SchemeFragmentLissp(filename=str(path.resolve(strict=True)))
    return tuple(reader.reads(_source_text(path)))


def _quote_atom(form, symbols=False):
    """Return a runtime expression for one quoted Scheme atom."""

    if type(form) is Kwarg and form.v in {"QzQUERY_", "?"}:
        form = f"{form.k}QzEQ_QzQUERY_"
    if symbols:
        return (QUOTE, form)
    if isinstance(form, str):
        if is_string_literal_form(form):
            return form
        return ("quote", form)
    return form


def _scheme_quote(form, symbols=False):
    """Lower quoted reader data into a runtime expression.

    In Scheme source (`symbols=True`) the whole datum becomes a `QUOTE` macro
    form, which produces `Pair` lists and interned `Symbol`s when compiled.

    Bootstrap-dialect files (`scheme_bootstrap..prelude#:`) build Hissp code
    with quote, so there quoted symbols stay plain Hissp strings and only list
    structure is lowered:

        '(1 2 3)     -> (scheme_pairs.scheme_list 1 2 3)
        '(1 2 . 3)   -> (scheme_pairs.list_star 1 2 3)
        'symbol      -> ordinary Hissp quoted symbol

    The empty list remains Python's empty tuple `()`, which is already the
    empty-list sentinel used by `src/scheme_pairs.sld`.
    """

    if symbols:
        return (QUOTE, form)

    if not isinstance(form, tuple):
        return _quote_atom(form)

    if not form:
        return ()

    if len(form) >= 3 and form[-2] == ".":
        tail = _scheme_quote(form[-1])
        items = form[:-2]
    elif "." in form:
        raise SyntaxError("dot may only appear before the final tail in quoted lists")
    else:
        tail = ()
        items = form

    return list_form(tuple(_scheme_quote(item) for item in items), tail)


def _scheme_list_expr(items, tail=()):
    """Build a `Pair` expression from already-lowered item expressions."""

    return list_form(tuple(items), tail)


def _scheme_quasiquote(form, *, in_list=False, symbols=False, depth=1):
    """Lower Scheme quasiquote into runtime Pair construction.

    Hissp's reader already recognizes backtick, comma, and comma-at, but its
    default semantics are macro-template semantics. For Scheme source files
    we reinterpret the raw template payload as runtime list construction:

        `(1 ,x 3)    -> (cons 1 (cons x (cons 3 ())))
        `(1 ,@xs 4)  -> (append (list 1) xs (list 4))

    Nested templates increase the depth. Each comma removes one level, and
    active splices contribute elements to the surrounding list or vector.
    """

    if type(form) is _Unquote:
        if form.target == ":?":
            return form.value
        if form.target == ":*":
            if in_list:
                return form
            raise SyntaxError("unquote-splicing not in list")
        raise SyntaxError(f"unsupported unquote target: {form.target}")

    if not isinstance(form, tuple):
        return _quote_atom(form, symbols)
    if not form:
        return ()

    head = form[0]
    if head == BYTEVECTOR_LITERAL:
        return form
    vector = head == VECTOR_LITERAL
    items = form[1:] if vector else form
    tail = ()
    if symbols and head in ("quasiquote", "unquote", "unquoteQzH_splicing"):
        if len(form) != 2:
            raise SyntaxError(f"{head} requires one operand")
        if head != "quasiquote" and depth == 1:
            value = _scheme_form(form[1], symbols=True, lower_templates=True)
            if head == "unquote":
                return value
            if not in_list:
                raise SyntaxError("unquote-splicing not in list or vector")
            return _Unquote(":*", value)
        depth += 1 if head == "quasiquote" else -1
    elif head == QUOTE:
        items = ("quote", *form[1:])
    if not vector and len(items) >= 3 and items[-2] == ".":
        tail = _scheme_quasiquote(items[-1], symbols=symbols, depth=depth)
        items = items[:-2]
    elif "." in items:
        raise SyntaxError(
            "dot may only appear before the final tail in quasiquoted lists"
        )

    segments = []
    normal_items = []
    saw_splice = False

    def flush_normal_items():
        if normal_items:
            segments.append(_scheme_list_expr(normal_items))
            normal_items.clear()

    for item in items:
        lowered = _scheme_quasiquote(item, in_list=True, symbols=symbols, depth=depth)
        if type(lowered) is _Unquote and lowered.target == ":*":
            saw_splice = True
            flush_normal_items()
            segments.append(lowered.value)
        else:
            normal_items.append(lowered)

    if not saw_splice:
        result = _scheme_list_expr(normal_items, tail)
    else:
        flush_normal_items()
        if tail != ():
            segments.append(tail)
        result = (
            segments[0]
            if len(segments) == 1
            else ("scheme_pairs..scheme_append", *segments)
        )
    return ("scheme_pairs..list_to_vector", result) if vector else result


def _scheme_form(form, symbols=False, *, lower_lambda=True, lower_templates=False):
    """Rewrite parsed forms that need Scheme-level reader semantics.

    `symbols` selects Scheme quote semantics (see `_scheme_quote`).
    """

    if type(form) is Kwarg and form.v in {"QzQUERY_", "?"}:
        return f"{form.k}QzEQ_QzQUERY_"

    if isinstance(form, str):
        return names.rename_keyword(form)

    if isinstance(form, tuple) and len(form) == 2 and form[0] == "quote":
        if symbols or isinstance(form[1], tuple):
            return _scheme_quote(form[1], symbols)
        if is_string_literal_form(form[1]):
            return form[1]

    def rewrite_expression(value):
        # Leave datum structure intact until its enclosing quotation is known.
        if type(value) is Kwarg and value.v in {"QzQUERY_", "?"}:
            return f"{value.k}QzEQ_QzQUERY_"
        if type(value) is _Unquote or type(value) is Kwarg:
            return value
        if not isinstance(value, tuple):
            return value
        if symbols and value and value[0] == "quasiquote":
            if not lower_templates:
                return value
            if len(value) != 2:
                raise SyntaxError("quasiquote requires one operand")
            return _scheme_quasiquote(value[1], symbols=True)
        if (
            symbols
            and lower_templates
            and value
            and value[0] in ("unquote", "unquoteQzH_splicing")
        ):
            raise SyntaxError("unquote outside of template")
        if value and value[0] in (
            "quote",
            QUOTE,
            "import",
            VECTOR_LITERAL,
            BYTEVECTOR_LITERAL,
        ):
            return value
        value = tuple(rewrite_expression(item) for item in value)
        value = _collapse_question_suffix_symbols(value)
        if lower_lambda and value and value[0] == "lambda":
            return ("schemeQzH_lambda", *value[1:])
        return value

    return rewrite_expression(form)


def _collapse_question_suffix_symbols(items: tuple) -> tuple:
    """Recover `name=?`-style identifiers split by Hissp's kwarg reader."""

    result = []
    index = 0
    while index < len(items):
        item = items[index]
        if (
            index + 1 < len(items)
            and isinstance(item, str)
            and item.endswith("QzEQ_")
            and items[index + 1] == "QzQUERY_"
        ):
            result.append(f"{item}QzQUERY_")
            index += 2
        else:
            result.append(item)
            index += 1
    return tuple(result)


_CHARACTER_NAMES = {
    "alarm": "\a",
    "backspace": "\b",
    "delete": "\x7f",
    "escape": "\x1b",
    "newline": "\n",
    "null": "\0",
    "return": "\r",
    "space": " ",
    "tab": "\t",
}


def _character_literal(token):
    """The character for a `#\\...` token. Characters are one-character strings."""

    name = token[2:]
    if len(name) == 1:
        return name
    if name in _CHARACTER_NAMES:
        return _CHARACTER_NAMES[name]
    if name[:1] in "xX":
        try:
            return chr(int(name[1:], 16))
        except ValueError:
            pass
    raise SyntaxError(f"unknown character name: {token}")


class SchemeLexer(Lexer):
    """Recognize Scheme bar identifiers before the Hissp fragment rule."""

    _bar_identifier = re.compile(r"\|(?:[^|\\]|\\[\s\S])*\|")

    def _it(self):
        pos = 0
        while pos < len(self.code):
            if self.code[pos] == "|":
                match = self._bar_identifier.match(self.code, pos)
                if match is None:
                    raise SyntaxError("unterminated bar identifier", self.position(pos))
                kind = "bar_identifier"
            else:
                match = TOKENS.match(self.code, pos)
                kind = match.lastgroup
            pos = match.end()
            if kind == "kwarg" and self.code.startswith("?", pos):
                suffix = TOKENS.match(self.code, pos)
                if suffix.group() == "?":
                    pos = suffix.end()
                    yield "bare", match.group() + "?", pos
                    continue
            yield kind, match.group(), pos


class SchemeParser(Parser):
    """Parser variant that recovers trailing-`=` symbols in call position.

    Hissp's parser represents `name=` as `Kwarg("name", next_form)`. That is
    correct for argument position, but wrong for Scheme procedure names such as
    `list=`.

    This override intentionally makes the smallest possible change:

    - If the first form inside parentheses is a `Kwarg`, treat it as a callable
      symbol ending in `=`.
    - Leave all other `Kwarg` forms untouched so ordinary Hissp keyword syntax
      still works outside operator position.

    Example:

        (list= = xs ys)

    Raw Hissp sees:

        (Kwarg(k="list", v="QzEQ_"), "xs", "ys")

    Scheme rewrites that to:

        ("listQzEQ_", "QzEQ_", "xs", "ys")

    That is the normal munged symbol for `list=`, followed by the comparator
    `=` and the list arguments.
    """

    def __next__(self):
        form = super().__next__()
        if getattr(self.lissp, "scheme_symbols", False):
            return _scheme_form(form, symbols=True, lower_templates=True)
        return form

    def _open(self) -> tuple:
        # Delegate normal parenthesized-form parsing to Hissp first. This keeps
        # comments, nesting, quote/template behavior, reader tags, and ordinary
        # keyword forms exactly as Hissp defines them.
        form = super()._open()

        # Only repair operator position. `(foo x= 1)` still contains a Kwarg in
        # argument position and remains Hissp keyword syntax. `(list= = xs ys)`
        # has the Kwarg as the operator, so we reinterpret it as a Scheme
        # symbol name ending in `=`. Hissp also splits identifiers like
        # `string=?` as `string=` followed by `?`; in operator position that is
        # a single Scheme identifier, not a procedure plus an extra formal.
        if form and type(form[0]) is Kwarg:
            kwarg = form[0]
            if kwarg.v in {"QzQUERY_", "?"}:
                return (f"{kwarg.k}QzEQ_QzQUERY_", *form[1:])
            return (f"{kwarg.k}QzEQ_", kwarg.v, *form[1:])

        return form

    def bare(self, v: str):
        if getattr(self.lissp, "scheme_symbols", False) and v in {"None", "True", "False"}:
            # Preserve the spelling for quote before Hissp applies literal_eval.
            return v
        if getattr(self.lissp, "scheme_quote_lists", False):
            if v.startswith("#\\"):
                return f"({_character_literal(v)!r})"
            number = number_literal(v)
            if number is not None:
                return number
        return super().bare(v)

    def _scheme_string(self, token: str) -> str:
        """Translate Scheme hex escapes before Hissp reads the string."""
        def translate(match: re.Match[str]) -> str:
            digits = match[1]
            if digits is None:
                return match[0]
            value = int(digits, 16)
            if value > 0x10FFFF or 0xD800 <= value <= 0xDFFF:
                raise SyntaxError("invalid Unicode scalar value", self.position())
            return f"\\U{value:08x}"

        # Match other escape pairs too, so an escaped backslash stays literal.
        return self._unicode(re.sub(r"\\x([0-9a-fA-F]+);|\\[\s\S]", translate, token))

    def _template(self, v: str):
        if not getattr(self.lissp, "scheme_quote_lists", False):
            return super()._template(v)
        with self.gensym_context():
            return _scheme_quasiquote(
                self._pull(v), symbols=getattr(self.lissp, "scheme_symbols", False)
            )

    def _parse(self):
        if not getattr(self.lissp, "scheme_quote_lists", False):
            yield from super()._parse()
            return

        symbols = getattr(self.lissp, "scheme_symbols", False)
        # `#(` and `#u8(` lex as a bare `#`/`#u8` directly followed by `(`.
        # Hold the bare token until the next one shows whether a literal starts.
        literal_prefix = None
        for k, v, self._pos in self.tokens:
            if literal_prefix is not None:
                prefix, literal_prefix = literal_prefix, None
                if k == "open":
                    head = VECTOR_LITERAL if prefix == "#" else BYTEVECTOR_LITERAL
                    yield (head, *self._open())
                    continue
                yield _scheme_form(self.bare(prefix), symbols)
            if k == "bare" and v in _LITERAL_PREFIXES:
                literal_prefix = v
                continue
            if k == "whitespace":
                continue
            if k == "comment":
                form = Comment(v)
            elif k == "badspace":
                raise self._badspace(v)
            elif k == "open":
                form = self._open()
            elif k == "close":
                return self._close()
            elif k == "template":
                form = ("quasiquote", self._pull(v)) if symbols else self._template(v)
            elif k == "unquote":
                if symbols:
                    head = "unquote" if v == "," else "unquoteQzH_splicing"
                    form = (head, self._pull(v))
                else:
                    form = self._unquote(v)
            elif k == "quote":
                form = "quote", self._pull(v)
            elif k == "inject":
                form = self._inject(v)
            elif k == "discard":
                self._pull(v)
                continue
            elif k == "gensym":
                form = self._gensym(self._pull(v))
            elif k == "tag":
                form = self._tag(self._pull(v), v)
            elif k == "unicode":
                form = self._scheme_string(v)
            elif k == "bar_identifier":
                from hissp_scheme.runtime.datum_reader import read
                from hissp_scheme.runtime.ports import open_input_string

                symbol = read(open_input_string(v))
                form = str(symbol)
                # Keep punctuation such as the dotted-tail marker and the
                # boolean spellings distinct from reader syntax.
                if not form.isidentifier() or form in {"QzHASH_t", "QzHASH_f"}:
                    form = "".join(f"Qz{ord(char):#X}_" for char in symbol.name)
            elif k == "fragment":
                form = self._fragment(v)
            elif k == "continue":
                raise self._continue()
            elif k == "badfrag":
                raise SyntaxError("unpaired |", self.position())
            elif k == "control":
                form = self.escape(v)
            elif k == "bare":
                form = self.bare(v)
            elif k == "error":
                raise self._error(k)
            else:
                # Scheme has ordinary identifiers that end in `=`, such as
                # SRFI-1's `list=` and `lset=`. Hissp reserves trailing `=` for
                # Python keyword syntax. Scheme code uses SRFI-177 `call/kw`
                # instead, so inside Scheme files a trailing `=` token is a
                # symbol everywhere, not a Python keyword marker.
                form = self.bare(v)

            if getattr(self.lissp, "scheme_quote_lists", False):
                # In Scheme source, wait for the enclosing form to distinguish
                # a lambda expression from an import rename such as (lambda fn).
                form = _scheme_form(
                    form, symbols, lower_lambda=not symbols
                )
            yield form
        if literal_prefix is not None:
            yield _scheme_form(self.bare(literal_prefix), symbols)
        self._check_depth()


class SchemeLissp(Lissp):
    """A `Lissp` reader/compiler facade using `SchemeParser`.

    Hissp's public `Lissp` class already separates `reads` from `parse`, so we
    can swap only the parser class without monkeypatching the global Hissp
    package. Code that imports Hissp directly remains unchanged; only our
    launcher opts into this dialect.
    """

    def reads(self, code: str) -> SchemeParser:
        if getattr(self, "scheme_symbols", False):
            return self.parse(SchemeLexer(code, self.filename))
        return super().reads(code)

    def parse(self, tokens: Lexer) -> SchemeParser:
        compiler = SchemeCompiler if getattr(self, "scheme_symbols", False) else Compiler
        if type(self.compiler) is not compiler:
            self.compiler = compiler(self.qualname, self.env, self.compiler.evaluate)
        return SchemeParser(self, tokens)

    def top_level_forms(self, forms):
        """Yield library body forms separately so each can bind syntax for the next."""
        for form in forms:
            if isinstance(form, tuple) and len(form) >= 2 and form[0] == "defineQzH_library":
                bootstrap = sys.modules.get("scheme_bootstrap")
                macro = getattr(getattr(bootstrap, "_macro_", None), form[0], None)
                namespace = self.env.get("_macro_")
                if macro is not None and getattr(namespace, form[0], None) is macro:
                    yield from library_forms(self.env, form[2:])
                    continue
            yield form

    def compile_source(self, code: str) -> str:
        """Compile successive top-level forms in the current dialect."""
        forms = self.reads(code)
        return self.compiler.compile(self.top_level_forms(forms))

    def compile(self, code: str) -> str:
        previous = getattr(self, "scheme_quote_lists", False)
        previous_symbols = getattr(self, "scheme_symbols", False)
        self.scheme_quote_lists = _uses_scheme_language(code, self.filename)
        # Bootstrap-dialect files build Hissp code with quote, so quoted
        # symbols there stay plain Hissp strings.
        self.scheme_symbols = (
            self.scheme_quote_lists and SCHEME_BOOTSTRAP_PRELUDE_TAG not in code
        )
        if _needs_implicit_scheme_prelude(code, self.filename):
            code = f"{SCHEME_PRELUDE_TAG}\n{code}"
        try:
            with compiling_source(self.filename):
                return self.compile_source(code)
        finally:
            self.scheme_quote_lists = previous
            self.scheme_symbols = previous_symbols


class SchemeFragmentLissp(SchemeLissp):
    """Read Scheme in an existing environment, preserving its macro bindings."""

    scheme_quote_lists = True
    scheme_symbols = True

    def compile(self, code: str) -> str:
        with compiling_source(self.filename):
            return self.compile_source(code)


def evaluate_scheme_file(path: Path, env: dict) -> None:
    """Read, compile, and execute successive forms in the given Scheme globals."""
    path = path.resolve(strict=True)
    filename = str(path)
    reader = SchemeFragmentLissp(
        env=env, qualname=env.get("__name__", "__main__"), filename=filename
    )
    with compiling_source(filename):
        for form in reader.top_level_forms(reader.reads(_source_text(path))):
            # Execute directly so Scheme handlers receive errors from loaded code.
            python = reader.compiler.compile([form])
            exec(compile(python, filename, "exec"), env)


def transpile_scheme_file(
    path: Path | str,
    package: str | None = None,
    output_dir: Path | str | None = None,
) -> Path:
    """Transpile one Scheme or Hissp-bridge source file with the Scheme reader.

    This mirrors `hissp.reader.transpile_file`, but uses `SchemeLissp`.
    Keeping a local copy matters because support modules need the same reader
    rules as the entrypoint. Otherwise `main.scm` could understand `list=`
    while `(scheme base)` or `terrain_app.sld` could not.

    Hissp compilation evaluates top-level forms because macros can affect later
    forms in the same file. This is normal for Hissp, but it also means modules
    should avoid top-level application side effects. `terrain_app.sld`
    therefore defines `(run)` instead of launching Ursina during transpilation.
    """

    # Resolve strictly so generated `.py` files always sit next to a real source
    # file, matching Hissp's own transpiler behavior.
    path = Path(path).resolve(strict=True)

    # Hissp uses the module qualname during macro qualification and gensym
    # generation. For `src/foo.sld`, the default qualname is `foo`.
    qualname = f"{package or ''}{'.' if package else ''}{PurePath(path.name).stem}"

    # `evaluate=True` is required for files defining macros or reader tags:
    # later forms may depend on earlier macro definitions having run.
    reader = SchemeLissp(qualname=qualname, evaluate=True, filename=str(path))
    reader.env["__file__"] = str(path)

    # Preserve the standard shebang-stripping behavior from Hissp's transpiler.
    python = reader.compile(_source_text(path))

    # The generated Python is an implementation artifact. `.gitignore` keeps it
    # out of source control for project-owned Lissp modules.
    if output_dir is None:
        py = path.with_suffix(".py")
    else:
        py = Path(output_dir).resolve()
        py.mkdir(parents=True, exist_ok=True)
        py = py / f"{path.stem}.py"
    py.write_text(python, "utf8")

    # Point generated modules at the generated Python path after compilation.
    # During compilation, `__file__` intentionally points at the source file so
    # macros such as `define-library` can resolve source-relative includes.
    reader.env["__file__"] = str(py)
    return py
