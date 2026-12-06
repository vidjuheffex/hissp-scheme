"""Macro-expander substrate for Scheme syntax forms.

This is ordinary Python on purpose. It implements the language substrate used
by `scheme_base.sld` for `define-syntax`, `syntax-rules`, local syntax
bindings, and the small procedural `syntax-case` hook.
"""

import builtins
import itertools
from contextvars import ContextVar
from dataclasses import dataclass

from hissp.compiler import ENV

from hissp_scheme import names
from hissp_scheme.names import INTEGRATED_PRIMITIVES
from hissp_scheme.macro.quote import QUOTE

_QUOTE_HEADS = ("quote", QUOTE)


WILDCARD = "_"
_gensym_counter = itertools.count(1)


DEFAULT_STABLE_IDENTIFIERS = {
    # Special forms and Scheme macro names that should remain visible to the
    # target expansion environment.
    "quote",
    "if",
    "begin",
    "lambda",
    "schemeQzH_lambda",
    "let",
    "letQzSTAR_",
    "letrec",
    "letrecQzSTAR_",
    "do",
    "guard",
    "parameterize",
    "raise",
    "define",
    "defineQzH_syntax",
    "letQzH_syntax",
    "letrecQzH_syntax",
    "syntaxQzH_rules",
    "setQzBANG_",
    "import",
    "include",
    "and",
    "or",
    "when",
    "unless",
    "cond",
    "case",
    "caseQzH_dispatch",
    "defineQzH_recordQzH_type",
    "defineQzH_values",
    "letQzH_values",
    "letQzSTAR_QzH_values",
    "condQzH_expand",
    "includeQzH_ci",
    "syntaxQzH_error",
    "else",
    # Boolean constants installed by the base prelude.
    "QzHASH_t",
    "QzHASH_f",
    # Common operators.
    "QzPLUS_",
    "QzH_",
    "QzSTAR_",
    "QzSOL_",
    "QzEQ_",
    "QzLT_",
    "QzGT_",
    "QzLT_QzEQ_",
    "QzGT_QzEQ_",
    "opQzHASH_contains",
    # Core pair/list procedures. SRFI procedures are intentionally not listed
    # here: libraries must import the SRFIs they use, and SRFI-specific stable
    # identifiers should come from the macro definition site or explicit
    # syntax-rules literals.
    "cons",
    "list",
    "car",
    "cdr",
    "pairQzQUERY_",
    "nullQzQUERY_",
    "append",
    "reverse",
    "length",
}


class MatchFailure(Exception):
    # Internal control-flow exception used to backtrack between syntax-rules
    # clauses. User-facing errors are raised as SyntaxError by the public
    # transformer when no rule matches.
    pass


def cell(value=False):
    return [value]


def cell_ref(value):
    return value[0]


def cell_set(value, item):
    value[0] = item
    return item


def _is_symbol(value):
    # Hissp represents identifiers as strings after reading/munging. String
    # literals are also strings, but the reader represents them as strings that
    # look like Python string forms, e.g. \"('hello')\". They can still be bound
    # as pattern data, which is acceptable for macro matching.
    return isinstance(value, str)


_ellipsis_identifier = ContextVar("syntax_rules_ellipsis", default=Ellipsis)
_NO_ELLIPSIS = object()


def _is_ellipsis(value):
    # The Hissp reader turns source `...` into Python's Ellipsis singleton.
    return value == _ellipsis_identifier.get()


def _is_literal_string_form(value):
    # Hissp represents string literals as strings containing a Python string
    # expression. These are data, not identifiers, so hygiene must never rename
    # them.
    return (
        isinstance(value, str)
        and len(value) >= 2
        and value[0] == "("
        and value[1] == chr(39)
    )


def _is_define_syntax_form(form):
    # Internal syntax definitions arrive here as ordinary reader data. The
    # spelling is already Hissp-munged because source `define-syntax` is not a
    # legal Python identifier.
    return isinstance(form, tuple) and len(form) == 3 and form[0] == "defineQzH_syntax"


def _is_define_form(form):
    return isinstance(form, tuple) and len(form) >= 3 and form[0] == "define"


def _definition_name(form):
    if not _is_define_form(form):
        return None
    head = form[1]
    if isinstance(head, str):
        if len(form) != 3:
            raise SyntaxError("value-style internal define requires exactly one value")
        return head
    if isinstance(head, tuple) and head and isinstance(head[0], str):
        return head[0]
    raise SyntaxError("internal define requires an identifier or function head")


def _definition_value_form(form):
    head = form[1]
    if isinstance(head, str):
        return form[2]
    return ("schemeQzH_lambda", tuple(head[1:]), *form[2:])


def _formal_names(formals):
    if isinstance(formals, str):
        return {formals}
    if not isinstance(formals, tuple):
        return set()
    names = set()
    for item in formals:
        if item == ".":
            continue
        if isinstance(item, str):
            names.add(item)
    return names


CELL_PREFIX = "_Qzcell_"
# Capture the setter alongside the cells so a loop can mutate a local without
# looking up its runtime module on each iteration.
_CELL_SET = "_Qzscheme_cell_set"
_CELL_SET_BINDING = (_CELL_SET, "hissp_scheme.macro.syntax_rules..cell_set")


def _new_cell_name(name):
    return f"{CELL_PREFIX}{next(_gensym_counter)}_{name}"


def cell_ref_form(cell_name):
    # A raw Python fragment rather than a call: cell reads sit on hot paths such
    # as named-let loop variables.
    return f"{cell_name}[0]"


def cell_name_from_ref_form(form):
    # Inverse of `cell_ref_form`, used by `set!` when a macro passes an already
    # rewritten local reference as its target.
    if isinstance(form, str) and form.startswith(CELL_PREFIX) and form.endswith("[0]"):
        return form[:-3]
    return None


def _rewrite_internal_definition_symbol(symbol, cells):
    if symbol in cells:
        return cell_ref_form(cells[symbol])

    for name in sorted(cells, key=len, reverse=True):
        prefix = f"{name}."
        if not symbol.startswith(prefix):
            continue
        value = cell_ref_form(cells[name])
        for attribute in symbol[len(prefix) :].split("."):
            value = ("getattr", value, f"('{attribute}')")
        return value

    return symbol


