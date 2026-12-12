# Portable Fetch SRFI conformance checks

The standalone Scheme program [fetch_conformance.scm](fetch_conformance.scm)
uses R7RS-small, SRFI 180 and the proposed Fetch library. It does not import
Ocotillo internals, Python, futures, SRFI 18 or a testing SRFI.

Start a fresh local fixture service:

```sh
python tests/fetch_fixture.py
```

It prints the loopback origin, for example http://127.0.0.1:12345.
In a second terminal, run the Scheme program with that origin:

```sh
ocotillo tests/fetch_conformance.scm http://127.0.0.1:12345
```

For another Scheme, substitute its program runner and the installed Fetch
library name in the import. The script exits with an error at the first failed
assertion and reports its count when all checks pass. Stop the fixture service
with Ctrl-C. Start a fresh service for each run (gated responses are per run).

The portable program checks public behavior. The Ocotillo-specific integration
suite also exercises concurrent requests, cancellation of blocked readers, lazy
cloning and low-level transport/resource ownership. Pinned upstream WPT URL
constructor and IDNA data are in [wpt_url](wpt_url); those tests check the URL
backend without requiring a live network. The portable suite is a starting
conformance suite, not an exhaustive execution of WHATWG's browser test suite.
