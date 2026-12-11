"""Discover documentation metadata from the compiler's public library exports."""

import inspect

import ocotillo
from ocotillo import libraries, names
from ocotillo.lang.module import EXPORT_TABLE, entry_libraries
from ocotillo.lang.read import SourceReader
from ocotillo.lang.syntax import ModuleEnv, list_items, source
from ocotillo.runtime.control_runtime import Parameter
from ocotillo.runtime.pairs import Pair
from ocotillo.runtime.symbols import Symbol


def symbol(value):
    return value.name if isinstance(value, Symbol) else None


def preceding_comment(lines, line):
    """Chibi's documentation marker, immediately before a definition."""
    result = []
    for previous in reversed(lines[:line - 1]):
        text = previous.lstrip()
        if not text.startswith(";;>"):
            break
        result.append(text[3:].removeprefix(" "))
    return "\n".join(reversed(result)).strip()


def definitions(path, *, fold_case=False, seen=None):
    """Read direct definitions and includes, not a second macro expander.

    Conditional and generated definitions can lack source signatures. In that
    case leave them absent rather than guessing from a Python wrapper.
    """
    seen = set() if seen is None else seen
    path = path.resolve()
    if path in seen:
        return {}
    seen.add(path)
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    reader = SourceReader(text, str(path), fold_case=fold_case)
    result = {}

    def visit(form):
        if not isinstance(form, Pair):
            return
        head = symbol(form.car)
        if head not in {
            "define-library", "begin", "define", "define-syntax", "define-syntax-parameter",
            "include", "include-ci", "include-library-declarations",
        }:
            return
        args = list_items(form.cdr)
        if head == "define-library":
            location = reader.location(form)
            if location and (comment := preceding_comment(lines, location[0])):
                # Library declarations are keyed by their actual import name,
                # distinct from the string keys of their individual bindings.
                name = tuple(part.name if isinstance(part, Symbol) else part
                             for part in list_items(args[0]))
                result[name] = {"scribble": comment}
            for child in args[1:]:
                visit(child)
        elif head == "begin":
            for child in args:
                visit(child)
        elif head in {"include", "include-ci", "include-library-declarations"}:
            for filename in args:
                result.update(definitions(
                    path.parent / str(filename),
                    fold_case=head == "include-ci", seen=seen,
                ))
        elif args:
            target = args[0]
            name = symbol(target.car if isinstance(target, Pair) else target)
            location = reader.location(form)
            if name is None or location is None:
                return
            line = location[0]
            record = {
                "line": line,
                "source": path.relative_to(ocotillo.package_dir().parent.resolve()).as_posix(),
            }
            if comment := preceding_comment(lines, line):
                record["scribble"] = comment
            if head in {"define-syntax", "define-syntax-parameter"}:
                if len(args) > 1 and isinstance(args[1], Pair) and symbol(args[1].car) == "syntax-rules":
                    rules = list_items(args[1].cdr)
                    start = 2 if rules and isinstance(rules[0], Symbol) else 1
                    record["syntax_patterns"] = [
                        source(rule.car) for rule in rules[start:] if isinstance(rule, Pair)
                    ]
            elif isinstance(target, Pair):
                record["scheme_formals"] = [source(target.cdr)]
            elif len(args) > 1 and isinstance(args[1], Pair):
                value = args[1]
                kind = symbol(value.car)
                if kind == "lambda":
                    record["scheme_formals"] = [source(value.cdr.car)]
                elif kind == "case-lambda":
                    record["scheme_formals"] = [
                        source(clause.car) for clause in list_items(value.cdr)
                        if isinstance(clause, Pair)
                    ]
            result[name] = record

    for form in reader:
        visit(form)
        reader.forget()
    return result


def binding_origin(module, name):
    binding = vars(module)[EXPORT_TABLE][names.munge(name)]
    env = ModuleEnv.of(binding.globals)
    home, internal = env.origins.get(binding.name, (env, binding.name))
    return (home.name if isinstance(home, ModuleEnv) else home.__name__,
            names.demunge(internal))


def procedure_details(value):
    raw = getattr(value, "_scheme_raw", value)
    try:
        signature = str(inspect.signature(raw))
    except (TypeError, ValueError):
        signature = None
    record = {
        "python_signature": signature,
        "implementation_module": getattr(raw, "__module__", None),
        "implementation_name": getattr(raw, "__name__", None),
    }
    # Never publish inherited type-level documentation for a class or value.
    if inspect.isroutine(raw) and raw.__doc__:
        record["docstring"] = inspect.cleandoc(raw.__doc__)
    return record


def extract():
    specs = [
        (spec, path) for path in libraries.bundled_libraries().values()
        for spec, declared in entry_libraries(path) if declared
    ]
    source_defs = {
        libraries.module_name(spec): definitions(path) for spec, path in specs
    }
    result = []
    for spec, path in specs:
        lib = [names.demunge(part) if isinstance(part, str) else part for part in spec]
        module = libraries.load(spec)
        records = []
        for name, value in sorted(module.__scheme_exports__.items()):
            home, original = binding_origin(module, name)
            kind = "parameter" if isinstance(value, Parameter) else "procedure" if callable(value) else "value"
            record = {
                "name": name, "kind": kind, "origin_module": home,
                "origin_name": original,
            }
            record.update(source_defs.get(home, {}).get(original, {}))
            local = source_defs.get(module.__name__, {}).get(name, {})
            if "scribble" in local:
                record["scribble"] = local["scribble"]
            if kind == "procedure":
                record.update(procedure_details(value))
            records.append(record)
        for name, internal in sorted(module.__scheme_macros__.items()):
            macro = getattr(module._macro_, internal)
            home = getattr(getattr(macro, "env", None), "name", None)
            if type(macro).__name__ == "Special":
                home = "ocotillo.lang.core"
            original = getattr(macro, "name", name)
            original = names.demunge(original) if isinstance(original, str) else name
            record = {
                "name": name, "kind": "syntax", "origin_module": home,
                "origin_name": original, "macro_type": type(macro).__name__,
            }
            record.update(source_defs.get(home, {}).get(original, {}))
            local = source_defs.get(module.__name__, {}).get(name, {})
            for key, val in local.items():
                if key == "scribble" or key not in record:
                    record[key] = val
            records.append(record)
        result.append({
            "library": lib, "module": module.__name__,
            "source": path.relative_to(ocotillo.package_dir().parent).as_posix(),
            **source_defs.get(module.__name__, {}).get(tuple(lib), {}),
            "exports": sorted(records, key=lambda row: (row["name"], row["kind"])),
        })
    return sorted(result, key=lambda item: tuple(map(str, item["library"])))
