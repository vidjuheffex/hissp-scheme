# SRFI 177

`(srfi 177)` provides keyword-call syntax: `call/kw`, `lambda/kw`, and
`define/kw`. They are core forms, since they compile to Python
keyword-argument calls and keyword-only parameters, which Scheme has no
spelling for. A keyword that a `syntax-rules`
template writes is the name as written, in a call and in `lambda/kw` and
`define/kw` formals. Inside such a procedure the written name is a parameter,
so an expression the macro's caller supplies can't reach an outer variable of
that name. `define/kw` is a definition like `define`: at the top level it
defines a global, and in a body a variable of that body. The body of a
`lambda/kw` or `define/kw` procedure is a Scheme body, so its definitions
are its own. A keyword can have any name, including `else`, `if` and
`class`, and reaches a Python procedure as written.