def _without(mapping, names):
    if not names:
        return mapping
    return {name: value for name, value in mapping.items() if name not in names}


def _binding_pair_names(bindings):
    return [
        binding[0]
        for binding in bindings
        if isinstance(binding, tuple) and binding and isinstance(binding[0], str)
    ]


# SRFI-177 forms. In `(call/kw f arg ... (name value ...))` the names are
# keywords, not references, and `lambda/kw`/`define/kw` bind their keywords
# like parameters: `(lambda/kw (a b (key ...)) body ...)`.
CALL_KW = "callQzSOL_kw"
LAMBDA_KW = "lambdaQzSOL_kw"
DEFINE_KW = "defineQzSOL_kw"


def _is_keyword_mapping(keywords):
    return (
        isinstance(keywords, tuple)
        and len(keywords) == 2
        and keywords[0] == "QzSTAR_QzSTAR_"
    )


def _call_kw_expressions(form):
    function, *positional, keywords = form[1:]
    expressions = [function, *positional]
    if _is_keyword_mapping(keywords):
        expressions.append(keywords[1])
    elif isinstance(keywords, tuple):
        expressions.extend(keywords[1::2])
    return expressions


def _keyword_formal_names(formals):
    if not isinstance(formals, tuple):
        return set()
    names = _formal_names(formals)
    if formals and isinstance(formals[-1], tuple):
        names |= {item for item in formals[-1] if isinstance(item, str)}
    return names


def _body_definition_names(body):
    """Names bound throughout a Scheme body by its internal definitions."""
    bound = set()
    for form in body:
        if _is_define_form(form):
            bound.add(_definition_name(form))
        elif _is_define_syntax_form(form):
            bound.add(form[1])
        elif isinstance(form, tuple) and form and form[0] == "begin":
            bound.update(_body_definition_names(form[1:]))
    return bound


def _scoped_parts(form):
    """Describe the lexical scopes of a Scheme binding form.

    Returns a list of `(subform, shadowed_names)` pairs covering every subform
    that should be walked, or `None` when `form` isn't a binding form. Binding
    names themselves are left out so walkers never rewrite them.
    """

    operator = form[0]

    if operator == "syntaxQzH_rules":
        literals, rules = _syntax_rules_form_parts(form)
        literal_names = set(literals)
        parts = []
        for pattern, template in rules:
            # The leading pattern identifier denotes the macro keyword.
            arguments = pattern[1:] if isinstance(pattern, tuple) else ()
            parts.append((template, _pattern_variables(arguments, literal_names)))
        return parts

    if operator in {"schemeQzH_lambda", "lambda"} and len(form) >= 3:
        shadowed = _formal_names(form[1]) | _body_definition_names(form[2:])
        return [(item, shadowed) for item in form[2:]]

    if operator in {"letQzH_syntax", "letrecQzH_syntax"} and len(form) >= 3:
        if not isinstance(form[1], tuple) or not all(
            isinstance(binding, tuple) and len(binding) == 2 for binding in form[1]
        ):
            return None
        bound = set(_binding_pair_names(form[1]))
        init_scope = bound if operator == "letrecQzH_syntax" else set()
        body_scope = bound | _body_definition_names(form[2:])
        return [(rules, init_scope) for _, rules in form[1]] + [
            (item, body_scope) for item in form[2:]
        ]

    if operator == CALL_KW and len(form) >= 3:
        return [(item, set()) for item in _call_kw_expressions(form)]

    if operator == LAMBDA_KW and len(form) >= 3:
        shadowed = _keyword_formal_names(form[1])
        return [(item, shadowed) for item in form[2:]]

    if operator == DEFINE_KW and len(form) >= 3 and isinstance(form[1], tuple):
        shadowed = _keyword_formal_names(form[1][1:])
        return [(item, shadowed) for item in form[2:]]

    if operator == "define" and len(form) >= 3 and isinstance(form[1], tuple):
        shadowed = _formal_names(form[1][1:])
        return [(item, shadowed) for item in form[2:]]

    if operator == "define" and len(form) == 3:
        return [(form[2], set())]

    if operator in {"let", "letQzSTAR_", "letrec", "letrecQzSTAR_"} and len(form) >= 3:
        named = operator == "let" and isinstance(form[1], str)
        bindings = form[2] if named else form[1]
        body = form[3:] if named else form[2:]
        if not isinstance(bindings, tuple):
            return None
        names = _binding_pair_names(bindings)
        all_names = set(names) | _body_definition_names(body) | ({form[1]} if named else set())
        parts = []
        for index, binding in enumerate(bindings):
            if not (isinstance(binding, tuple) and len(binding) == 2):
                continue
            if operator in {"letrec", "letrecQzSTAR_"}:
                init_shadowed = set(names)
            elif operator == "letQzSTAR_":
                init_shadowed = set(names[:index])
            else:
                init_shadowed = set()
            parts.append((binding[1], init_shadowed))
        parts.extend((item, all_names) for item in body)
        return parts

    if operator == "do" and len(form) >= 3 and isinstance(form[1], tuple):
        specs = form[1]
        names = set(_binding_pair_names(specs))
        parts = []
        for spec in specs:
            if isinstance(spec, tuple) and len(spec) >= 2:
                parts.append((spec[1], set()))
                parts.extend((step, names) for step in spec[2:])
        parts.append((form[2], names))
        parts.extend((item, names) for item in form[3:])
        return parts

    return None


