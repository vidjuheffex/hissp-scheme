"""Compile a bundle from its fingerprinted Python sources in a fresh process."""

from importlib.machinery import PathFinder, SourceFileLoader
from pathlib import Path
import sys


class _CompilerLoader(SourceFileLoader):
    def get_code(self, fullname):
        """Compile the source even if a timestamp-based pyc appears current."""
        return self.source_to_code(self.get_data(self.path), self.path)


class _CompilerFinder(PathFinder):
    @classmethod
    def find_spec(cls, fullname, path=None, target=None):
        if fullname.partition(".")[0] not in {"hissp_scheme", "hissp"}:
            return None
        spec = super().find_spec(fullname, path, target)
        if spec and isinstance(spec.loader, SourceFileLoader):
            spec.loader = _CompilerLoader(fullname, spec.origin)
        return spec


if __name__ == "__main__":
    sys.path[0] = str(Path(__file__).resolve().parents[1])
    sys.meta_path.insert(0, _CompilerFinder)
    from hissp_scheme.build import _compile_bundle

    _compile_bundle(Path(sys.argv[1]), sys.argv[2])
