"""Transformer procedures for the derived syntax of the bundled libraries.

Each is the procedure of an `er-macro-transformer`: it takes the form, a
`rename` procedure, and a `compare` procedure, and returns the form to expand
instead. A library binds one with

    (define-syntax guard
      (er-macro-transformer ocotillo.lang.derived..guard))

`rename` gives a symbol the meaning it has in that library, so `(rename 'cond)`
is the library's `cond` whatever the macro's user has bound to that name. The
core forms these build on are put in the expansion directly, as the `Special`
objects, which need no name at all.
"""

from __future__ import annotations

from ocotillo.lang import expand
from ocotillo.lang.syntax import (
    cyclic_q,
    identifier_q,
    list_items,
    list_parts,
    null_q,
    root,
    scheme_list,
    source,
    strip,
)
from ocotillo.runtime.pairs import Pair
from ocotillo.runtime.symbols import string_to_symbol
from ocotillo.runtime.text import MutableString

_BEGIN = expand.BEGIN
_DEFINE = expand.DEFINE
_LAMBDA = expand.LAMBDA
_QUOTE = expand.CORE["quote"]
_LET = expand.CORE["let"]

_CONTROL = "ocotillo.runtime.control_runtime"
_RECORDS = "ocotillo.runtime.records"
_PAIRS = "ocotillo.runtime.pairs"

_ELSE = string_to_symbol("else")
_COND = string_to_symbol("cond")


def _form(*items):
    return scheme_list(items)


def _quoted(datum):
    return _form(_QUOTE, strip(datum))


def _identifier(value, what, form_name):
    if not identifier_q(value):
        raise SyntaxError(f"{form_name}: {what} must be an identifier, got {source(value)}")
    return value


def _body(form):
    """The items of a form after its keyword."""
    if form.__class__ is not Pair:
        # The keyword alone, which calls the transformer too.
        raise SyntaxError(f"{source(form)}: syntax keyword used as a variable")
    return list_items(form.cdr, source(form.car))


# ---------------------------------------------------------------------------
# guard, parameterize
# ---------------------------------------------------------------------------


def guard(form, rename, compare):
    # (guard (variable clause ...) body ...) with `cond`-style clauses. When
    # no clause matches, the object is re-raised to the outer handlers.
    parts = _body(form)
    if not (parts and parts[0].__class__ is Pair and identifier_q(parts[0].car)):
        raise SyntaxError("guard requires (variable clause ...) before its body")
    variable = parts[0].car
    clauses = list_items(parts[0].cdr, "guard")
    last = clauses[-1] if clauses else None
    if not (
        last.__class__ is Pair
        and identifier_q(last.car)
        and compare(last.car, rename(_ELSE))
    ):
        clauses.append(_form(rename(_ELSE), expand.runtime(_CONTROL, "GUARD_NO_MATCH")))
    return _form(
        expand.runtime(_CONTROL, "guard_"),
        _form(_LAMBDA, _form(variable), Pair(rename(_COND), scheme_list(clauses))),
        Pair(_LAMBDA, Pair((), scheme_list(parts[1:]))),
    )


def parameterize(form, rename, compare):
    parts = _body(form)
    bindings = None
    if parts:
        try:
            bindings = [list_items(binding) for binding in list_items(parts[0])]
        except SyntaxError:
            bindings = None
    if bindings is None or not all(len(binding) == 2 for binding in bindings):
        raise SyntaxError("parameterize bindings must be (parameter value) pairs")
    return _form(
        expand.runtime(_CONTROL, "parameterize_"),
        Pair(_LAMBDA, Pair((), scheme_list(parts[1:]))),
        *(
            _form(expand.runtime(_CONTROL, "binding"), parameter, value)
            for parameter, value in bindings
        ),
    )


# ---------------------------------------------------------------------------
# define-record-type
# ---------------------------------------------------------------------------


