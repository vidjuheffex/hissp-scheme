"""Time the benchmark workloads under CPython, Ocotillo, and Calysto Scheme.

A workload in `workloads/` is one Scheme source, `NAME.scm`, that both Scheme
implementations load unchanged, and the same program in Python, `NAME.py`,
which also has the value its `run` must return. `NAME.ocotillo.scm` and
`NAME.calysto.scm`, where they exist, are loaded first and hold what the two
spell differently, such as an import.

Each implementation runs each workload in an interpreter of its own, so one
measurement can't warm up or slow down another. That process loads the
workload, checks what `run` returns, calls it repeatedly, and reports the
times as JSON. The fastest call is the one shown: by then a JIT has compiled
what it's going to. `startup` is timed from outside instead, as a new process
that loads the implementation and prints `(+ 1 2)`.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import json
import math
import platform
import runpy
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORKLOADS = ROOT / "workloads"
# The project's own cache is for the Python the tests run on.
BUILD_DIR = ROOT / ".scheme-build"

IMPLEMENTATIONS = {
    "cpython": "CPython",
    "ocotillo": "Ocotillo",
    "calysto": "Calysto (JIT)",
    "calysto-nojit": "Calysto (no JIT)",
}
BASELINE = "cpython"
MINIMUM_RUNS = 3
STARTUP = "startup"
STARTUP_RUNS = 10
STARTUP_DESCRIPTION = "A new process that loads the implementation and prints `(+ 1 2)`."

OCOTILLO_SESSION = f"""
from ocotillo.build import build_core_libraries
from ocotillo.lang.module import Session
build_core_libraries({str(BUILD_DIR)!r})
session = Session({{"__name__": "__main__"}})
session.bootstrap()
"""
CALYSTO_STARTUP = """
import calysto_scheme.scheme as calysto
calysto.execute_string_rm("(display (+ 1 2))")
"""
STARTUP_CODE = {
    "cpython": "print(1 + 2)",
    "ocotillo": OCOTILLO_SESSION + 'session.run("(import (scheme write)) (display (+ 1 2))")',
    "calysto": CALYSTO_STARTUP,
    # The JIT compiles a procedure when it's first called, so it costs nothing here.
    "calysto-nojit": CALYSTO_STARTUP,
}


# ---------------------------------------------------------------------------
# One measurement, in its own process
# ---------------------------------------------------------------------------


def scheme_sources(name, family):
    """The workload's source, after the implementation's prelude if it has one."""
    prelude = WORKLOADS / f"{name}.{family}.scm"
    return [*([prelude] if prelude.exists() else []), WORKLOADS / f"{name}.scm"]


def load_cpython(name):
    return runpy.run_path(str(WORKLOADS / f"{name}.py"))["run"]


def load_ocotillo(name):
    scope = {}
    exec(OCOTILLO_SESSION, scope)
    session = scope["session"]
    for path in scheme_sources(name, "ocotillo"):
        session.run(path.read_text("utf8"), path)
    return session.env["run"]


def load_calysto(name, jit=True):
    import calysto_scheme.scheme as calysto

    def evaluate(source):
        result = calysto.execute_string_rm(source)
        if calysto.exception_q(result):
            raise RuntimeError(str(result))
        return result

    if not jit:
        evaluate("(use-jit #f)")
    for path in scheme_sources(name, "calysto"):
        evaluate(path.read_text("utf8"))
    # `func` makes a Python callable of a Scheme procedure. Calling that costs
    # about 2 microseconds, where reading and evaluating "(run)" costs 75.
    return evaluate("(func run)")


LOADERS = {
    "cpython": load_cpython,
    "ocotillo": load_ocotillo,
    "calysto": load_calysto,
    "calysto-nojit": lambda name: load_calysto(name, jit=False),
}


def worker(implementation, name, min_time, max_time):
    """Load a workload and time `run` until enough time or calls have passed."""
    expected = runpy.run_path(str(WORKLOADS / f"{name}.py"))["EXPECTED"]
    began = time.perf_counter()
    run = LOADERS[implementation](name)
    load = time.perf_counter() - began
    samples = []
    began = time.perf_counter()
    while True:
        start = time.perf_counter()
        value = run()
        now = time.perf_counter()
        samples.append(now - start)
        if value != expected:
            raise SystemExit(f"run returned {value!r} where {expected!r} was expected")
        elapsed = now - began
        if elapsed >= max_time or (elapsed >= min_time and len(samples) >= MINIMUM_RUNS):
            break
    print(json.dumps({"load": load, "samples": samples}))


# ---------------------------------------------------------------------------
# Running the measurements and reporting them
# ---------------------------------------------------------------------------


def workload_names():
    return sorted(path.stem for path in WORKLOADS.glob("*.py"))


def description(name):
    """The comment a workload's Scheme source begins with."""
    if name == STARTUP:
        return STARTUP_DESCRIPTION
    first = (WORKLOADS / f"{name}.scm").read_text("utf8").splitlines()[0]
    return first.lstrip("; ")