def _rebuild_scoped(form, rewrite):
    """Rebuild a binding form, applying `rewrite(subform, shadowed)` to parts."""

    operator = form[0]

    if operator == "syntaxQzH_rules":
        clauses = []
        prefix = 2 if isinstance(form[1], tuple) else 3
        for rule, (template, variables) in zip(form[prefix:], _scoped_parts(form)):
            clauses.append((rule[0], rewrite(template, variables)))
        return (*form[:prefix], *clauses)

    if operator in {"letQzH_syntax", "letrecQzH_syntax"}:
        parts = iter(_scoped_parts(form))
        bindings = tuple((name, rewrite(*next(parts))) for name, _ in form[1])
        return (operator, bindings, *(rewrite(item, scope) for item, scope in parts))

    if operator == CALL_KW:
        function, *positional, keywords = form[1:]
        if _is_keyword_mapping(keywords):
            keywords = (keywords[0], rewrite(keywords[1], set()))
        elif isinstance(keywords, tuple):
            keywords = tuple(
                rewrite(item, set()) if index % 2 else item
                for index, item in enumerate(keywords)
            )
        return (
            operator,
            rewrite(function, set()),
            *(rewrite(item, set()) for item in positional),
            keywords,
        )

    if operator in {"schemeQzH_lambda", "lambda", "define", LAMBDA_KW, DEFINE_KW}:
        parts = _scoped_parts(form)
        head_length = len(form) - len(parts)
        return (
            *form[:head_length],
            *(rewrite(item, shadowed) for item, shadowed in parts),
        )

    if operator in {"let", "letQzSTAR_", "letrec", "letrecQzSTAR_"}:
        named = operator == "let" and isinstance(form[1], str)
        bindings = form[2] if named else form[1]
        body = form[3:] if named else form[2:]
        names = _binding_pair_names(bindings)
        all_names = set(names) | _body_definition_names(body) | ({form[1]} if named else set())
        new_bindings = []
        for index, binding in enumerate(bindings):
            if not (isinstance(binding, tuple) and len(binding) == 2):
                new_bindings.append(binding)
                continue
            if operator in {"letrec", "letrecQzSTAR_"}:
                init_shadowed = set(names)
            elif operator == "letQzSTAR_":
                init_shadowed = set(names[:index])
            else:
                init_shadowed = set()
            new_bindings.append((binding[0], rewrite(binding[1], init_shadowed)))
        head = (operator, form[1]) if named else (operator,)
        return (
            *head,
            tuple(new_bindings),
            *(rewrite(item, all_names) for item in body),
        )

    if operator == "do":
        specs = form[1]
        names = set(_binding_pair_names(specs))
        new_specs = []
        for spec in specs:
            if isinstance(spec, tuple) and len(spec) >= 2:
                new_specs.append(
                    (
                        spec[0],
                        rewrite(spec[1], set()),
                        *(rewrite(step, names) for step in spec[2:]),
                    )
                )
            else:
                new_specs.append(spec)
        return (
            operator,
            tuple(new_specs),
            rewrite(form[2], names),
            *(rewrite(item, names) for item in form[3:]),
        )

    raise AssertionError(f"not a binding form: {operator!r}")


class _LexicalReference(str):
    """Compiler name of a template identifier resolved at its definition site."""


@dataclass(eq=False, frozen=True)
class _LocalKeyword:
    """A local syntax binding retained until a nested template is instantiated."""

    table: dict
    name: str


def _rewrite_rules(form, renames):
    """Attach definition-site bindings to free occurrences in rule templates."""
    captures = {
        name: _LexicalReference(value) if isinstance(value, str) else value
        for name, value in renames.items()
    }
    return _rebuild_scoped(
        form, lambda item, shadowed: rename_locals(item, _without(captures, shadowed))
    )


def syntax_captures(body, candidates):
    """Find enclosing variables referenced freely by local syntax-rules templates."""
    found = set()

    def visit(form, visible, in_template=False):
        if not visible:
            return
        if isinstance(form, str):
            if in_template and form in visible:
                found.add(form)
            return
        if not isinstance(form, tuple) or not form or form[0] in _QUOTE_HEADS:
            return
        in_template = in_template or form[0] == "syntaxQzH_rules"
        parts = _scoped_parts(form)
        if parts is None:
            for item in form:
                visit(item, visible, in_template)
        else:
            for item, shadowed in parts:
                visit(item, visible - shadowed, in_template)

    visible = set(candidates) - _body_definition_names(body)
    for form in body:
        visit(form, visible)
    return found


def _rewrite_internal_definition_references(form, cells):
    if isinstance(form, str):
        return _rewrite_internal_definition_symbol(form, cells)

    if not isinstance(form, tuple) or not form:
        return form

    operator = form[0]
    if operator in _QUOTE_HEADS:
        return form

    if operator == "syntaxQzH_rules":
        return _rewrite_rules(
            form, {name: cell_ref_form(cell) for name, cell in cells.items()}
        )

    if (
        operator in {"setQzBANG_", "set!"}
        and len(form) == 3
        and isinstance(form[1], str)
    ):
        if form[1] in cells:
            return (
                f"({_CELL_SET})",
                cells[form[1]],
                _rewrite_internal_definition_references(form[2], cells),
            )

    if _scoped_parts(form) is not None:
        return _rebuild_scoped(
            form,
            lambda item, shadowed: _rewrite_internal_definition_references(
                item, _without(cells, shadowed)
            ),
        )

    return tuple(_rewrite_internal_definition_references(item, cells) for item in form)


def _collect_assigned_names(form, candidates, found):
    if not candidates or not isinstance(form, tuple) or not form:
        return

    operator = form[0]
    if operator in _QUOTE_HEADS:
        return

    if (
        operator in {"setQzBANG_", "set!"}
        and len(form) == 3
        and isinstance(form[1], str)
        and form[1] in candidates
    ):
        found.add(form[1])

    parts = _scoped_parts(form)
    if parts is not None:
        for item, shadowed in parts:
            _collect_assigned_names(item, candidates - shadowed, found)
        return

    for item in form:
        _collect_assigned_names(item, candidates, found)


def _macro_names():
    env = ENV.get()
    namespace = env.get("_macro_") if env is not None else None
    return set(vars(namespace)) if namespace is not None else set()


def assigned_locals(names, body):
    """The names in `names` that `box_assigned_locals` would put in cells."""

    # A local named like a macro shadows it, as in R7RS. Boxing it makes calls
    # through it compile to `cell[0](...)` instead of expanding the macro.
    found = set(names) & (INTEGRATED_PRIMITIVES | _macro_names())
    for form in body:
        _collect_assigned_names(form, set(names), found)
    return found