def define_record_type(form, rename, compare):
    # (define-record-type <name> (constructor field ...) predicate
    #   (field accessor [modifier]) ...)
    # The constructor may also be #f (none) or a bare name (all fields).
    form_name = "define-record-type"
    parts = _body(form)
    if len(parts) < 3:
        raise SyntaxError(
            f"{form_name} requires a type name, a constructor, and a predicate"
        )
    type_name, constructor, predicate, *field_specs = parts
    _identifier(type_name, "the type name", form_name)
    _identifier(predicate, "the predicate name", form_name)

    fields = []
    accessors = []
    for spec in field_specs:
        try:
            items = list_items(spec)
        except SyntaxError:
            items = ()
        if not 2 <= len(items) <= 3:
            raise SyntaxError(
                f"{form_name}: field specs must be (field accessor [modifier]), "
                f"got {source(spec)}"
            )
        field = _identifier(items[0], "a field name", form_name)
        if any(root(field) is root(other) for other in fields):
            raise SyntaxError(f"{form_name}: duplicate field {source(field)}")
        fields.append(field)
        accessor = _identifier(items[1], "an accessor name", form_name)
        accessors.append(
            _form(
                _DEFINE,
                accessor,
                _form(
                    expand.runtime(_RECORDS, "record_accessor"),
                    type_name,
                    _quoted(accessor),
                    _quoted(field),
                ),
            )
        )
        if len(items) == 3:
            modifier = _identifier(items[2], "a modifier name", form_name)
            accessors.append(
                _form(
                    _DEFINE,
                    modifier,
                    _form(
                        expand.runtime(_RECORDS, "record_modifier"),
                        type_name,
                        _quoted(modifier),
                        _quoted(field),
                    ),
                )
            )

    definitions = [
        _form(
            _DEFINE,
            type_name,
            _form(
                expand.runtime(_RECORDS, "make_record_type"),
                _quoted(type_name),
                _quoted(scheme_list(fields)),
            ),
        )
    ]

    # `#f` means no constructor. A bare name takes every field in order.
    if constructor is not False:
        if identifier_q(constructor):
            constructor_name, constructor_fields = constructor, fields
        elif constructor.__class__ is Pair:
            constructor_name, *constructor_fields = list_items(constructor)
        else:
            raise SyntaxError(
                f"{form_name}: constructor must be (name field ...), a name, or #f"
            )
        _identifier(constructor_name, "the constructor name", form_name)
        for field in constructor_fields:
            if not identifier_q(field) or not any(
                root(field) is root(other) for other in fields
            ):
                raise SyntaxError(
                    f"{form_name}: constructor field {source(field)} is not a field"
                )
        definitions.append(
            _form(
                _DEFINE,
                constructor_name,
                _form(
                    expand.runtime(_RECORDS, "record_constructor"),
                    type_name,
                    _quoted(constructor_name),
                    _quoted(scheme_list(constructor_fields)),
                ),
            )
        )

    definitions.append(
        _form(
            _DEFINE,
            predicate,
            _form(
                expand.runtime(_RECORDS, "record_predicate"), type_name, _quoted(predicate)
            ),
        )
    )
    definitions.extend(accessors)
    return Pair(_BEGIN, scheme_list(definitions))


# ---------------------------------------------------------------------------
# Multiple-value binding forms
# ---------------------------------------------------------------------------


def _split_formals(formals, form_name):
    """The required names and the rest name (or None) of lambda-style formals."""
    items, formals = list_parts(formals, f"the formals of {form_name}")
    required = [_identifier(item, "a formal", form_name) for item in items]
    if null_q(formals):
        return required, None
    if not identifier_q(formals):
        raise SyntaxError(f"{form_name}: formals must be a list or an identifier")
    return required, formals


def _temporary_formals(formals, form_name, rename, start=0):
    """Fresh formals shaped like `formals`, and (name, temporary) pairs.

    The temporaries are numbered from `start`. They aren't the user's names
    renamed, since a renamed identifier is one the macro's module wrote, and
    that module reads a dot in it as Python's.
    """
    required, rest = _split_formals(formals, form_name)

    def temporary(index):
        return rename(string_to_symbol(f"value-{start + index}"))

    pairs = [(name, temporary(index)) for index, name in enumerate(required)]
    tail = ()
    if rest is not None:
        tail = temporary(len(required))
        pairs.append((rest, tail))
    return scheme_list([temporary for _, temporary in pairs[: len(required)]], tail), pairs


def _call_with_values(expression, formals, body):
    return _form(
        expand.runtime(_CONTROL, "call_with_values"),
        _form(_LAMBDA, (), expression),
        Pair(_LAMBDA, Pair(formals, scheme_list(body))),
    )


def let_values(form, rename, compare):
    form_name = "let-values"
    parts = _body(form)
    try:
        bindings = list_items(parts[0]) if parts else None
    except SyntaxError:
        bindings = None
    if bindings is None:
        raise SyntaxError(f"{form_name} bindings must be a list")
    renames = []
    stages = []
    for binding in bindings:
        try:
            formals, expression = list_items(binding)
        except (SyntaxError, ValueError):
            raise SyntaxError(
                f"{form_name} bindings must be (formals expression) pairs"
            ) from None
        temporaries, pairs = _temporary_formals(formals, form_name, rename, len(renames))
        for name, temporary in pairs:
            if any(name == seen for seen, _ in renames):
                raise SyntaxError(f"{form_name}: duplicate binding {source(name)}")
            renames.append((name, temporary))
        stages.append((expression, temporaries))

    result = Pair(
        _LET,
        Pair(
            scheme_list([_form(name, temporary) for name, temporary in renames]),
            scheme_list(parts[1:]),
        ),
    )
    for expression, temporaries in reversed(stages):
        result = _call_with_values(expression, temporaries, [result])
    return result