def failure(process):
    lines = process.stderr.strip().splitlines()
    return {"error": lines[-1] if lines else f"exit status {process.returncode}"}


def measure(implementation, name, options):
    """A workload's times under one implementation: `best`, `first`, `load`, `runs`."""
    command = [
        sys.executable, __file__, "--worker", implementation, name,
        "--min-time", str(options.min_time), "--max-time", str(options.max_time),
    ]
    try:
        process = subprocess.run(
            command, capture_output=True, text=True, timeout=options.timeout
        )
    except subprocess.TimeoutExpired:
        return {"error": f"no result after {options.timeout:g} s"}
    if process.returncode:
        return failure(process)
    report = json.loads(process.stdout.splitlines()[-1])
    samples = report["samples"]
    return {
        "best": min(samples),
        "first": samples[0],
        "load": report["load"],
        "runs": len(samples),
    }


def measure_startup(implementation):
    command = [sys.executable, "-c", STARTUP_CODE[implementation]]
    samples = []
    for _ in range(STARTUP_RUNS):
        start = time.perf_counter()
        process = subprocess.run(command, capture_output=True, text=True)
        samples.append(time.perf_counter() - start)
        if process.returncode:
            return failure(process)
        if process.stdout.strip() != "3":
            return {"error": f"printed {process.stdout!r}"}
    return {"best": min(samples), "first": samples[0], "runs": len(samples)}


def milliseconds(seconds):
    value = seconds * 1000
    if value >= 100:
        return f"{value:,.0f} ms"
    return f"{value:.1f} ms" if value >= 10 else f"{value:.2f} ms"


def times(ratio):
    return f"{ratio:,.0f}x" if ratio >= 10 else f"{ratio:.1f}x"


def ratio(row, implementation):
    """How many times the baseline's time an implementation took, if both ran."""
    result = row[implementation]
    baseline = row.get(BASELINE, {})
    if implementation == BASELINE or "best" not in result or "best" not in baseline:
        return None
    return result["best"] / baseline["best"]


def cell(row, implementation):
    result = row[implementation]
    if "error" in result:
        return "failed"
    relative = ratio(row, implementation)
    suffix = "" if relative is None else f" ({times(relative)})"
    return milliseconds(result["best"]) + suffix


