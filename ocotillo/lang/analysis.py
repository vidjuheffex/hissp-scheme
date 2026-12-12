"""Compiler-backed source index for the experimental language server.

Drive the real expander with declarations and inert values. Never execute
the application, load its Python modules, or run its procedural macros.
Only the compiler's explicitly selected, built-in transformers may run.
This is not a hostile-input sandbox or a finished editor service.
"""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import asdict, dataclass
from functools import partial
from pathlib import Path
from types import ModuleType, SimpleNamespace

from ocotillo import libraries, names
from ocotillo.lang import derived, expand, include_context, ir, module
from ocotillo.lang.python_sources import PythonSources, literal_type
from ocotillo.lang.receiver_types import ReceiverTypes
from ocotillo.lang.read import IncompleteInput, SyntaxSourceReader
from ocotillo.lang.source_cache import file_stamp
from ocotillo.lang.source_info import Binding as Info, Source
from ocotillo.lang.syntax import (
    MISSING, Global, ModuleEnv, SourceSpan, identifier_span, module_of,
    root, written_in,
)

# These are compiler code, not Python modules selected by the workspace.
# No arbitrary macro or transformer procedure is ever called.
_DERIVED = {
    name: getattr(derived, name) for name in (
        "guard", "parameterize", "define_record_type", "define_values",
        "let_values", "let_star_values", "case_lambda", "syntax_error",
    )
}


class AnalysisGap(SyntaxError):
    """Information would require executing code or dynamic discovery."""


class AnalysisLimit(RuntimeError):
    """Stop the snapshot, rather than continuing with an exhausted budget."""


@dataclass(frozen=True, slots=True)
class ImportSite:
    provider: str
    span: SourceSpan | None


@dataclass(frozen=True, slots=True)
class Occurrence:
    name: str
    span: SourceSpan
    role: str
    key: object
    site: ImportSite | None = None


def library_label(spec):
    if isinstance(spec, str):
        return module._python_name(spec)
    return "(" + " ".join(
        names.demunge(part) if isinstance(part, str) else str(part) for part in spec
    ) + ")"


class AnalysisExpander(expand.Expander):
    """The compiler's expander, with explicit non-executing effect boundaries."""

    def __init__(self, project, env, path, positions):
        super().__init__(env, filename=str(path), positions=positions,
                         observer=project.observe)
        self.project = project
        self.imports = {}
        self.macros = {}

    def toplevel(self, form):
        try:
            self.project.step()
            yield from super().toplevel(form)
        except (SyntaxError, RecursionError) as error:
            # Never synthesize a binding or scope after a malformed declaration.
            self.project.expansion_error(self.filename, error, form)

    def expand(self, form, env, tail=False, loop=None, written=None):
        self.project.step()
        try:
            return super().expand(form, env, tail, loop, written)
        except (SyntaxError, RecursionError) as error:
            # The compiler already established this expression's environment.
            # A placeholder IR value allows later sibling expressions to be
            # inspected without inventing a lexical frame or executing code.
            self.project.expansion_error(self.filename, error,
                                         written if written is not None else form)
            return ir.Const(())

    def head_expand(self, form, env):
        self.project.step()
        return super().head_expand(form, env)

    def invoke_macro(self, binding, form, env, *, assignment=False):
        self.project.step()
        active = binding.current(env) if type(binding) is expand.SyntaxParameter else binding
        if type(active) in (expand.SyntaxRules, expand.IdentifierSyntax):
            if active.data is not None:
                raise AnalysisGap("compiled macro metadata needs source")
        elif (type(active) is not expand.Transformer
              or active.procedure not in self.project.trusted):
            raise AnalysisGap(f"procedural macro not expanded: {active.name}")
        token = expand.macro_work.set(self.project.step)
        try:
            return super().invoke_macro(binding, form, env, assignment=assignment)
        finally:
            expand.macro_work.reset(token)

    def _application(self, form, binding, env, tail, loop):
        node = super()._application(form, binding, env, tail, loop)
        # The real compiler supplies the receiver IR and method spelling.
        # No additional evaluation or independent interpretation of syntax.
        if (type(binding) is tuple and binding[0] == "method"
                and type(node) is ir.MethodCall):
            self.project.observe_method(form.car, node, self.module)
        if self.project.signature and type(node) in (ir.Call, ir.MethodCall):
            self.project.observe_call(form, form.car,
                                      "method" if type(node) is ir.MethodCall else "ordinary")
        return node

    def head_binding(self, form, env):
        binding = super().head_binding(form, env)
        if (self.project.signature and binding is expand.CORE["call/kw"]
                and type(form.cdr) is expand.Pair):
            self.project.observe_call(form, form.cdr.car, "keyword")
        return binding

    def python_value(self, module, attributes):
        # The optimizer's normal getattr can invoke a dynamic attribute hook.
        return MISSING

    def _known_value(self, binding):
        return MISSING

    def conditional_declarations(self, clauses):
        return derived.cond_expand_body(
            clauses, "define-library cond-expand",
            library_available=self.project.library_available,
        )

    def read_include(self, path, fold_case, keep_case):
        if (Path(path).resolve() == self.project.path
                and self.module is self.project.receiver_types.entry):
            self.project.entry_includes += 1
        forms, positions = self.project.read_forms(
            path, fold_case=fold_case, keep_case=keep_case
        )
        self.positions.update(positions)
        return forms

    def import_node(self, specs):
        if self.project.completion is not None:
            for spec in specs:
                self.project.completion.observe_import(self.project, spec)
        node = super().import_node(specs)
        self.imports[node] = tuple(self.project.span_of(spec) for spec in specs)
        return node

    def transformer(self, spec, env, name):
        macro, node = self._transformer_parts(spec, env, name)
        return macro or self.project.procedural(name, env, node)

    def syntax_declaration(self, identifier, name, macro, node, parameter):
        # Retain the actual parsed macro object, rather than serializing it
        # through the compiler's execution cache and losing its source spans.
        macro = macro or self.project.procedural(names.demunge(name), self.module, node)
        if parameter:
            macro = expand.SyntaxParameter(macro.name, macro)
        declaration = ir.DefineSyntax(name, parameter=parameter)
        self.macros[declaration] = macro
        self.observer(identifier, macro, "definition", self.module)
        return declaration


