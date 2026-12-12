"""Source locations and binding metadata shared by the editor tools."""

from __future__ import annotations

import re
from bisect import bisect_right
from dataclasses import dataclass, field
from pathlib import Path


_PYTHON_NAME = re.compile(r"(?:async\s+)?(?:def|class)\s+([^\s(:\[]+)")


@dataclass(frozen=True, slots=True)
class Span:
    file: str
    start: int
    end: int
    line: int
    column: int
    end_line: int
    end_column: int

    def contains(self, offset):
        return self.start <= offset < self.end


@dataclass(slots=True)
class Source:
    path: Path
    text: str
    starts: list[int] = field(init=False, repr=False)

    def __post_init__(self):
        self.starts = [0, *(m.end() for m in re.finditer("\n", self.text))]

    def offset(self, line, column):
        if not 1 <= line <= len(self.starts) or column < 1:
            raise ValueError("line and column must name a position in the source")
        start = self.starts[line - 1]
        end = self.starts[line] - 1 if line < len(self.starts) else len(self.text)
        offset = start + column - 1
        if offset > end:
            raise ValueError("column is outside the source line")
        return offset

    def position(self, offset):
        line = bisect_right(self.starts, offset)
        return line, offset - self.starts[line - 1] + 1

    def span(self, start, end):
        line, column = self.position(start)
        end_line, end_column = self.position(end)
        return Span(str(self.path), start, end, line, column, end_line, end_column)

    def written(self, node):
        return self.text[node.start:node.end]

    def location(self, node):
        return self.span(node.start, node.end)

    def preceding_comment(self, node):
        """Chibi-style documentation immediately before a written form."""
        line, _ = self.position(node.start)
        result = []
        for index in range(line - 2, -1, -1):
            previous = self.text[self.starts[index]:self.starts[index + 1]]
            text = previous.rstrip("\r\n").lstrip()
            if not text.startswith(";;>"):
                break
            result.append(text[3:].removeprefix(" "))
        return "\n".join(reversed(result)).strip() or None

    def python_offset(self, line, byte_column):
        # Python AST columns count UTF-8 bytes, not Unicode code points.
        start = self.starts[line - 1]
        end = self.starts[line] if line < len(self.starts) else len(self.text)
        return start + len(self.text[start:end].encode("utf-8")[:byte_column].decode("utf-8"))

    def python_location(self, node, name=None):
        start = self.python_offset(node.lineno, node.col_offset)
        if name is not None:
            match = _PYTHON_NAME.match(self.text, start)
            if match:
                return self.span(match.start(1), match.end(1))
        end = self.python_offset(node.end_lineno, node.end_col_offset)
        return self.span(start, end)


@dataclass(slots=True, eq=False)
class Binding:
    """Identity of a written binding, independent of any importing spelling."""

    name: str
    kind: str
    origin: str
    language: str = "scheme"
    definition: Span | None = None
    signature: str | None = None
    documentation: str | None = None
    # Known compiler syntax, or a small explicitly supported derived form.
    syntax: str | None = None
    # An alias has a binding of its own; this link describes its implementation.
    target: Binding | None = None
    python_target: tuple[str, str] | None = None
    status: str = "resolved"
    scope: str = "module"
    # Written Python class namespaces and syntactic base references.
    members: dict[str, Binding] | None = None
    bases: tuple[tuple[str, ...] | None, ...] = ()
    python_module: str | None = None
    # Signature of a written method when accessed through an instance.
    instance_signature: str | None = None