def table(results, implementations):
    """The results as a Markdown table, with a geometric mean over the workloads."""
    lines = [
        "| Workload | What it measures | "
        + " | ".join(IMPLEMENTATIONS[name] for name in implementations)
        + " |",
        "| --- | --- |" + " ---: |" * len(implementations),
    ]

    def add(name):
        row = results[name]
        cells = " | ".join(cell(row, implementation) for implementation in implementations)
        lines.append(f"| `{name}` | {description(name)} | {cells} |")

    workloads = [name for name in results if name != STARTUP]
    for name in workloads:
        add(name)
    if BASELINE in implementations and len(workloads) > 1:
        means = []
        for implementation in implementations:
            ratios = [ratio(results[name], implementation) for name in workloads]
            ratios = [value for value in ratios if value is not None]
            if ratios:
                mean = math.exp(sum(map(math.log, ratios)) / len(ratios))
                means.append(times(mean))
            else:
                means.append("1.0x" if implementation == BASELINE else "")
        label = f"Geometric mean of the rows above, relative to {IMPLEMENTATIONS[BASELINE]}"
        lines.append(f"| | {label} | " + " | ".join(means) + " |")
    if STARTUP in results:
        add(STARTUP)
    return "\n".join(lines)


def versions(implementations):
    found = [f"CPython {platform.python_version()}"]
    for implementation, distribution in (
        ("ocotillo", "ocotillo-scheme"),
        ("calysto", "calysto-scheme"),
    ):
        if implementation in implementations:
            found.append(f"{distribution} {importlib.metadata.version(distribution)}")
    return found


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    names = [*workload_names(), STARTUP]
    parser.add_argument(
        "workloads", nargs="*", metavar="WORKLOAD",
        help=f"what to time (default: all of {', '.join(names)})",
    )
    parser.add_argument(
        "-i", "--implementation", action="append", choices=list(IMPLEMENTATIONS),
        help="an implementation to time, repeatable (default: every one installed)",
    )
    parser.add_argument(
        "--min-time", type=float, default=1.0, metavar="SECONDS",
        help="call a workload for at least this long, and at least "
        f"{MINIMUM_RUNS} times (default: %(default)s)",
    )
    parser.add_argument(
        "--max-time", type=float, default=5.0, metavar="SECONDS",
        help="make no further call once this long has passed (default: %(default)s)",
    )
    parser.add_argument(
        "--timeout", type=float, default=600.0, metavar="SECONDS",
        help="give up on one implementation's workload after this long (default: %(default)s)",
    )
    parser.add_argument("--json", type=Path, metavar="FILE", help="also write the results here")
    parser.add_argument("--worker", nargs=2, help=argparse.SUPPRESS)
    options = parser.parse_args(argv)

    if options.worker:
        worker(*options.worker, options.min_time, options.max_time)
        return 0

    unknown = sorted(set(options.workloads) - set(names))
    if unknown:
        parser.error(f"no such workload: {', '.join(unknown)}")
    selected = [name for name in names if name in options.workloads] or names
    implementations = options.implementation or list(IMPLEMENTATIONS)
    if importlib.util.find_spec("calysto_scheme") is None:
        if any(name.startswith("calysto") for name in options.implementation or ()):
            parser.error("calysto_scheme isn't installed: `make bench` runs with it")
        print("calysto_scheme isn't installed: `make bench` runs with it", file=sys.stderr)
        implementations = [name for name in implementations if not name.startswith("calysto")]
    implementations = [name for name in IMPLEMENTATIONS if name in implementations]
    if "ocotillo" in implementations:
        # Compile the bundled libraries now, so that no measurement waits for it.
        exec(OCOTILLO_SESSION, {})

    results = {}
    for name in selected:
        row = results[name] = {}
        for implementation in implementations:
            if name == STARTUP:
                result = measure_startup(implementation)
            else:
                result = measure(implementation, name, options)
            row[implementation] = result
            outcome = result.get("error") or (
                f"{milliseconds(result['best'])}, best of {result['runs']}"
            )
            print(f"{name:12} {implementation:14} {outcome}", file=sys.stderr)

    environment = {"versions": versions(implementations), "platform": platform.platform()}
    print(table(results, implementations))
    print()
    print(f"{', '.join(environment['versions'])} on {environment['platform']}.")
    if options.json:
        report = {**environment, "results": results}
        options.json.write_text(json.dumps(report, indent=2) + "\n", "utf8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
