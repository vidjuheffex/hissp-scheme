"""The Scheme front end: reader, expander, and compiler to Python.

    source text -> read -> data -> expand -> core forms -> emit -> Python

- `read` parses text into Scheme data and remembers where each list began.
- `syntax` has identifiers and the compile-time environments that give them
  meaning.
- `expand` turns data into the core forms of `ir`, running macros hygienically.
- `emit` turns core forms into a Python syntax tree.
- `module` reads, expands, compiles, and runs one top-level form at a time,
  and has `import`, `define-library`, and `include`.
"""