def rename_locals(form, renames):
    """Alpha-rename references to the locals in `renames` within `form`.

    Respects shadowing by inner binding forms and leaves quoted data alone.
    """

    if isinstance(form, str):
        if form in renames:
            return renames[form]
        for name, new_name in renames.items():
            prefix = f"{name}."
            if isinstance(new_name, str) and form.startswith(prefix) and not form.startswith(f"{name}.."):
                return new_name + form[len(name) :]
        return form

    if not isinstance(form, tuple) or not form or form[0] in _QUOTE_HEADS:
        return form

    if isinstance(form[0], str) and form[0] in renames:
        # A lexical procedure can have the spelling of a binding form.
        return (renames[form[0]], *(rename_locals(item, renames) for item in form[1:]))

    if form[0] == "syntaxQzH_rules":
        return _rewrite_rules(form, renames)

    if _scoped_parts(form) is not None:
        return _rebuild_scoped(
            form,
            lambda item, shadowed: rename_locals(item, _without(renames, shadowed)),
        )

    return tuple(rename_locals(item, renames) for item in form)


def box_assigned_locals(names, body):
    """Move locals that are targets of `set!` into mutable cells.

    Hissp lowers Scheme bodies to nested Python lambdas, which can't rebind an
    enclosing variable (there is no `nonlocal` in an expression). Each assigned
    name in `names` is copied into a cell at the top of `body`, and every
    reference and `set!` inside `body` goes through the cell instead.

    Only `set!` forms visible in the source are found; a macro that expands
    into `set!` of a caller's variable isn't detected.

    Locals that shadow a macro, such as the integrated primitive `+`, are
    boxed too, so calls through them compile to `cell[0](...)` instead of
    expanding the macro.
    """

    body = tuple(body)
    found = assigned_locals(names, body)
    if not found:
        return body

    cells = {name: _new_cell_name(name) for name in sorted(found)}
    bindings = tuple(
        itertools.chain.from_iterable(
            (cell_name, ("hissp_scheme.macro.syntax_rules..cell", name))
            for name, cell_name in cells.items()
        )
    )
    rewritten = tuple(
        _rewrite_internal_definition_references(form, cells) for form in body
    )
    return (("hissp.macros.._macro_.let", (*_CELL_SET_BINDING, *bindings), *rewritten),)


class _AllIdentifiers:
    def __contains__(self, value):
        return True


_ALL_IDENTIFIERS = _AllIdentifiers()


def syntax_rules_stable_identifiers(extra=()):
    # Return the stable identifier set used for one transformer. Callers pass
    # this explicitly so future phases can provide a more precise lexical
    # context without rewriting the matcher/expander core.
    return set(DEFAULT_STABLE_IDENTIFIERS).union(extra)


def _is_stable_identifier(value, stable_identifiers):
    # Stable identifiers are left alone in templates. This is a pragmatic
    # stand-in for proper lexical-context tracking: known core names resolve in
    # the expansion environment, while local temporaries introduced by the macro
    # get generated names.
    if not isinstance(value, str):
        return False
    if value in stable_identifiers:
        return True
    if value.startswith(":"):
        return True
    if ".." in value:
        return True
    if _is_literal_string_form(value):
        return True
    return False


class _IntroducedIdentifiers(dict):
    """Fresh expansion names and their fallback binding at the definition site."""

    def __init__(self, module):
        super().__init__()
        self.module = module

    def __missing__(self, name):
        serial = next(_gensym_counter)
        if self.module and name.isidentifier():
            fresh = names.template_identifier(serial, self.module, name)
        else:
            fresh = f"_Qzsyntax_rules_{serial}_{name}"
        self[name] = fresh
        return fresh


def _pattern_variables(pattern, literals):
    # Return every pattern variable introduced by `pattern`. This is needed when
    # a repeated pattern matches zero times: variables inside the repeated
    # pattern must still be bound to an empty repetition list so template
    # expansion can use them safely.
    if isinstance(pattern, tuple):
        result = set()
        for item in pattern:
            if not _is_ellipsis(item):
                result.update(_pattern_variables(item, literals))
        return result
    if _is_symbol(pattern) and pattern not in (WILDCARD, ".") and pattern not in literals:
        return {pattern}
    return set()


def _bind_variable(bindings, name, value):
    # Bind one non-repeated pattern variable. Repeated variables are represented
    # as Python lists and are handled by `_append_repeated_bindings`.
    if name in bindings and bindings[name] != value:
        raise MatchFailure
    bindings[name] = value


def _append_repeated_bindings(bindings, repeated_vars, local_bindings):
    # Merge one repetition match into the outer binding table.
    for name in repeated_vars:
        bindings.setdefault(name, []).append(local_bindings[name])


def _match_atom(pattern, form, literals, bindings):
    # Match one non-list pattern atom.
    if _is_symbol(pattern):
        if pattern in literals:
            if pattern != form:
                raise MatchFailure
            return
        if pattern == WILDCARD:
            return
        _bind_variable(bindings, pattern, form)
        return

    if pattern != form:
        raise MatchFailure


