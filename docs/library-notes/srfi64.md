# SRFI 64

`(srfi 64)` provides test macros such as `test-group`, `test-equal`, and
`test-error`, with a partial, shared-state runner rather than the complete
SRFI-64 runner API. `test-runner-simple` and `test-runner-current` return
`"default"`; `test-runner-current!` returns its argument without installing it.
`test-runner-group-path` always returns `'()`, and `test-result-ref` returns
only its supplied default (or `#f`). `test-skip` and `test-expect-fail` are
inert: tests still run and failures count normally.

The macros are written with `syntax-rules`. The body of a `test-group` is a
procedure's, as SRFI 64 gives it: its definitions are the group's own and come
before its expressions, and the group ends however its body is left. Between
`test-begin` and `test-end` at the top level, definitions and tests can alternate.
