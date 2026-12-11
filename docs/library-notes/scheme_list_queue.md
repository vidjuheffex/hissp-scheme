# (scheme list queue)

`(scheme list-queue)` implements the SRFI 117 queue API with endpoint pointers
and shared mutable Scheme pairs. Its list conversions intentionally share
storage; `list-queue-append!` splices source lists and leaves their post-call
contents unspecified as permitted by the SRFI. Back removal is linear.
