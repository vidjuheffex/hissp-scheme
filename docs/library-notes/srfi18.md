# SRFI 18

`(srfi 18)` provides multithreading support: threads, mutexes, condition
variables, time objects, exception handlers, and SRFI-18 exception predicates.
The public API is Scheme source, backed by
`ocotillo/runtime/srfi18_runtime.py` because OS threads and synchronization
primitives must use CPython runtime facilities. Forced termination of another
already-running thread raises an explicit `NotImplementedError`; CPython cannot
safely kill arbitrary running threads.