def _match_sequence(pattern, form, literals, bindings):
    # Match tuple/list pattern structure. This supports one ellipsis marker per
    # tuple level:
    #
    #   (macro fixed repeated ... tail)
    #
    # Nested tuple levels may each have their own ellipsis, but the matched
    # binding shape must remain regular. Later template expansion validates that
    # repeated variables are only used under a compatible number of ellipses.
    if not isinstance(form, tuple):
        raise MatchFailure

    if len(pattern) >= 2 and pattern[-2] == ".":
        fixed, tail_pattern = pattern[:-2], pattern[-1]
        dotted = len(form) >= 2 and form[-2] == "."
        items, tail = (form[:-2], form[-1]) if dotted else (form, ())
        count = len(items) if any(map(_is_ellipsis, fixed)) else len(fixed)
        if count > len(items):
            raise MatchFailure
        _match_sequence(fixed, items[:count], literals, bindings)
        rest = items[count:]
        if dotted:
            rest = (*rest, ".", tail) if rest else tail
        _match(tail_pattern, rest, literals, bindings)
        return
    if "." in form:
        raise MatchFailure

    ellipsis_positions = [
        index for index, item in enumerate(pattern) if _is_ellipsis(item)
    ]
    if not ellipsis_positions:
        if len(pattern) != len(form):
            raise MatchFailure
        for pattern_item, form_item in builtins.zip(pattern, form):
            _match(pattern_item, form_item, literals, bindings)
        return

    if len(ellipsis_positions) > 1:
        raise SyntaxError("only one ellipsis per pattern level is supported")

    ellipsis_index = ellipsis_positions[0]
    if ellipsis_index == 0:
        raise SyntaxError("ellipsis must follow a repeat pattern")

    repeat_pattern = pattern[ellipsis_index - 1]
    prefix = pattern[: ellipsis_index - 1]
    suffix = pattern[ellipsis_index + 1 :]

    if len(form) < len(prefix) + len(suffix):
        raise MatchFailure

    for pattern_item, form_item in builtins.zip(prefix, form[: len(prefix)]):
        _match(pattern_item, form_item, literals, bindings)

    suffix_start = len(form) - len(suffix)
    for pattern_item, form_item in builtins.zip(suffix, form[suffix_start:]):
        _match(pattern_item, form_item, literals, bindings)

    repeated_forms = form[len(prefix) : suffix_start]
    repeated_vars = _pattern_variables(repeat_pattern, literals)
    for name in repeated_vars:
        bindings.setdefault(name, [])

    for repeated_form in repeated_forms:
        local_bindings = {}
        _match(repeat_pattern, repeated_form, literals, local_bindings)
        _append_repeated_bindings(bindings, repeated_vars, local_bindings)


def _match(pattern, form, literals, bindings):
    # Dispatch between atom and tuple matching.
    if isinstance(pattern, tuple):
        _match_sequence(pattern, form, literals, bindings)
    else:
        _match_atom(pattern, form, literals, bindings)


def _template_variables(template, bindings):
    # Find pattern variables referenced by a template fragment. This is used to
    # determine how many times an ellipsis template fragment should repeat.
    if isinstance(template, tuple):
        result = set()
        for item in template:
            if not _is_ellipsis(item):
                result.update(_template_variables(item, bindings))
        return result
    if _is_symbol(template) and template in bindings:
        return {template}
    return set()


def _template_repeated_variables(template, bindings):
    # Return only variables whose match value is a repetition list. Template
    # ellipses must be driven by at least one such variable.
    return {
        name
        for name in _template_variables(template, bindings)
        if isinstance(bindings[name], list)
    }


def _validate_template_ellipsis(template, bindings, depth=0):
    # Reject the easy-to-misread malformed ellipsis cases before producing a
    # partial expansion. This is intentionally conservative: if a template
    # fragment contains repeated variables, it must be followed by `...` at the
    # tuple level that consumes that repetition.
    if not isinstance(template, tuple):
        if (
            _is_symbol(template)
            and template in bindings
            and isinstance(bindings[template], list)
            and depth == 0
        ):
            raise SyntaxError(f"repeated variable {template!r} used outside ellipsis")
        return

    if len(template) == 2 and _is_ellipsis(template[0]):
        return

    index = 0
    while index < len(template):
        item = template[index]
        if _is_ellipsis(item):
            raise SyntaxError("ellipsis must follow a template fragment")

        followed_by_ellipsis = index + 1 < len(template) and _is_ellipsis(
            template[index + 1]
        )
        repeated_vars = _template_repeated_variables(item, bindings)

        if (
            repeated_vars
            and not followed_by_ellipsis
            and depth == 0
            and not isinstance(item, tuple)
        ):
            names = ", ".join(sorted(repeated_vars))
            raise SyntaxError(f"repeated template variable outside ellipsis: {names}")

        _validate_template_ellipsis(
            item, bindings, depth + (1 if followed_by_ellipsis else 0)
        )
        index += 2 if followed_by_ellipsis else 1


def _binding_at_path(value, repeat_path):
    # Follow the active ellipsis indexes into a repeated binding. A flat
    # repetition has shape `[a, b, c]`; a nested repetition has shape
    # `[[a, b], [c, d]]`. The path `(1, 0)` selects `c`.
    for index in repeat_path:
        if not isinstance(value, list):
            raise SyntaxError("template has more ellipses than the pattern variable")
        value = value[index]
    return value


def _repetition_length(value, repeat_path):
    # Return the number of iterations for the next ellipsis at this path.
    value = _binding_at_path(value, repeat_path)
    if not isinstance(value, list):
        raise SyntaxError("template ellipsis has too many levels for pattern variable")
    return len(value)


def _repetition_count(template, bindings, repeat_path=()):
    # All repeated variables inside a template fragment must have the same
    # repetition count. This catches malformed templates early.
    counts = {
        _repetition_length(bindings[name], repeat_path)
        for name in _template_variables(template, bindings)
        if isinstance(bindings[name], list)
    }
    if not counts:
        raise SyntaxError("template ellipsis has no repeated pattern variable")
    if len(counts) != 1:
        raise SyntaxError(
            "template ellipsis variables have different repetition counts"
        )
    return counts.pop()


def _expand_atom(
    template,
    bindings,
    repeat_path,
    introduced,
    stable_identifiers,
):
    # Replace a pattern variable with its matched form. Non-pattern symbols are
    # either stable global/core identifiers or introduced identifiers that must
    # be renamed to avoid accidental capture.
    if isinstance(template, _LexicalReference):
        return str(template)
    if _is_symbol(template) and template in bindings:
        value = bindings[template]
        if isinstance(value, list):
            if not repeat_path:
                raise SyntaxError(
                    f"repeated variable {template!r} used outside ellipsis"
                )
            value = _binding_at_path(value, repeat_path)
            if isinstance(value, list):
                raise SyntaxError(
                    f"repeated variable {template!r} needs another ellipsis"
                )
            return value
        return value
    if _is_symbol(template) and not _is_stable_identifier(template, stable_identifiers):
        return introduced[template]
    return template


