# Chibi R7RS tests

The default `uv run scheme-test` command runs the local SRFI-64 suites, then runs all selected cases from the pinned Chibi source in a fresh Scheme environment. The runner uses a temporary working directory for upstream file tests.

[r7rs-tests.scm](r7rs-tests.scm) is an unmodified copy from [Chibi commit f4e6258](https://github.com/ashinn/chibi-scheme/blob/f4e6258c44a49fb58d91386c48f7de05c0dc7fd0/tests/r7rs-tests.scm). See [COPYING](COPYING) for the license.

## Why some upstream cases are excluded

The runner includes each upstream case unless its lines appear in `OMIT`. Every selected case is currently expected to pass. The line numbers below refer to the [pinned Scheme source](r7rs-tests.scm).

| Upstream lines | Feature | Reason for exclusion |
| --- | --- | --- |
| 1228, 1322 | Character and string predicates | Hissp Scheme represents characters as one-character Python strings. Both `(char? "a")` and `(string? #\a)` therefore return true. Chibi expects false for each. |
| 1339–1344, 1475–1497 | String mutation | These cases inspect a string after `string-set!`, `string-fill!` or `string-copy!` mutates it in place. Scheme strings use immutable Python `str` objects, so those operations raise an error. |
| 1789–1805 | Continuation re-entry | Chibi saves a continuation, leaves a `dynamic-wind` body, then invokes the continuation to re-enter it. Hissp Scheme supports escaping while the original `call/cc` is active. Re-entry after it returns is unsupported. |
| 1959–1974 | Evaluation environments | The examples evaluate Scheme data in explicitly constructed environments. They require `eval`, `environment` and the R5RS `null-environment` interface from libraries the project does not provide. |
| 2465 | Hexadecimal rational | Chibi expects `#f` when parsing `#x4000000000000001/3e1`. The reader applies radix 16 to both halves of the fraction. In that radix, `e` is a digit and the denominator `3e1` is 993, so the reader returns an exact rational. |

Three omitted ranges are harness details. Lines 1–42 and 2537 contain upstream setup and the outer test-group boundaries, which the local adapter and runner replace. Lines 603–621 are examples already commented out upstream.

When a feature becomes available, remove its range from [the runner](run.py) and run `uv run scheme-test` to exercise the original assertions. When changing the upstream pin, review the line ranges before updating the checksum.

[adapter.scm](adapter.scm) maps the upstream assertions to SRFI-64, compares inexact real results with Chibi’s tolerance, and recognizes a NaN expectation explicitly. The passing count measures individual Scheme assertions. Expected failures are counted per upstream example, including examples that fail during compilation.

To run the selected upstream cases on their own in strict mode:

```sh
uv run python tests/chibi/run.py --strict
```