class ProjectAnalysis:
    """Analyze one entry document and its source dependencies.

    All identities and import sites belong to this snapshot. An editor must
    discard/rebuild them when the document or an imported source changes.
    """

    def __init__(self, path, *, text=None, library_path=(), work_limit=250_000,
                 overlays=None, source_cache=None, completion=None, signature=False):
        self.path = Path(path).resolve()
        self.completion = completion
        self.signature = signature
        self.call_sites = defaultdict(set)
        self.entry_includes = 0
        self.context_owner = None
        self.context_unavailable = False
        self.configuration = libraries.source_settings(self.path, library_path=library_path)
        self.source_cache = source_cache
        self.python = PythonSources(self.path, source_cache=source_cache)
        self.receiver_types = ReceiverTypes(self)
        self.stamps = {}
        self.remaining = work_limit
        self.sources = {}
        self.overlays = {str(Path(file).resolve()): source
                         for file, source in (overlays or {}).items()}
        self.ranges = {}
        self.documents = {}
        self.providers = {}
        self.loading = set()
        self.envs = {}
        self.labels = {}
        self.python_modules = set()
        self.imported = {}
        self.occurrences = set()
        self.info = {}
        self.aliases = {}
        self.definitions = defaultdict(set)
        self.diagnostics = []
        self.complete = True
        self.uncertain = False
        self.declared_python = set()
        self.conditional = partial(derived.cond_expand, library_available=self.library_available)
        self.trusted = {*_DERIVED.values(), self.conditional, expand._define_kw}
        self.core = self.compiler_provider(
            "ocotillo.lang.core", expand.CORE,
            ("declaration-module", "er-macro-transformer", "make-variable-transformer"),
        )
        self.compiler_provider("ocotillo.lang.dot_syntax", {"dot-syntax": expand.DOT_SYNTAX})
        if text is not None:
            if len(text) > 2_000_000:
                raise AnalysisLimit("entry text exceeds the analysis size limit")
            self.sources[str(self.path)] = Source(self.path, text)
            self.stamps[str(self.path)] = file_stamp(self.path)
        try:
            forms, positions = self.read_forms(self.path)
            declared = self.declared_library(forms)
            analysis_path = self.path
            if (self.path.suffix == ".scm" and declared is None
                    and not include_context.explicit_context(forms, self.step)):
                owner, reason = include_context.discover(self)
                if reason is not None:
                    self.context_unavailable = True
                    self.diagnose(str(self.path), reason, code="include-context", severity=3)
                elif owner is not None:
                    self.context_owner = owner
                    analysis_path = owner
                    # The fragment executes in its owner's project and Python
                    # search context, not in a newly created independent module.
                    self.configuration = libraries.source_settings(owner, library_path=library_path)
                    self.python = PythonSources(owner, source_cache=source_cache)
                    forms, positions = self.read_forms(owner)
                    declared = self.declared_library(forms)
                elif any(include_context.operator(form) in (
                        "define", "define-syntax", "lambda", "let", "let*", "letrec",
                        "letrec*", "set!", "begin") for form in forms):
                    # Without imports, a standalone R7RS program lacks the
                    # binding context too. Do not manufacture an implicit prelude.
                    self.diagnose(str(self.path),
                                  "No enclosing include context or explicit imports found.",
                                  code="include-context", severity=3)
            label = library_label(declared) if declared is not None else str(analysis_path)
            self.entry, env = self.new_module(label)
            self.receiver_types.entry = env
            if not self.context_unavailable:
                self.run_forms(env, analysis_path, forms, positions)
                if self.context_owner is not None and self.entry_includes != 1:
                    self.context_unavailable = True
                    self.diagnose(str(self.path),
                                  "Could not establish one active include context.",
                                  code="include-context", severity=3)
        except AnalysisLimit as error:
            self.diagnose(str(self.path), str(error), code="analysis-limit", severity=2)
        except (AnalysisGap, OSError, UnicodeError) as error:
            self.diagnose(str(self.path), str(error), code="analysis-gap", severity=3)
        except SyntaxError as error:
            self.expansion_error(str(self.path), error, None)
        try:
            self.receiver_types.finish()
        except AnalysisLimit as error:
            self.diagnose(str(self.path), str(error), code="analysis-limit", severity=2)
        if self.context_unavailable:
            # A repeated or inactive include must not expose one arbitrarily
            # chosen lexical binding or speculative completion.
            self.occurrences = {event for event in self.occurrences
                                if event.span.file != str(self.path)}
            self.call_sites.clear()
            if self.completion is not None:
                self.completion.blocked = True
                self.completion.import_specs.clear()

    def step(self, count=1):
        self.remaining -= count
        if self.remaining < 0:
            raise AnalysisLimit("source analysis work limit reached")

    def diagnose(self, file, message, span=None, *, code="syntax-error", severity=1,
                 recovered_list=False):
        self.complete = False
        if not recovered_list:
            self.receiver_types.inference_safe = False
        if code in ("analysis-gap", "analysis-limit", "import-unavailable"):
            self.uncertain = True
        # Diagnostics from a macro's template belong to its written file.
        # Never attribute another source file's coordinates to the entry.
        if span is not None and span.file is not None:
            file = span.file
        if len(self.diagnostics) >= 128:
            return
        item = {
            "file": file, "message": message[:2000],
            "range": self.location(span) if span else None,
            "code": code, "severity": severity,
        }
        if item not in self.diagnostics:
            self.diagnostics.append(item)

    def expansion_error(self, file, error, form):
        span = self.span_of(form)
        if isinstance(error, AnalysisGap):
            code, severity = "analysis-gap", 3
        elif isinstance(error, RecursionError):
            code, severity = "analysis-limit", 2
        else:
            code, severity = "syntax-error", 2 if self.uncertain else 1
        self.diagnose(file, str(error), span, code=code, severity=severity)

    def reader_error(self, source, error):
        span = None
        if isinstance(error, SyntaxError) and error.lineno and error.offset:
            try:
                offset = source.offset(error.lineno, error.offset)
                span = source.span(offset, min(offset + 1, len(source.text)))
            except ValueError:
                pass
        code = ("incomplete-input" if isinstance(error, IncompleteInput)
                else "analysis-limit" if isinstance(error, RecursionError)
                else "read-error")
        severity = 2 if code == "analysis-limit" else 1
        self.diagnose(str(source.path), getattr(error, "msg", str(error)),
                      span, code=code, severity=severity)

    def span_of(self, datum):
        span = identifier_span(datum)
        if span is not None:
            return span
        record = self.ranges.get(id(datum))
        return record[1] if record is not None and record[0] is datum else None

    def location(self, span):
        if span is None:
            return None
        source = self.sources.get(span.file)
        return asdict(source.span(span.start, span.end)) if source is not None else asdict(span)

    def read_forms(self, path, *, fold_case=False, keep_case=None):
        path = Path(path).resolve()
        key = str(path), fold_case, keep_case
        if key in self.documents:
            forms, positions = self.documents[key]
            return forms, dict(positions)
        self.step()
        if str(path) not in self.sources:
            if len(self.sources) >= 128:
                raise AnalysisLimit("too many source files in one snapshot")
            before = file_stamp(path)
            if str(path) in self.overlays:
                text = self.overlays[str(path)]
                if len(text) > 2_000_000:
                    raise AnalysisGap(f"source file too large: {path}")
            else:
                if not path.is_file() or before is None or before[-1] > 2_000_000:
                    raise AnalysisGap(f"source file unavailable or too large: {path}")
                with path.open(encoding="utf-8") as stream:
                    text = stream.read(2_000_001)
                if len(text) > 2_000_000 or file_stamp(path) != before:
                    raise AnalysisGap(f"source changed or too large while reading: {path}")
            self.stamps[str(path)] = before
            self.sources[str(path)] = Source(path, text)
        source = self.sources[str(path)]
        cache = self.source_cache
        # Only cache complete dependency reads, not the buffer being edited.
        cache_key = ("scheme", *key)
        use_cache = cache is not None and path != self.path and str(path) not in self.overlays
        if use_cache and (cached := cache.get(cache_key, source.text)) is not None:
            forms, positions, ranges = cached
            self.step(len(forms))
        else:
            reader = SyntaxSourceReader(
                source.text, str(path), fold_case=fold_case, keep_case=keep_case,
                close_lists=64 if path == self.path else 0,
                recover_delimiters=path == self.path,
            )
            forms = []
            complete = True
            try:
                for form in reader:
                    self.step()
                    forms.append(form)
            except (SyntaxError, RecursionError) as error:
                # Other malformed reads retain only their successfully
                # parsed prefix. Do not guess where a string/datum ends.
                complete = False
                self.reader_error(source, error)
            for error in reader.read_errors:
                complete = False
                self.reader_error(source, error)
            if reader.recovered_lists:
                complete = False
                openings = reader.recovered_lists
                offset = openings[0]
                noun = "parenthesis" if len(openings) == 1 else "parentheses"
                self.diagnose(str(path),
                              f"Unclosed list: missing {len(openings)} closing {noun}.",
                              source.span(offset, offset + 1),
                              code="incomplete-input", recovered_list=True)
            forms, positions, ranges = tuple(forms), dict(reader.positions), dict(reader.ranges)
            if use_cache and complete:
                cache.put(cache_key, source.text, (forms, positions, ranges))
        self.ranges.update(ranges)
        self.documents[key] = forms, positions
        return forms, dict(positions)

    def declared_library(self, forms):
        # Source discovery only. The expander handles actual declarations,
        # exports, macro calls and every binding rule.
        for form in forms:
            if (type(form) is expand.Pair and expand.identifier_q(form.car)
                    and root(form.car).name == "define-library"
                    and type(form.cdr) is expand.Pair):
                spec = expand.import_spec(form.cdr.car)
                return spec if isinstance(spec, tuple) and spec else None
        return None

    def new_module(self, label):
        # Real ModuleEnv objects with inert values; never install them into
        # sys.modules or the execution cache.
        provider = ModuleType(f"_ocotillo_analysis_{len(self.envs)}")
        env = ModuleEnv.of(vars(provider))
        self.envs[env.name] = env
        self.labels[env] = label
        return provider, env

    def compiler_provider(self, name, macros, values=()):
        provider = ModuleType(name)
        provider.__scheme_exports__ = {key: object() for key in values}
        provider.__scheme_macros__ = {key: names.munge(key) for key in macros}
        provider._macro_ = SimpleNamespace(
            **{names.munge(key): value for key, value in macros.items()}
        )
        self.providers[name] = provider
        self.python_modules.add(provider)
        for key, macro in macros.items():
            self.info[macro] = Info(key, "syntax", name)
        return provider

    def python_provider(self, name, only):
        provider = self.providers.get(name)
        if provider is None:
            record = self.python.module(name)
            if record is None and only is None:
                raise AnalysisGap(f"Python exports unavailable from source: {name}")
            table, public = record if record is not None else ({}, ())
            provider = ModuleType(name)
            # Prevent source names from changing the metadata module's import
            # behavior. In particular never install a dynamic attribute hook.
            reserved = {
                "__getattr__", "__class__", "__dict__", "__name__", "__all__",
                "__scheme_exports__", "__scheme_macros__", "_macro_",
                module.EXPORT_TABLE,
            }
            for attribute in set(table) | set(public):
                if attribute not in reserved:
                    vars(provider)[attribute] = object()
            provider.__all__ = [attribute for attribute in public if attribute not in reserved]
            self.providers[name] = provider
            self.python_modules.add(provider)
        if provider not in (self.core, self.providers["ocotillo.lang.dot_syntax"]):
            for spelling in only or ():
                attribute = module._python_name(spelling)
                if attribute not in vars(provider):
                    # An explicit native or dynamic import is declared, not
                    # verified. Unknown syntax is not discovered this way.
                    if attribute in {"__getattr__", "__scheme_exports__", "__scheme_macros__"}:
                        raise AnalysisGap(f"dynamic Python export: {name}.{attribute}")
                    vars(provider)[attribute] = object()
                    self.declared_python.add(("python", name, attribute))
        return provider

    def provider(self, spec, only):
        self.step()
        if isinstance(spec, str):
            return self.python_provider(module._python_name(spec), only)
        if spec in self.loading:
            raise AnalysisGap(f"cyclic source import: {library_label(spec)}")
        if spec in self.providers:
            return self.providers[spec]
        library = libraries.find(spec, configuration=self.configuration)
        if library.path is None:
            raise AnalysisGap(f"Scheme library source unavailable: {library_label(spec)}")
        self.loading.add(spec)
        try:
            forms, positions = self.read_forms(library.path)
            if self.declared_library(forms) != spec:
                raise AnalysisGap(f"library declaration does not match {library_label(spec)}")
            provider, env = self.new_module(library_label(spec))
            self.run_forms(env, library.path, forms, positions)
            if module.EXPORT_TABLE not in env.globals:
                raise AnalysisGap(f"library exports incomplete: {library_label(spec)}")
            self.providers[spec] = provider
            return provider
        finally:
            self.loading.remove(spec)

    def library_available(self, spec):
        # Never call importlib.find_spec: a dotted module can initialize its
        # parent package. Unavailable source does not prove runtime absence.
        if isinstance(spec, tuple) and spec:
            if libraries.find(spec, configuration=self.configuration).path is not None:
                return True
        elif isinstance(spec, str):
            name = module._python_name(spec)
            if name in self.providers or self.python.module(name) is not None:
                return True
        raise AnalysisGap(f"cannot decide library availability without loading {spec!r}")

    def procedural(self, name, env, node):
        """Recognize only a call of the actual compiler transformer factory.

        A shadowed er-macro-transformer or an arbitrary initializer never
        gets executed, even if it uses a familiar procedure spelling.
        """
        procedure = None
        if type(node) is ir.Call and len(node.arguments) == 1 and not node.keywords:
            callee = node.function
            argument = node.arguments[0]
            if (type(callee) is ir.GlobalRef
                    and self.global_reference(callee, module_of(env)) ==
                        ("python", "ocotillo.lang.core", "er_macro_transformer")
                    and type(argument) is ir.PyRef
                    and argument.module == "ocotillo.lang.derived"
                    and len(argument.attributes) == 1):
                target = argument.attributes[0]
                procedure = self.conditional if target == "cond_expand" else _DERIVED.get(target)
        return expand.Transformer(name, env, procedure)

    def global_key(self, env, name):
        home, original = env.origins.get(name, (env, name))
        return self.origin_key(home, original)

    def origin_key(self, home, name):
        if isinstance(home, ModuleType) and home in self.python_modules:
            return ("python", home.__name__, module._python_name(name))
        return home, name

    def global_reference(self, node, env):
        home = self.envs.get(node.module, env) if node.module else env
        return self.global_key(home, node.name)

    def key_for(self, binding):
        if type(binding) is Global:
            return self.global_key(binding.module, binding.name)
        if type(binding) is tuple:
            if binding[0] == "python":
                return ("python", binding[1], ".".join(binding[2]))
            return ("dynamic-python", binding[0], str(binding[1:]))
        return binding

    def observe_call(self, form, identifier, kind):
        span = self.span_of(form)
        head = identifier_span(identifier)
        if (span is not None and head is not None and span.file == str(self.path)
                and head.file == span.file and span.start < head.start < span.end):
            self.call_sites[span.start].add((head.start, head.end, kind))

    def note_procedure(self, key, value):
        item = self.info.get(key)
        if item is None:
            return False
        if (type(value) is ir.Call and type(value.function) is ir.PyRef
                and value.function.module == "ocotillo.runtime.keywords"
                and value.function.attributes == ("scheme_keyword_procedure",)
                and len(value.arguments) == 1):
            value = value.arguments[0]
        if type(value) is not ir.Lambda:
            return False
        item.kind = "procedure"
        parameters = [v.name.name for v in value.parameters]
        if value.rest is not None:
            parameters += [".", value.rest.name.name]
        if value.keywords:
            parameters.append("(" + " ".join(v.name.name for v in value.keywords) + ")")
        item.signature = "(" + " ".join([item.name, *parameters]) + ")"
        item.documentation = item.documentation or value.doc
        return True

    def receiver_type(self, node):
        """Only literals and direct, source-known Python constructor calls."""
        if type(node) in (ir.Const, ir.Python):
            return literal_type(node.value)
        if type(node) is ir.Call and type(node.function) is ir.PyRef:
            function = node.function
            return self.python.constructor_type(function.module, ".".join(function.attributes))
        return None

    def method_key(self, receiver, name):
        self.step()
        item = self.python.receiver_method(receiver, name)
        if item is None:
            return None
        # The declaring class identifies an inherited method as well.
        key = ("python-method", item.origin, item.name)
        self.info[key] = item
        return key

    def observe_method(self, identifier, node, env):
        if identifier_span(identifier) is None:
            return
        if env is self.receiver_types.entry:
            self.receiver_types.observe(identifier, node)
        else:
            self.emit_method(identifier, node, self.receiver_type(node.value))

    def emit_method(self, identifier, node, receiver):
        span = identifier_span(identifier)
        if self.completion is not None and self.completion.matches(identifier, span):
            self.completion.observe_method(self, identifier, receiver)
            return
        key = self.method_key(receiver, node.method)
        if key is None:
            key = self.key_for(("method", node.method))
        self.occurrences.add(Occurrence(root(identifier).name, span, "reference", key))

    def observe(self, identifier, binding, role, env):
        if role == "write" and type(binding) is Global:
            self.receiver_types.invalid.add(self.key_for(binding))
        span = identifier_span(identifier)
        if span is None:
            return
        if type(binding) is tuple and binding[0] == "method":
            # The head observation precedes receiver expansion. Record the
            # method exactly once, using the actual MethodCall IR instead.
            return
        if self.completion is not None and self.completion.matches(identifier, span):
            # The synthetic occurrence never enters the real document index.
            self.completion.observe(self, identifier, role, env)
            return
        key = self.key_for(binding)
        name = root(identifier).name
        local = names.munge(name)
        site = None
        if role != "definition":
            # Imported bindings retain their actual original identity even
            # when the spelling is renamed or the import is re-exported.
            if type(binding) is Global:
                site = self.imported.get((binding.module, binding.name, key))
            elif type(binding) in (*expand._MACROS, expand.Special):
                for home in (module_of(env), written_in(identifier, module_of(env))):
                    site = self.imported.get((home, local, key))
                    if site is not None:
                        break
        self.occurrences.add(Occurrence(name, span, role, key, site))
        if role == "definition":
            self.definitions[key].add(span)
            kind = "syntax" if type(binding) in (*expand._MACROS, expand.Special) else "variable"
            scope = "local" if type(binding) is ir.Variable or not expand.module_level(env) else "module"
            source = self.sources[span.file]
            item = self.info.get(key)
            if item is None:
                item = self.info[key] = Info(
                    name, kind, self.labels.get(module_of(env), str(span.file)),
                    definition=source.span(span.start, span.end),
                    documentation=source.preceding_comment(span), scope=scope,
                )
            if kind == "syntax":
                macro = binding.default if type(binding) is expand.SyntaxParameter else binding
                if type(macro) is expand.SyntaxRules:
                    item.signature = "\n".join(expand.source(pattern) for pattern, _ in macro.rules)

    def stage_import(self, expander, node):
        env = expander.module
        plans = []
        for spec, span in zip(node.specs, expander.imports.get(node, (None,) * len(node.specs))):
            try:
                plan = module._import_plan(spec, origins=True, provider=self.provider)
            except (SyntaxError, ImportError, NameError, OSError, ValueError, TypeError) as error:
                # Missing source/export metadata is not proof that the
                # runtime cannot load this import.
                self.diagnose(expander.filename, str(error), span,
                              code="import-unavailable", severity=2)
                continue
            plans.append((spec, plan))
            values, macros, provider = plan
            label = (self.labels[ModuleEnv.of(vars(provider))]
                     if provider not in self.python_modules else provider.__name__)
            site = ImportSite(label, span)
            for name, (_, origin) in values.items():
                self.receiver_types.rebind(env, name)
                key = self.origin_key(*origin)
                self.imported[(env, name, key)] = site
            for name, macro in macros.items():
                self.receiver_types.rebind(env, name)
                self.imported[(env, name, macro)] = site
        # The existing compiler installs the plans, including its import-set
        # collision policy. The analysis doesn't implement it independently.
        module._install_import_plans(env.globals, plans)

    def stage(self, expander, node):
        env = expander.module
        kind = type(node)
        if kind is ir.Import:
            self.stage_import(expander, node)
        elif kind is ir.DefineSyntax:
            env.macros[node.name] = expander.macros[node]
        elif kind is ir.Define:
            env.globals[node.name] = object()
            key = (env, node.name)
            item = self.info.get(key)
            value = node.value
            self.aliases.pop(key, None)
            if self.note_procedure(key, value):
                pass
            elif type(value) in (ir.GlobalRef, ir.PyRef):
                target = (self.global_reference(value, env) if type(value) is ir.GlobalRef
                          else ("python", value.module, ".".join(value.attributes)))
                if target != key:
                    self.aliases[key] = target
                    if item is not None:
                        item.kind = "alias"
        elif kind is ir.Exports:
            # No real library is loaded or published: these are fresh metadata
            # modules registered exactly once in this snapshot.
            if module.EXPORT_TABLE in env.globals:
                raise AnalysisGap("multiple library declarations in one source module")
            module.install_library_exports(env.globals, node.specs, node.assigned)
        # No emitter, eval, exec, runtime function or application call.

    def run_forms(self, env, path, forms, positions):
        expander = AnalysisExpander(self, env, path, positions)
        env.upcoming = expand.written_definitions(forms, {})
        for form in forms:
            for node in expander.toplevel(form):
                try:
                    self.receiver_types.stage(env, node)
                    self.stage(expander, node)
                except (SyntaxError, ImportError, NameError, OSError) as error:
                    if isinstance(error, (AnalysisGap, SyntaxError)):
                        self.expansion_error(str(path), error, form)
                    else:
                        self.diagnose(str(path), str(error), self.span_of(form),
                                      code="analysis-gap", severity=3)

    def unresolved_diagnostics(self):
        """Conservative lint, not a proof of a runtime NameError.

        Only written references to an unknown Scheme global in the entry
        module are eligible. Python and incomplete analysis are excluded.
        Forward definitions are checked after the entire source is staged.
        """
        if not self.complete or self.completion is not None:
            return []
        env = ModuleEnv.of(vars(self.entry))
        result = []
        seen = set()
        file = str(self.path)
        candidates = (event for event in self.occurrences
                      if event.span.file == file and event.role in ("reference", "write"))
        for event in sorted(candidates, key=lambda e: (e.span.start, e.name)):
            key = event.key
            if (not isinstance(key, tuple) or key[0] is not env
                    or key in self.info or key[1] in env.globals or key[1] in env.defined):
                continue
            if (event.span.start, event.span.end) in seen:
                continue
            seen.add((event.span.start, event.span.end))
            result.append({
                "file": str(self.path), "range": self.location(event.span),
                "message": f"Unresolved Scheme binding: {event.name}",
                "code": "unresolved-binding", "severity": 2,
            })
            if len(result) >= 128:
                break
        return result

    def describe(self, key, seen=None):
        seen = set() if seen is None else seen
        if key in seen:
            return None
        seen.add(key)
        item = self.info.get(key)
        target = self.aliases.get(key)
        if item is None and isinstance(key, tuple) and key[0] == "python":
            _, provider, attribute = key
            item = self.python.attribute(provider, attribute)
            if item is None:
                item = Info(attribute, "unknown", provider, "python",
                            status="declared" if key in self.declared_python else "unresolved")
            if item.target is not None:
                target = ("python", item.target.origin, item.target.name)
            elif item.python_target is not None:
                target = ("python", *item.python_target)
        if item is None:
            if isinstance(key, tuple) and isinstance(key[0], ModuleEnv):
                home, name = key
                item = Info(names.demunge(name), "unknown", self.labels.get(home, home.name),
                            status="unresolved")
            else:
                item = Info(str(key), "unknown", "unknown", status="unresolved")
        result = {
            "name": item.name, "kind": item.kind, "origin": item.origin,
            "language": item.language, "scope": item.scope, "status": item.status,
            "definition": asdict(item.definition) if item.definition else None,
            "definitions": [self.location(span) for span in sorted(
                self.definitions.get(key, ()), key=lambda s: (s.file, s.start)
            )],
            "signature": item.signature, "documentation": item.documentation,
        }
        if target is not None:
            implementation = self.describe(target, seen)
            if implementation is not None:
                result["implementation"] = implementation
                for field in ("signature", "documentation"):
                    result[field] = result[field] or implementation[field]
        return result

    def at(self, line, column, *, file=None):
        path = str(Path(file).resolve()) if file is not None else str(self.path)
        source = self.sources[path]
        offset = source.offset(line, column)
        events = [event for event in self.occurrences
                  if event.span.file == path and event.span.start <= offset < event.span.end]
        groups = defaultdict(list)
        for event in events:
            groups[event.key].append(event)
        matches = []
        for key, occurrences in groups.items():
            sites = {event.site for event in occurrences if event.site is not None}
            result = {
                "name": occurrences[0].name,
                "range": self.location(occurrences[0].span),
                "roles": sorted({event.role for event in occurrences}),
                "binding": self.describe(key),
                "imports": [
                    {"library": site.provider, "range": self.location(site.span)}
                    for site in sorted(sites, key=lambda s: (
                        s.provider, s.span.start if s.span else -1
                    ))
                ],
                "references": [
                    {"range": self.location(event.span), "role": event.role}
                    for event in sorted(self.occurrences, key=lambda e: (
                        e.span.file, e.span.start, e.role
                    ))
                    if event.key == key and event.span.file == path
                ],
            }
            matches.append(result)
        matches.sort(key=lambda item: (
            item["binding"]["origin"], item["binding"]["name"],
            (item["binding"]["definition"] or {}).get("start", -1)
        ))
        status = ("ambiguous" if len(matches) > 1 else
                  matches[0]["binding"]["status"] if matches else "not-analyzed")
        return {"analysis": "compiler-source-only", "complete": self.complete,
                "status": status, "matches": matches, "diagnostics": self.diagnostics}


def main():
    import argparse
    import sys

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("line", type=int)
    parser.add_argument("column", type=int)
    parser.add_argument("--stdin", action="store_true")
    parser.add_argument("--library-path", action="append", default=[], type=Path)
    args = parser.parse_args()
    try:
        index = ProjectAnalysis(args.file, text=sys.stdin.read() if args.stdin else None,
                                library_path=args.library_path)
        print(json.dumps(index.at(args.line, args.column), ensure_ascii=False, indent=2))
    except (OSError, ValueError, AnalysisLimit, libraries.Error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