def _expand_sequence(
    template,
    bindings,
    repeat_path,
    introduced,
    stable_identifiers,
):
    # Expand one template tuple, splicing repeated template fragments into the
    # surrounding tuple when followed by `...`.
    output = []
    index = 0
    while index < len(template):
        item = template[index]
        if _is_ellipsis(item):
            raise SyntaxError("ellipsis must follow a template fragment")

        if index + 1 < len(template) and _is_ellipsis(template[index + 1]):
            count = _repetition_count(item, bindings, repeat_path)
            for repeated_index in range(count):
                output.append(
                    _expand(
                        item,
                        bindings,
                        repeat_path + (repeated_index,),
                        introduced,
                        stable_identifiers,
                    )
                )
            index += 2
            continue

        output.append(
            _expand(
                item,
                bindings,
                repeat_path,
                introduced,
                stable_identifiers,
            )
        )
        index += 1

    return tuple(output)


def _expand(
    template,
    bindings,
    repeat_path=(),
    introduced=None,
    stable_identifiers=None,
):
    # Dispatch between atom and tuple template expansion.
    if introduced is None:
        introduced = _IntroducedIdentifiers(None)
    if stable_identifiers is None:
        stable_identifiers = syntax_rules_stable_identifiers()
    if isinstance(template, tuple):
        if len(template) == 2 and _is_ellipsis(template[0]):
            token = _ellipsis_identifier.set(_NO_ELLIPSIS)
            try:
                return _expand(template[1], bindings, repeat_path, introduced, stable_identifiers)
            finally:
                _ellipsis_identifier.reset(token)
        if not repeat_path:
            _validate_template_ellipsis(template, bindings)
        if template and template[0] in _QUOTE_HEADS:
            # Quoted template data names symbols, not bindings: substitute
            # pattern variables but leave every other identifier as written.
            stable_identifiers = _ALL_IDENTIFIERS
        return _expand_sequence(
            template,
            bindings,
            repeat_path,
            introduced,
            stable_identifiers,
        )
    return _expand_atom(
        template,
        bindings,
        repeat_path,
        introduced,
        stable_identifiers,
    )


def make_syntax_rules_transformer(
    name, literals, rules, stable_identifiers=None, qualified_identifiers=None,
    *, ellipsis=Ellipsis, definition_module=None,
):
    # Build a Hissp macro function implementing one syntax-rules transformer.
    #
    # Hissp macro functions receive only the call arguments, not the operator
    # itself. Scheme syntax-rules patterns include the keyword in the first
    # position, so we reconstruct `(name . args)` before matching.
    transformer_form = ("syntaxQzH_rules", literals, *rules)
    if qualified_identifiers:
        transformer_form = _rewrite_rules(transformer_form, qualified_identifiers)
    literals, rules = _syntax_rules_form_parts(transformer_form)
    stable_identifiers = syntax_rules_stable_identifiers(stable_identifiers or ())
    literal_set = set(literals)

    def expand_call(args):
        for pattern, template in rules:
            bindings = {}
            try:
                if not isinstance(pattern, tuple) or not pattern:
                    raise SyntaxError("macro pattern requires a leading keyword")
                _match(pattern[1:], args, literal_set, bindings)
            except MatchFailure:
                continue
            return _expand(
                template,
                bindings,
                introduced=_IntroducedIdentifiers(definition_module),
                stable_identifiers=stable_identifiers,
            )
        raise SyntaxError(f"no syntax-rules pattern matched for {name}")

    def transformer(*args):
        marker = _NO_ELLIPSIS if ellipsis in literal_set else ellipsis
        token = _ellipsis_identifier.set(marker)
        try:
            return expand_call(args)
        finally:
            _ellipsis_identifier.reset(token)

    transformer.__name__ = str(name)
    return transformer


def _syntax_rules_form_parts(transformer_form):
    # `syntax-rules` is represented as ordinary reader data. This helper
    # validates that shape and returns `(literals, rules)`.
    if (
        not isinstance(transformer_form, tuple)
        or not transformer_form
        or transformer_form[0] != "syntaxQzH_rules"
    ):
        raise SyntaxError("expected a syntax-rules transformer")
    if len(transformer_form) < 3:
        raise SyntaxError("syntax-rules requires literals and at least one rule")
    start = 1 if isinstance(transformer_form[1], tuple) else 2
    literals, *rules = transformer_form[start:]
    if not isinstance(literals, tuple):
        raise SyntaxError("syntax-rules literals must be a list")
    if not rules:
        raise SyntaxError("syntax-rules requires at least one rule")
    if any(not isinstance(rule, tuple) or len(rule) != 2 for rule in rules):
        raise SyntaxError("each syntax-rules clause must be (pattern template)")
    return literals, rules


def _syntax_case_transformer(name, transformer_form, env):
    # Minimal procedural transformer hook.
    #
    # This is intentionally much smaller than full R6RS/R7RS syntax-case. It is
    # the bridge for macros that cannot be expressed as syntax-rules because
    # they must compute target Hissp forms from identifiers, such as SRFI-177's
    # keyword-argument conversion.
    if len(transformer_form) != 2 or not isinstance(transformer_form[1], str):
        raise SyntaxError(
            "syntax-case currently expects one transformer procedure name"
        )
    if env is None:
        raise SyntaxError("syntax-case transformers require a definition environment")
    procedure_name = transformer_form[1]
    try:
        procedure = env[procedure_name]
    except KeyError:
        raise NameError(f"unbound syntax-case transformer: {procedure_name}") from None
    if not callable(procedure):
        raise TypeError(f"syntax-case transformer is not callable: {procedure_name}")

    def transformer(*args):
        return _plain_forms(procedure(*args))

    transformer.__name__ = str(name)
    return transformer


def _plain_forms(form):
    # Scheme-written transformers build forms with quoted symbols, which are
    # `Symbol` objects. Hissp only treats exact `str` atoms as symbols.
    if isinstance(form, str) and type(form) is not str:
        return names.rename_keyword(str(form))
    if type(form) is tuple:
        return tuple(_plain_forms(item) for item in form)
    return form