def let_star_values(form, rename, compare):
    parts = _body(form)
    try:
        bindings = list_items(parts[0]) if parts else None
    except SyntaxError:
        bindings = None
    if bindings is None:
        raise SyntaxError("let*-values bindings must be a list")
    body = scheme_list(parts[1:])
    if not bindings:
        return Pair(_LET, Pair((), body))
    let_values_ = rename(string_to_symbol("let-values"))
    result = Pair(let_values_, Pair(_form(bindings[-1]), body))
    for binding in reversed(bindings[:-1]):
        result = _form(let_values_, _form(binding), result)
    return result


def define_values(form, rename, compare):
    form_name = "define-values"
    try:
        formals, expression = _body(form)
    except ValueError:
        raise SyntaxError(f"{form_name} requires formals and an expression") from None
    required, rest = _split_formals(formals, form_name)
    temporary = rename(string_to_symbol("values"))
    definitions = [
        _form(
            _DEFINE,
            temporary,
            _form(
                expand.runtime(_CONTROL, "values_list"),
                _form(_LAMBDA, (), expression),
                len(required),
                rest is not None,
            ),
        )
    ]
    getitem = expand.ir.PyRef("operator", ("getitem",), constant=True)
    for index, name in enumerate(required):
        definitions.append(_form(_DEFINE, name, _form(getitem, temporary, index)))
    if rest is not None:
        definitions.append(
            _form(
                _DEFINE,
                rest,
                _form(
                    expand.runtime(_PAIRS, "py_to_list"),
                    _form(
                        getitem,
                        temporary,
                        _form(
                            expand.ir.PyRef("builtins", ("slice",), constant=True),
                            len(required),
                            expand.ir.Const(None),
                        ),
                    ),
                ),
            )
        )
    return Pair(_BEGIN, scheme_list(definitions))


# ---------------------------------------------------------------------------
# cond-expand, syntax-error
# ---------------------------------------------------------------------------


def _requirement_q(requirement, library_available=None):
    from ocotillo.runtime import features

    if identifier_q(requirement):
        return features.feature_q(root(requirement).name)
    if requirement.__class__ is Pair and identifier_q(requirement.car):
        operator = root(requirement.car).name
        try:
            arguments = list_items(requirement.cdr)
        except SyntaxError:
            arguments = None
        if arguments is not None:
            if operator == "and":
                return all(_requirement_q(item, library_available) for item in arguments)
            if operator == "or":
                return any(_requirement_q(item, library_available) for item in arguments)
            if operator == "not" and len(arguments) == 1:
                return not _requirement_q(arguments[0], library_available)
            if operator == "library" and len(arguments) == 1:
                available = features.library_available_q if library_available is None else library_available
                return available(expand.import_spec(arguments[0]))
    raise SyntaxError(f"cond-expand: invalid feature requirement {source(requirement)}")


def cond_expand_body(clauses, form_name="cond-expand", else_q=None, *, library_available=None):
    """The body of the first `cond-expand` clause whose requirement holds.

    A requirement is read as written: `else`, a feature identifier, or
    `and`, `or`, `not` and `library` applied to requirements. `else_q` also
    tells an identifier that means `else` under another name.
    """
    for clause in clauses:
        if clause.__class__ is not Pair:
            raise SyntaxError(f"{form_name} clauses must be non-empty lists")
        requirement = clause.car
        if identifier_q(requirement) and (
            root(requirement) is _ELSE or (else_q is not None and else_q(requirement))
        ):
            return list_items(clause.cdr, form_name)
        if cyclic_q(requirement):
            raise SyntaxError(f"{form_name}: a feature requirement can't have a cycle in it")
        if _requirement_q(requirement, library_available):
            return list_items(clause.cdr, form_name)
    return []


def cond_expand(form, rename, compare, *, library_available=None):
    else_ = rename(_ELSE)
    body = cond_expand_body(_body(form), else_q=lambda name: compare(name, else_),
                            library_available=library_available)
    return Pair(_BEGIN, scheme_list(body))


def syntax_error(form, rename, compare):
    # Raises a SyntaxError when expanded, typically from a syntax-rules template.
    parts = _body(form)
    if not parts:
        raise SyntaxError("syntax-error requires a message")
    message, *irritants = parts
    if message.__class__ in (str, MutableString):
        text = str(message)
    else:
        text = source(message)
    if irritants:
        text = f"{text} {' '.join(source(item) for item in irritants)}"
    raise SyntaxError(text)


# ---------------------------------------------------------------------------
# case-lambda
# ---------------------------------------------------------------------------


def case_lambda(form, rename, compare):
    """Compile each clause as an ordinary procedure with an arity test."""
    arities = []
    procedures = []
    for clause in _body(form):
        if not (clause.__class__ is Pair and clause.cdr.__class__ is Pair):
            raise SyntaxError("case-lambda: expected (formals body ...)")
        required, rest = _split_formals(clause.car, "case-lambda")
        arities.append((len(required), rest is not None))
        procedures.append(Pair(_LAMBDA, clause))
    return _form(
        expand.runtime(_CONTROL, "case_lambda"),
        expand.ir.Python(tuple(arities)),
        *procedures,
    )
