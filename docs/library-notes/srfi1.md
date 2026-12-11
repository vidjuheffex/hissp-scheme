# SRFI 1

`(srfi 1)` provides the SRFI-1 list library (`any`, `every`, `find`,
`fold-right`, `reduce`, `partition`, `delete-duplicates`, the `lset-*` set
operations, and the rest) on top of the base `Pair` runtime, backed by
`ocotillo/runtime/srfi1_runtime.py`. The procedures it shares with
`(scheme base)` and `(scheme cxr)` are re-exported from there. Its declaration
includes SRFI-1's primitive `set-car!` and `set-cdr!` exports, which preserve
the canonical base pair mutation bindings. The linear-update `!` procedures
are the same as their pure versions, which SRFI-1 permits. The adopted R7RS `(scheme list)` facade re-exports this exact SRFI-1
interface without adding other `(scheme base)` names; its 149-name inventory is
checked against the final SRFI-1 procedure index. Focused tests cover shared
binding/mutation identity and import modifiers.