def make_transformer_from_form(
    name, transformer_form, stable_identifiers=None, env=None, *, local_names=()
):
    # Shared constructor for `define-syntax` and `let-syntax`.
    if (
        isinstance(transformer_form, tuple)
        and transformer_form
        and transformer_form[0] == "syntaxQzH_case"
    ):
        return _syntax_case_transformer(name, transformer_form, env)

    literals, rules = _syntax_rules_form_parts(transformer_form)
    qualified = {}
    module = env.get("__name__", "__main__") if env is not None else None
    if isinstance(module, str):
        namespace = env.get("_macro_")
        macros = vars(namespace) if namespace is not None else {}
        for symbol, value in env.items():
            if not isinstance(symbol, str):
                continue
            if symbol.startswith("__") or symbol == "_macro_" or symbol in local_names:
                continue
            if symbol in DEFAULT_STABLE_IDENTIFIERS and not callable(value):
                continue
            qualified[symbol] = f"{module}..{symbol}"
        for symbol in (
            macros.keys() - env.keys() - DEFAULT_STABLE_IDENTIFIERS - set(local_names)
        ):
            qualified[symbol] = f"{module}.._macro_.{symbol}"

    marker = Ellipsis if isinstance(transformer_form[1], tuple) else transformer_form[1]
    return make_syntax_rules_transformer(
        name, literals, rules, stable_identifiers, qualified,
        ellipsis=marker, definition_module=module if isinstance(module, str) else None,
    )


def rename_let_bindings(bindings, body, extra_names):
    """Give selected let bindings unique names before expanding their body."""
    from hissp_scheme.macro.inline import fresh_let_name

    shadowed = _macro_names() | extra_names
    aliases = {name: fresh_let_name(name) for name, _ in bindings if name in shadowed}
    if not aliases:
        return bindings, body
    bindings = tuple((aliases.get(name, name), value) for name, value in bindings)
    return bindings, tuple(rename_locals(item, aliases) for item in body)


def _expand_local_macros(form, local_macros):
    # Recursively expand local macro calls inside a `let-syntax` body. This is a
    # source-to-source expansion step; it does not mutate Hissp's global `_macro_`
    # table, so local macro names cannot leak outside the returned body.
    if not isinstance(form, tuple) or not form:
        return form

    operator = form[0]
    if operator in _QUOTE_HEADS:
        return form

    if isinstance(operator, _LocalKeyword):
        return _expand_local_macros(operator.table[operator.name](*form[1:]), local_macros)
    if isinstance(operator, str) and operator in local_macros:
        # A local transformer can expand into another local macro call. Because
        # recursive expansion uses the same completed `local_macros` table,
        # `letrec-syntax`-style mutual references work here.
        return _expand_local_macros(local_macros[operator](*form[1:]), local_macros)

    # Resolve caller-written keyword references before inserting templates
    # that may use the same spelling for definition-site syntax.
    if operator == "let" and len(form) >= 3 and isinstance(form[1], tuple):
        bindings, body = rename_let_bindings(form[1], form[2:], local_macros.keys())
        form = (operator, bindings, *body)

    if operator == "syntaxQzH_rules":
        return _rewrite_rules(
            form, {name: _LocalKeyword(local_macros, name) for name in local_macros}
        )
    if _scoped_parts(form) is not None:
        return _rebuild_scoped(
            form,
            lambda item, shadowed: _expand_local_macros(
                item, _without(local_macros, shadowed)
            ),
        )
    return tuple(_expand_local_macros(item, local_macros) for item in form)


def _local_macro_table(bindings, stable_identifiers, procedure):
    # Validate local syntax bindings and build a complete transformer table
    # before body expansion. The completed table is what gives
    # `letrec-syntax`-style transformers mutual visibility.
    if not isinstance(bindings, tuple):
        raise SyntaxError(f"{procedure} bindings must be a list")

    local_names = {
        binding[0]
        for binding in bindings
        if isinstance(binding, tuple)
        and len(binding) == 2
        and isinstance(binding[0], str)
    }
    recursive_names = local_names if procedure != "let-syntax" else set()
    stable_identifiers = syntax_rules_stable_identifiers(stable_identifiers).union(
        recursive_names
    )

    local_macros = {}
    recursive_keywords = {name: _LocalKeyword(local_macros, name) for name in recursive_names}
    for binding in bindings:
        if not isinstance(binding, tuple) or len(binding) != 2:
            raise SyntaxError(f"{procedure} bindings must be (name transformer) pairs")
        name, transformer_form = binding
        if not isinstance(name, str):
            raise SyntaxError(f"{procedure} binding names must be symbols")
        if name in local_macros:
            raise SyntaxError(f"duplicate {procedure} binding: {name}")
        if (
            recursive_keywords
            and isinstance(transformer_form, tuple)
            and transformer_form[:1] == ("syntaxQzH_rules",)
        ):
            transformer_form = _rewrite_rules(transformer_form, recursive_keywords)
        local_macros[name] = make_transformer_from_form(
            name, transformer_form, stable_identifiers, ENV.get(), local_names=recursive_names
        )
    return local_macros


def _expand_local_syntax(procedure, bindings, body, stable_identifiers=None):
    stable_identifiers = syntax_rules_stable_identifiers(stable_identifiers or ())
    local_macros = _local_macro_table(bindings, stable_identifiers, procedure)

    return (
        "hissp.macros.._macro_.progn",
        *(_expand_local_macros(form, local_macros) for form in body),
    )


def _internal_syntax_table(forms, stable_identifiers):
    # Build the macro table for a run of internal `define-syntax` forms.
    #
    # Internal syntax definitions are treated like a small `letrec-syntax`: all
    # names are known while constructing the transformers, and all are visible
    # while expanding the remaining body forms. This matches the practical
    # expectation for Scheme body-local macros without mutating Hissp's global
    # macro namespace.
    bindings = tuple((form[1], form[2]) for form in forms)
    return _local_macro_table(bindings, stable_identifiers, "internal define-syntax")


