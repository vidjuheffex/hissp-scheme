"""Source locations for execution with the debugger's source library mode.

A Python code object has one filename. Give a top-level compilation unit
the file of its written form, including a form read by an include. Positions
from another file within that unit are not interpreted as lines of its file.

This expander changes only location collection: the ordinary reader, macro
expansion, library resolution and execution still do the work.
"""

from collections import ChainMap
from pathlib import Path
from typing import NamedTuple

from ocotillo.lang.expand import Expander, source_text
from ocotillo.lang.read import SourceReader


class IncludedPosition(NamedTuple):
    reader: SourceReader
    offset: int


class SourceExpander(Expander):
    def __init__(self, module, reader, *, filename, evaluate):
        self.reader = reader
        self.included = {}
        self.included_forms = []
        super().__init__(
            module, filename=filename,
            positions=ChainMap(self.included, reader.positions), evaluate=evaluate,
        )

    def read_include(self, path, fold_case, keep_case):
        path = Path(path).resolve()
        reader = SourceReader(
            source_text(path), str(path), fold_case=fold_case, keep_case=keep_case,
        )
        forms = list(reader)
        # Reader positions are keyed by object identity. Keep the included
        # forms alive as long as we keep their position table.
        self.included_forms.extend(forms)
        self.included.update(
            (key, IncludedPosition(reader, offset))
            for key, offset in reader.positions.items()
        )
        return forms

    def resolve(self, position):
        if isinstance(position, IncludedPosition):
            return position
        return self.reader, position

    def locate(self, unit_reader, position):
        reader, offset = self.resolve(position)
        if reader.filename == unit_reader.filename and offset is not None:
            return reader.position(offset)
        # An include inside a procedure can put two files into one code
        # object. Let the missing AST location inherit its enclosing line
        # rather than presenting a line from the wrong file.
        return None

    def forget_includes(self):
        self.included.clear()
        self.included_forms.clear()
