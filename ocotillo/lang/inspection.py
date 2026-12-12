"""Source-only Scheme and Python binding inspection.

Reuse the reader and compiler's import-set transformations. Analyze written
declarations and explicitly supported lexical forms, not arbitrary macro
expansions or runtime effects. Unknown bindings stay unknown.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

from ocotillo import libraries, names
from ocotillo.lang.expand import CORE, import_spec
from ocotillo.lang.module import _import_plan, _python_name, library_module_name
from ocotillo.lang.python_sources import PythonSources
from ocotillo.lang.read import IncompleteInput, LocatedSourceReader
from ocotillo.lang.source_info import Binding, Source, Span
from ocotillo.lang.syntax import interop


# Recognize a small set of derived forms by the binding that supplied them,
# rather than their spelling at the call site.
_DERIVED = {
    "(scheme base)": {"and", "or", "when", "unless", "define-record-type", "define-values"},
    "(concurrency futures)": {"future", "async"},
}
_EXPRESSIONS = {"if", "and", "or", "when", "unless", "future", "async"}
_DEFINITIONS = {"define", "define-syntax", "define-syntax-parameter",
                "define-record-type", "define-values"}
_LETS = {"let", "let*", "letrec", "letrec*"}


def library_label(spec):
    return "(" + " ".join(names.demunge(part) if isinstance(part, str) else str(part)
                         for part in spec) + ")"


@dataclass(frozen=True, slots=True)
class Visible:
    binding: Binding
    imported_from: str | None = None
    import_site: Span | None = None


@dataclass(slots=True, eq=False)
class Scope:
    origin: str
    parent: Scope | None = None
    bindings: dict[str, Visible] = field(default_factory=dict)

    def lookup(self, name):
        frame = self
        while frame is not None:
            if name in frame.bindings:
                return frame.bindings[name]
            frame = frame.parent
        return None

    def child(self):
        return Scope(self.origin, self)

    def module(self):
        frame = self
        while frame.parent is not None:
            frame = frame.parent
        return frame

    def dot_syntax(self):
        return any(visible.binding.syntax == "dot-syntax"
                   for visible in self.module().bindings.values())


@dataclass(frozen=True, slots=True)
class Hit:
    span: Span
    name: str
    visible: Visible | None
    role: str
    reason: str | None = None


class Inspector:
    """One source snapshot and its dependencies, independent of runtime state."""

    def __init__(self, path, *, text=None, library_path=()):
        self.path = Path(path).resolve()
        self.configuration = libraries.source_settings(self.path, library_path=library_path)
        self.python = PythonSources(self.path)
        self.source = Source(self.path, self.path.read_text("utf-8") if text is None else text)
        self.documents = {}
        self.exports = {}
        self.loading = set()
        self.including = set()
        self.definitions = {}
        self.hits = {}
        self.diagnostics = []
        self.core = {
            name: Binding(name, "syntax", "ocotillo.lang.core", syntax=name)
            for name in CORE
        }
        self.dot = Binding("dot-syntax", "syntax", "ocotillo.lang.dot_syntax",
                           syntax="dot-syntax")
        self.forms = self.read(self.source)
        self.documents[(self.path, False)] = self.source, self.forms
        self.sequence(self.source, self.forms, self.module_scope(str(self.path)), True)

    def module_scope(self, origin):
        return Scope(origin, bindings={
            name: Visible(self.core[name]) for name in ("import", "define-library")
        })

    def diagnose(self, source, message, node=None):
        if source.path == self.path:
            self.diagnostics.append({
                "message": message,
                "range": asdict(source.location(node)) if node is not None else None,
            })

    def read(self, source, *, fold_case=False):
        reader = LocatedSourceReader(source.text, str(source.path), fold_case=fold_case)
        forms = []
        try:
            for form in reader:
                forms.append(form)
                reader.forget()
        except (SyntaxError, RecursionError) as error:
            self.diagnose(source, str(error))
            if isinstance(error, IncompleteInput) and reader.partial is not None:
                forms.append(reader.partial)
        return tuple(forms)

    def document(self, path, *, fold_case=False):
        key = (path, fold_case)
        if key not in self.documents:
            source = self.source if path == self.path else Source(path, path.read_text("utf-8"))
            self.documents[key] = source, self.read(source, fold_case=fold_case)
        return self.documents[key]

    def mark(self, source, node, visible, role="reference", reason=None):
        if source.path == self.path and node.symbol is not None:
            self.hits[(node.start, node.end)] = Hit(
                source.location(node), node.symbol, visible, role, reason
            )

    def bind(self, source, node, scope, kind="variable", **metadata):
        if node.symbol is None:
            return None
        key = (scope, source.path, node.start, node.end)
        binding = self.definitions.get(key)
        if binding is None:
            binding = Binding(node.symbol, kind, scope.origin,
                              definition=source.location(node),
                              scope="local" if scope.parent is not None else "module", **metadata)
            self.definitions[key] = binding
        scope.bindings[node.symbol] = visible = Visible(binding)
        self.mark(source, node, visible, "definition")
        return binding

    def head(self, node, scope):
        items = node.items
        if not items or items[0].symbol is None:
            return None
        visible = scope.lookup(items[0].symbol)
        return visible.binding.syntax if visible is not None else None

    def python_library(self, module, only):
        if module == "ocotillo.lang.core":
            table = dict(self.core)
            for name in ("declaration-module", "er-macro-transformer", "make-variable-transformer"):
                value = self.python.attribute("ocotillo.lang.expand", name.replace("-", "_"))
                if value is not None:
                    table[name] = value
            return {names.munge(name): binding for name, binding in table.items()}
        if module == "ocotillo.lang.dot_syntax":
            return {names.munge("dot-syntax"): self.dot}

        record = self.python.module(module)
        if record is None:
            if only is None:
                raise SyntaxError(f"Python module source unavailable: {module}")
            # An explicitly declared attribute may be provided dynamically.
            table = {}
            public = ()
        else:
            table, public = record
        if only is not None:
            result = {}
            for name in only:
                attribute = _python_name(name)
                result[names.munge(names.demunge(name))] = (
                    table.get(attribute) or Binding(
                        attribute, "unknown", module, "python", status="declared"
                    )
                )
            return result
        return {names.munge(name.replace("_", "-")): table.get(name) or Binding(
                    name, "unknown", module, "python", status="declared")
                for name in public}

    def load_import(self, spec, only, module, origins):
        if isinstance(spec, tuple):
            provider = library_label(spec)
            table = self.scheme_library(spec)
            if table is None:
                raise SyntaxError(f"Scheme library source unavailable: {provider}")
            return table, {}, provider
        provider = library_module_name(spec)
        return self.python_library(provider, only), {}, provider

    def imports(self, source, specs, scope):
        for node in specs:
            if not node.complete:
                continue
            try:
                values, macros, provider = _import_plan(
                    import_spec(node.datum), loader=self.load_import
                )
            except (SyntaxError, OSError, UnicodeError, ValueError, TypeError, RecursionError) as error:
                self.diagnose(source, str(error), node)
                continue
            site = source.location(node)
            for name, binding in (values | macros).items():
                scope.bindings[names.demunge(name)] = Visible(binding, provider, site)

    def scheme_library(self, spec):
        if spec in self.exports:
            return self.exports[spec]
        if spec in self.loading or not spec:
            return None
        library = libraries.find(spec, configuration=self.configuration)
        if library.path is None:
            return None
        self.loading.add(spec)
        try:
            source, forms = self.document(library.path.resolve())
            for form in forms:
                items = form.items
                if (len(items) >= 2 and items[0].symbol == "define-library"
                        and items[1].complete and import_spec(items[1].datum) == spec):
                    result = self.library(source, form, False)
                    self.exports[spec] = result
                    return result
            return None
        finally:
            self.loading.remove(spec)

    def library(self, source, form, scan):
        items = form.items
        if len(items) < 2 or not items[1].complete:
            return {}
        try:
            spec = import_spec(items[1].datum)
        except SyntaxError as error:
            self.diagnose(source, str(error), items[1])
            return {}
        if not isinstance(spec, tuple) or not spec:
            return {}
        scope = self.module_scope(library_label(spec))
        export_nodes = []

        def declaration(doc, node):
            parts = node.items
            if not parts:
                return
            head = parts[0].symbol
            if head == "export":
                export_nodes.extend((doc, part) for part in parts[1:])
            elif head == "import":
                self.imports(doc, parts[1:], scope)
            elif head == "begin":
                self.sequence(doc, parts[1:], scope, scan)
            elif head == "include-library-declarations":
                self.include(doc, parts[1:], False, declaration)
            elif head in ("include", "include-ci"):
                self.include(doc, parts[1:], head == "include-ci",
                             lambda child_doc, child: self.walk(child_doc, child, scope, scan))
            elif head == "cond-expand":
                # Selecting a branch can require dynamic import discovery.
                self.diagnose(doc, "conditional library declarations not analyzed", node)

        for clause in items[2:]:
            declaration(source, clause)
        result = {}
        for doc, node in export_nodes:
            children = node.items
            if node.symbol is not None:
                internal, external = node, node
            elif len(children) == 3 and children[0].symbol == "rename":
                internal, external = children[1:]
            else:
                continue
            if internal.symbol is None or external.symbol is None:
                continue
            visible = scope.lookup(internal.symbol)
            if visible is None:
                # An export is not proof that an unknown macro generated it.
                binding = Binding(internal.symbol, "unknown", scope.origin,
                                  definition=doc.location(internal), status="declared")
                visible = Visible(binding)
            if scan:
                self.mark(doc, internal, visible, "export")
                self.mark(doc, external, visible, "export")
            result[names.munge(external.symbol)] = visible.binding
        return result

    def include(self, source, nodes, fold_case, visit):
        for node in nodes:
            if type(node.datum) is not str or not node.complete:
                continue
            path = (source.path.parent / node.datum).resolve()
            if path in self.including or path == source.path:
                self.diagnose(source, "cyclic include not analyzed", node)
                continue
            self.including.add(path)
            try:
                doc, forms = self.document(path, fold_case=fold_case)
                for form in forms:
                    visit(doc, form)
            except (OSError, UnicodeError) as error:
                self.diagnose(source, str(error), node)
            finally:
                self.including.remove(path)

    def identifier(self, source, node, scope, *, receiver=None, role="reference", scan=True):
        name = node.symbol
        if name is None:
            return None
        how = interop(str(node.datum)) if scope.dot_syntax() else None
        reason = None
        if how is None:
            visible = scope.lookup(name)
        elif how[0] == "python":
            binding = self.python.attribute(how[1], how[2][0]) if len(how[2]) == 1 else None
            visible = Visible(binding) if binding is not None else None
            reason = "Python attribute is not statically available"
        elif how[0] == "method":
            binding = self.python.method(receiver.datum, how[1]) if receiver is not None else None
            visible = Visible(binding) if binding is not None else None
            reason = "Python method requires a known receiver type"
        else:
            visible = None
            reason = "Python object attribute requires a known receiver type"
        if scan:
            self.mark(source, node, visible, role, reason if visible is None else None)
        return visible

    def formals(self, source, node, scope, *, skip_first=False):
        if node.symbol is not None:
            self.bind(source, node, scope, "parameter")
        else:
            for formal in node.items[int(skip_first):]:
                self.bind(source, formal, scope, "parameter")
            if node.tail is not None:
                self.bind(source, node.tail, scope, "parameter")

    def define(self, source, form, scope, syntax, scan, *, declare_only=False):
        args = form.items[1:]
        if not args:
            return
        target = args[0]
        doc = source.preceding_comment(form)
        if syntax == "define-record-type":
            if len(args) < 3:
                return
            self.bind(source, target, scope, "record-type", documentation=doc)
            constructor = args[1].items
            if constructor:
                self.bind(source, constructor[0], scope, "procedure",
                          signature=source.written(args[1]), documentation=doc)
            predicate = args[2]
            if predicate.symbol is not None:
                self.bind(source, predicate, scope, "procedure",
                          signature=f"({predicate.symbol} object)", documentation=doc)
            for field in args[3:]:
                for i, accessor in enumerate(field.items[1:3]):
                    if accessor.symbol is not None:
                        self.bind(source, accessor, scope, "procedure",
                                  signature=f"({accessor.symbol} record{' value' if i else ''})")
            return
        if syntax == "define-values":
            for name in (*target.items, *([target.tail] if target.tail else [])):
                self.bind(source, name, scope, documentation=doc)
            if target.symbol is not None:
                self.bind(source, target, scope, documentation=doc)
            if scan and not declare_only and len(args) == 2:
                self.walk(source, args[1], scope, True)
            return
        if syntax in ("define-syntax", "define-syntax-parameter"):
            if target.symbol is None:
                return
            known = target.symbol if target.symbol in _DERIVED.get(scope.origin, ()) else None
            binding = self.bind(source, target, scope, "syntax", documentation=doc, syntax=known)
            if len(args) == 2:
                rules = args[1].items
                if len(rules) >= 2 and rules[0].symbol == "syntax-rules":
                    patterns = rules[3:] if rules[1].symbol is not None else rules[2:]
                    binding.signature = "\n".join(source.written(rule.items[0])
                                                   for rule in patterns if rule.items) or None
            return

        if target.items and target.items[0].symbol is not None:
            body = args[1:]
            if len(body) > 1 and type(body[0].datum) is str:
                doc = doc or body[0].datum
            self.bind(source, target.items[0], scope, "procedure",
                      documentation=doc, signature=source.written(target))
            if scan and not declare_only:
                frame = scope.child()
                self.formals(source, target, frame, skip_first=True)
                self.sequence(source, body, frame, True, internal=True)
            return
        if target.symbol is None:
            return
        binding = self.bind(source, target, scope, documentation=doc)
        if declare_only or len(args) != 2:
            return
        rhs = args[1]
        if rhs.symbol is not None:
            visible = self.identifier(source, rhs, scope, scan=scan)
            if visible is not None and visible.binding is not binding:
                binding.target = visible.binding
                binding.kind = "alias"
        else:
            parts = rhs.items
            if len(parts) >= 2 and self.head(rhs, scope) == "lambda":
                binding.kind = "procedure"
                formals = parts[1]
                written = source.written(formals)
                if formals.opening == "(" and formals.complete:
                    written = written[1:-1].strip()
                    binding.signature = "(" + target.symbol + (" " + written if written else "") + ")"
                elif formals.symbol is not None:
                    binding.signature = f"({target.symbol} . {written})"
                if len(parts) > 3 and type(parts[2].datum) is str:
                    binding.documentation = doc or parts[2].datum
            if scan:
                self.walk(source, rhs, scope, True)

    def sequence(self, source, forms, scope, scan, *, internal=False):
        # Mutually visible direct internal definitions. Unknown macro
        # expansions are not searched for additional binders.
        if internal:
            for form in forms:
                syntax = self.head(form, scope)
                if syntax not in _DEFINITIONS:
                    break
                self.define(source, form, scope, syntax, False, declare_only=True)
        for form in forms:
            self.walk(source, form, scope, scan)

    def let(self, source, form, scope, syntax):
        args = list(form.items[1:])
        if not args:
            return
        tag = args.pop(0) if syntax == "let" and args[0].symbol is not None else None
        if not args:
            return
        pairs = [clause.items for clause in args[0].items
                 if len(clause.items) == 2 and clause.items[0].symbol is not None]
        frame = scope.child()
        if tag is not None:
            self.bind(source, tag, frame, "procedure")
        if syntax in ("letrec", "letrec*"):
            for name, value in pairs:
                self.bind(source, name, frame)
        for name, value in pairs:
            self.walk(source, value, scope if syntax == "let" else frame, True)
            if syntax == "let*":
                frame = frame.child()
            if syntax not in ("letrec", "letrec*"):
                self.bind(source, name, frame)
        self.sequence(source, args[1:], frame, True, internal=True)

    def walk(self, source, node, scope, scan):
        if node.symbol is not None:
            if scan:
                self.identifier(source, node, scope)
            return
        parts = node.items
        if not parts or node.tail is not None:
            return
        head, *args = parts
        syntax = self.head(node, scope)
        if syntax in _DEFINITIONS:
            if scan:
                self.identifier(source, head, scope)
            self.define(source, node, scope, syntax, scan)
            return
        if syntax == "import":
            self.imports(source, args, scope)
            return
        if syntax == "define-library":
            self.library(source, node, scan)
            return
        if syntax == "begin":
            if scan:
                self.identifier(source, head, scope)
            self.sequence(source, args, scope, scan)
            return
        if syntax in ("include", "include-ci"):
            self.include(source, args, syntax == "include-ci",
                         lambda doc, child: self.walk(doc, child, scope, scan))
            return
        if not scan:
            return
        if head.symbol is not None:
            visible = self.identifier(source, head, scope, receiver=args[0] if args else None)
        else:
            self.walk(source, head, scope, True)
            visible = None
        if syntax in ("quote", "quasiquote", "syntax"):
            return
        if syntax == "lambda" and args:
            frame = scope.child()
            self.formals(source, args[0], frame)
            self.sequence(source, args[1:], frame, True, internal=True)
        elif syntax in _LETS:
            self.let(source, node, scope, syntax)
        elif syntax == "set!" and len(args) == 2:
            self.identifier(source, args[0], scope, role="write")
            self.walk(source, args[1], scope, True)
        elif syntax in _EXPRESSIONS or (
                visible is not None and visible.binding.kind not in ("syntax", "unknown")):
            for arg in args:
                self.walk(source, arg, scope, True)
        elif head.symbol is None:
            for arg in args:
                self.walk(source, arg, scope, True)
        # Unknown macro operands and unrecognized binding forms are not
        # necessarily expressions. Do not guess their lexical meanings.

    def details(self, binding):
        chain = []
        seen = set()
        while binding is not None and binding not in seen:
            seen.add(binding)
            chain.append({
                "name": binding.name, "kind": binding.kind,
                "origin": binding.origin, "language": binding.language,
                "definition": asdict(binding.definition) if binding.definition else None,
                "signature": binding.signature, "documentation": binding.documentation,
                "status": binding.status, "scope": binding.scope,
            })
            binding = (binding.target or
                       (self.python.attribute(*binding.python_target) if binding.python_target else None))
        result = chain[0].copy()
        if len(chain) > 1:
            result["implementation"] = chain[1:]
            for key in ("signature", "documentation"):
                if result[key] is None:
                    result[key] = next((entry[key] for entry in chain[1:] if entry[key]), None)
        return result

    def at(self, line, column):
        offset = self.source.offset(line, column)
        hits = [hit for hit in self.hits.values() if hit.span.contains(offset)]
        hit = min(hits, key=lambda h: h.span.end-h.span.start) if hits else None
        result = {"analysis": "source-only", "diagnostics": self.diagnostics}
        if hit is None:
            pending = list(self.forms)
            while pending:
                node = pending.pop()
                if node.start <= offset < node.end:
                    if node.symbol is not None:
                        return dict(result, status="not-analyzed", name=node.symbol,
                                    range=asdict(self.source.location(node)))
                    pending.extend(node.children)
            return dict(result, status="no-identifier")
        result.update(name=hit.name, range=asdict(hit.span), role=hit.role)
        if hit.visible is None:
            return dict(result, status="unresolved", reason=hit.reason)
        binding = hit.visible.binding
        return dict(result, status=binding.status, binding=self.details(binding),
                    scope="import" if hit.visible.imported_from else binding.scope,
                    imported_from=hit.visible.imported_from,
                    import_site=asdict(hit.visible.import_site) if hit.visible.import_site else None,
                    references=[{"range": asdict(ref.span), "role": ref.role}
                                for ref in sorted(self.hits.values(), key=lambda h: h.span.start)
                                if ref.visible is not None and ref.visible.binding is binding])


def inspect_source(path, line, column, *, text=None, library_path=()):
    """Inspect a one-based line and Unicode code-point column.

    Text, when supplied, is the unsaved buffer; dependencies are read from
    disk. The result is JSON-serializable.
    """
    return Inspector(path, text=text, library_path=library_path).at(line, column)