def _split_internal_syntax_definitions(body):
    # Scheme body syntax definitions must appear before expressions in this
    # implementation. Keeping that rule strict gives clear failure modes and
    # keeps expansion predictable while we do not yet implement the full R7RS
    # body-definition grammar.
    syntax_forms = []
    body_forms = []
    scanning_definitions = True

    for form in body:
        if scanning_definitions and _is_define_syntax_form(form):
            syntax_forms.append(form)
            continue

        if not _is_define_form(form):
            scanning_definitions = False
        if _is_define_syntax_form(form):
            raise SyntaxError(
                "internal define-syntax must appear before body expressions"
            )
        body_forms.append(form)

    return tuple(syntax_forms), tuple(body_forms)


def _split_internal_runtime_definitions(body):
    definition_forms = []
    body_forms = []
    scanning_definitions = True

    for form in body:
        if scanning_definitions and _is_define_form(form):
            definition_forms.append(form)
            continue

        scanning_definitions = False
        if _is_define_form(form):
            raise SyntaxError("internal define must appear before body expressions")
        body_forms.append(form)

    return tuple(definition_forms), tuple(body_forms)


def _expand_internal_runtime_definitions(body, cells=None):
    definition_forms, body_forms = _split_internal_runtime_definitions(body)
    if not definition_forms:
        return body

    names = tuple(_definition_name(form) for form in definition_forms)
    if len(set(names)) != len(names):
        raise SyntaxError("duplicate internal define name")

    cells = dict(cells or {})
    cells.update((name, _new_cell_name(name)) for name in names if name not in cells)
    cell_names = tuple(cells.values())
    cell_values = tuple(
        ("hissp_scheme.macro.syntax_rules..cell", "QzHASH_f") for _ in cell_names
    )
    bindings = tuple(
        itertools.chain.from_iterable(builtins.zip(cell_names, cell_values))
    )
    initializers = tuple(
        (
            f"({_CELL_SET})",
            cells[name],
            _rewrite_internal_definition_references(
                _definition_value_form(form), cells
            ),
        )
        for name, form in builtins.zip(names, definition_forms)
    )
    rewritten_body = tuple(
        _rewrite_internal_definition_references(form, cells) for form in body_forms
    )
    return ((
        "hissp.macros.._macro_.let",
        (*_CELL_SET_BINDING, *bindings),
        *initializers,
        *rewritten_body,
    ),)


def expand_body_definitions(body, stable_identifiers=None):
    # Expand the internal syntax-definition prefix of a body.
    #
    # Body-owning forms in `scheme_base.sld` call this before they lower to
    # Hissp. Runtime definitions remain ordinary body forms; only
    # `define-syntax` is consumed here because it is a compile-time binding.
    stable_identifiers = syntax_rules_stable_identifiers(stable_identifiers or ())
    cells = {}
    while True:
        syntax_forms, body_forms = _split_internal_syntax_definitions(_splice_begin_forms(body))
        if not syntax_forms:
            return _expand_internal_runtime_definitions(body_forms, cells)

        definition_names = {_definition_name(form) for form in body_forms if _is_define_form(form)}
        captured = syntax_captures(syntax_forms, definition_names)
        cells.update((name, _new_cell_name(name)) for name in sorted(captured - cells.keys()))
        if cells:
            syntax_forms = tuple(_rewrite_internal_definition_references(form, cells) for form in syntax_forms)
        local_macros = _internal_syntax_table(syntax_forms, stable_identifiers)
        # Expansion may produce new definitions, directly or inside begin.
        body = tuple(_expand_local_macros(form, local_macros) for form in body_forms)


def _splice_begin_forms(body):
    # A `begin` directly in a body is spliced into it, so definitions inside
    # it are internal definitions of the enclosing body. Forms that expand to
    # definitions (`define-record-type`, `define-values`, `cond-expand`,
    # `include`) are expanded here for the same reason.
    from hissp_scheme.macro.derived import definition_expansion

    result = []
    for form in body:
        if type(form) is tuple and form and form[0] == "begin":
            result.extend(_splice_begin_forms(form[1:]))
            continue
        expansion = definition_expansion(form)
        if expansion is not None:
            result.extend(_splice_begin_forms(expansion[1:]))
        else:
            result.append(form)
    return tuple(result)


def expand_sequence(body, stable_identifiers=None):
    # Expand the forms of a `begin` that isn't directly in a body: a top-level
    # `begin` or one in expression position. Its definitions belong to the
    # surrounding scope, so only `define-syntax` forms are consumed here.
    stable_identifiers = syntax_rules_stable_identifiers(stable_identifiers or ())
    syntax_forms, body_forms = _split_internal_syntax_definitions(tuple(body))
    if not syntax_forms:
        return body_forms
    local_macros = _internal_syntax_table(syntax_forms, stable_identifiers)
    expanded = tuple(_expand_local_macros(form, local_macros) for form in body_forms)
    if all(_is_define_form(form) for form in body_forms):
        # Publish the syntax bindings too. Execute in source order so a
        # transformer constructed at run time sees preceding helper values.
        values = iter(expanded)
        return tuple(form if _is_define_syntax_form(form) else next(values) for form in body)
    return expanded


def expand_let_syntax(bindings, body, stable_identifiers=None):
    # Expand a Scheme `(let-syntax ((name transformer) ...) body ...)`.
    #
    # The expansion is lexical and non-leaking. For this subset, transformer
    # initializers are syntax-rules data with no runtime initializer
    # expressions to evaluate. Their free references still use the enclosing
    # environment, including an outer binding with the same name.
    return _expand_local_syntax("let-syntax", bindings, body, stable_identifiers)


def expand_letrec_syntax(bindings, body, stable_identifiers=None):
    # Expand a Scheme `(letrec-syntax ((name transformer) ...) body ...)`.
    #
    # All local transformer names are mutually visible while expanding the body.
    # This is the R7RS distinction users care about for recursive/local macro
    # references. Full phase-aware transformer initialization is still outside
    # this subset.
    return _expand_local_syntax("letrec-syntax", bindings, body, stable_identifiers)
