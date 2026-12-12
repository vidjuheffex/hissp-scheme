"""Compare normal execution on baseline and research code, on one runner.

Warm libraries outside timed sections. Alternate fresh Python processes
using the same interpreter/dependencies, check emitted Python and workload
answers, and report medians (not an assertion on noisy CI timings).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import runpy
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKLOADS = ROOT / "benchmarks" / "workloads"
NAMES = sorted(path.stem for path in WORKLOADS.glob("*.py"))
REPEATS = 5


def measure(fn, repeats=REPEATS):
    samples = []
    for _ in range(repeats):
        start = time.perf_counter()
        fn()
        samples.append(time.perf_counter() - start)
    return statistics.median(samples)


def worker(root, cache):
    import ocotillo
    from ocotillo import libraries
    from ocotillo.lang.module import Session

    if Path(ocotillo.__file__).resolve().parent != root / "ocotillo":
        raise RuntimeError(f"wrong checkout loaded: {ocotillo.__file__}")
    libraries.configure(build_dir=cache)

    def session():
        result = Session({"__name__": "__main__"})
        result.bootstrap()
        return result

    # Rebuild base once with a separate, empty build cache per variant.
    start = time.perf_counter()
    session()
    cold = time.perf_counter() - start
    result = {"cold_base_ms": 1000 * cold, "workloads": {}}

    for name in NAMES:
        files = [WORKLOADS / f"{name}.ocotillo.scm", WORKLOADS / f"{name}.scm"]
        sources = [path.read_text("utf-8") for path in files if path.is_file()]
        expected = runpy.run_path(str(WORKLOADS / f"{name}.py"))["EXPECTED"]

        def load():
            env = session()
            # Time compilation plus top-level definition evaluation, not the
            # initial bootstrap/import of the base library.
            start = time.perf_counter()
            emitted = "\n".join(env.run(source, f"<benchmark:{name}>") for source in sources)
            return env.env["run"], emitted, time.perf_counter() - start

        loaded = [load() for _ in range(REPEATS)]
        run, emitted, _ = loaded[-1]
        if run() != expected:
            raise AssertionError(f"wrong answer: {name}")
        # Batch short workloads to reduce timer jitter.
        calls = max(1, min(20, int(0.025 / max(measure(run, 3), 0.000001))))

        def batch():
            for _ in range(calls):
                run()

        result["workloads"][name] = {
            "compile_ms": 1000 * statistics.median(sample[2] for sample in loaded),
            "runtime_ms": 1000 * measure(batch, 7) / calls,
            "python_sha256": hashlib.sha256(emitted.encode()).hexdigest(),
        }

    # A sizeable declarative-macro-heavy workload to amplify compilation
    # overhead. The ordinary reader/expander/emitter are in use, not LSP.
    macro_source = """(define-syntax twice
      (syntax-rules () ((_ e) (let ((temp e)) (+ temp temp)))))
"""
    macro_source += "\n".join(
        f"(define (f{i} n) (let ((x (twice n))) (if (> x 0) (twice x) x)))"
        for i in range(300)
    )
    def compile_macros():
        env = session()
        start = time.perf_counter()
        emitted = env.run(macro_source, "<macro-benchmark>")
        return emitted, time.perf_counter() - start

    samples = [compile_macros() for _ in range(REPEATS)]
    result["macros"] = {
        "compile_ms": 1000 * statistics.median(elapsed for _, elapsed in samples),
        "python_sha256": hashlib.sha256(samples[-1][0].encode()).hexdigest(),
    }
    print(json.dumps(result))


def parent(baseline, previous=None):
    with tempfile.TemporaryDirectory(prefix="ocotillo-performance-") as tmp:
        root = Path(tmp)
        variants = [("main", baseline), ("research", ROOT)]
        if previous is not None:
            variants.insert(1, ("previous", previous))
        samples = {label: [] for label, _ in variants}
        for trial in range(3):
            offset = trial % len(variants)
            pair = variants[offset:] + variants[:offset]
            for label, checkout in pair:
                env = {name: value for name, value in os.environ.items()
                       if not name.startswith("OCOTILLO_") and name != "PYTHONPATH"}
                env["PYTHONPATH"] = str(checkout)
                env["PYTHONDONTWRITEBYTECODE"] = "1"
                command = [sys.executable, str(Path(__file__).resolve()), "--worker",
                           str(checkout), str(root / f"cache-{trial}-{label}")]
                process = subprocess.run(command, cwd=root, env=env, text=True,
                                         capture_output=True, timeout=180, check=True)
                samples[label].append(json.loads(process.stdout))
                print(f"Measured {label}, trial {trial+1}", flush=True)

        def median(label, path):
            values = []
            for result in samples[label]:
                for key in path:
                    result = result[key]
                values.append(result)
            return statistics.median(values)

        def compare(path, reference="main"):
            base = median(reference, path)
            branch = median("research", path)
            return {"reference_ms": round(base, 3), "research_ms": round(branch, 3),
                    "change_percent": round(100 * (branch / base - 1), 2)}

        def same_python(path):
            hashes = set()
            for variants in samples.values():
                for result in variants:
                    for key in path:
                        result = result[key]
                    hashes.add(result["python_sha256"])
            return len(hashes) == 1

        report = {
            "python": platform.python_version(),
            "machine": platform.machine(),
            "cold_base": compare(["cold_base_ms"]),
            "macro_compile": compare(["macros", "compile_ms"]),
            "macro_output_identical": same_python(["macros"]),
            "workloads": {name: {
                "compile": compare(["workloads", name, "compile_ms"]),
                "runtime": compare(["workloads", name, "runtime_ms"]),
                "python_identical": same_python(["workloads", name]),
            } for name in NAMES},
        }
        report["all_workload_outputs_identical"] = all(
            item["python_identical"] for item in report["workloads"].values()
        )
        report["median_runtime_change_percent"] = round(statistics.median(
            item["runtime"]["change_percent"] for item in report["workloads"].values()), 2)
        report["median_compile_change_percent"] = round(statistics.median(
            item["compile"]["change_percent"] for item in report["workloads"].values()), 2)
        if previous is not None:
            report["previous_lsp_comparison"] = {
                "macro_compile": compare(["macros", "compile_ms"], "previous"),
                "cold_base": compare(["cold_base_ms"], "previous"),
                "median_compile_change_percent": round(statistics.median(
                    compare(["workloads", name, "compile_ms"], "previous")["change_percent"]
                    for name in NAMES), 2),
            }
        print("PERFORMANCE " + json.dumps(report, sort_keys=True), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", nargs=2, type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--previous", type=Path)
    args = parser.parse_args()
    if args.worker:
        worker(*args.worker)
    elif args.baseline:
        parent(args.baseline.resolve(), args.previous.resolve() if args.previous else None)
    else:
        parser.error("--baseline is required")
