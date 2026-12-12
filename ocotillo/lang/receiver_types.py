"""Conservative receiver hints over the compiler's already-resolved IR.

This is editor metadata, not a separate Scheme binder or runtime type
checker. Only explicit literals/constructors and single initializers are
tracked. Facts never escape the analysis snapshot.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from ocotillo.lang import ir


@dataclass(frozen=True, slots=True)
class Hint:
    receiver: object
    dependencies: frozenset = frozenset()
    derived: bool = False

    def from_binding(self, key=None):
        dependencies = self.dependencies if key is None else self.dependencies | {key}
        if len(dependencies) > 64:
            return None
        return replace(self, dependencies=dependencies, derived=True)


def children(node):
    """IR children, not literal data, syntax objects or Variable backedges."""
    if type(node) in (ir.Const, ir.Python, ir.SyntaxTemplate, ir.CaseTest,
                      ir.Import, ir.Exports, ir.DefineSyntax):
        return
    for slot in node.__slots__:
        value = getattr(node, slot)
        if isinstance(value, ir.Node):
            yield value
        elif type(value) in (list, tuple):
            for child in value:
                if isinstance(child, ir.Node):
                    yield child
                elif type(child) is tuple:
                    yield from (part for part in child if isinstance(part, ir.Node))


class ReceiverTypes:
    def __init__(self, project):
        self.project = project
        self.entry = None
        self.globals = {}
        self.defined = set()
        self.invalid = set()
        self.methods = {}
        self.inference_safe = True

    def observe(self, identifier, node):
        self.methods[node] = identifier, None

    def global_key(self, node, env):
        if node.module is not None and node.module not in self.project.envs:
            return None
        return self.project.global_reference(node, env)

    def hint(self, node, env, local):
        direct = self.project.receiver_type(node)
        if direct is not None:
            return Hint(direct)
        if type(node) is ir.LocalRef:
            hint = local.get(node.variable)
            if hint is not None and not node.variable.assigned:
                return hint.from_binding()
        elif type(node) is ir.GlobalRef:
            key = self.global_key(node, env)
            hint = self.globals.get(key)
            if hint is not None and key not in self.invalid:
                return hint.from_binding(key)
        elif type(node) is ir.Call and type(node.function) is ir.GlobalRef:
            ref = node.function
            key = self.global_key(ref, env)
            home = self.project.envs.get(ref.module, env) if ref.module else env
            # A compiler-recognized, immutable Python import can name a
            # constructor too. An arbitrary Scheme alias or function cannot.
            if (isinstance(key, tuple) and key[0] == "python"
                    and home.constant(ref.name)):
                receiver = self.project.python.constructor_type(key[1], key[2])
                if receiver is not None:
                    return Hint(receiver, frozenset({key}), True)
        return None

    def bind(self, local, variable, value, env):
        if not variable.assigned:
            self.project.note_procedure(variable, value)
            hint = self.hint(value, env, local)
            if hint is not None:
                local[variable] = hint

    def visit(self, node, env, local):
        self.project.step()
        kind = type(node)
        if kind is ir.Let:
            # Parallel initializers are expanded in the outer scope.
            for value in node.values:
                self.visit(value, env, local)
            scoped = local.copy()
            for variable, value in zip(node.variables, node.values):
                if not variable.assigned:
                    self.project.note_procedure(variable, value)
                    hint = self.hint(value, env, local)
                    if hint is not None:
                        scoped[variable] = hint
            self.visit(node.body, env, scoped)
            return
        if kind is ir.Scope:
            # Internal definitions/letrec*: do not infer forward values.
            scoped = local.copy()
            for variable, value in node.items:
                self.visit(value, env, scoped)
                if variable is not None:
                    self.bind(scoped, variable, value, env)
            return
        if kind is ir.MethodCall and node in self.methods:
            identifier, _ = self.methods[node]
            self.methods[node] = identifier, self.hint(node.value, env, local)
        elif kind is ir.Define:
            # A definition inside an expression is not an unconditional
            # initializer. Invalidate that module name instead.
            self.invalid.add((env, node.name))
        elif kind is ir.SetGlobal:
            home = self.project.envs.get(node.module, env) if node.module else env
            self.invalid.add((home, node.name))
        for child in children(node):
            self.visit(child, env, local)

    def stage(self, env, node):
        if env is not self.entry:
            return
        if type(node) is ir.Define:
            key = env, node.name
            if key in self.defined:
                self.invalid.add(key)
            self.defined.add(key)
            self.visit(node.value, env, {})
            if key not in self.invalid:
                hint = self.hint(node.value, env, {})
                if hint is not None:
                    self.globals[key] = hint
        else:
            self.visit(node, env, {})

    def rebind(self, env, name):
        if (env, name) in self.defined:
            self.invalid.add((env, name))

    def finish(self):
        # Assignments are known after expansion, including those in closures
        # or later forms. No inferred fact survives a write to a dependency.
        for env in self.project.envs.values():
            self.invalid.update((env, name) for name in env.assigned)
        for node, (identifier, hint) in self.methods.items():
            if (hint is not None and hint.derived
                    and (not self.inference_safe or hint.dependencies & self.invalid)):
                hint = None
            receiver = (hint.receiver if hint is not None
                        else self.project.receiver_type(node.value))
            self.project.emit_method(identifier, node, receiver)
