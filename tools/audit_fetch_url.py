"""Compare URL backend candidates against immutable WPT data.

Run only as an audit; mismatches are reported rather than treated as CI passes
for a conforming implementation. The UTS46 substitution is an experiment in
this process only, not a production monkeypatch or a proposed runtime dependency.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import nullcontext
from importlib.metadata import distribution, version
import json
from pathlib import Path
import sys
from unittest.mock import patch
from urllib.request import urlopen
from zipfile import ZipFile, ZIP_DEFLATED

WPT_REV = "db49fbe837e09ba20962e232f6cd5c5085e5cde3"
FIXTURES = ("urltestdata.json", "toascii.json", "IdnaTestV2.json")
FIELDS = ("href", "origin", "protocol", "username", "password", "host",
          "hostname", "port", "pathname", "search", "hash")


def download(directory):
    directory.mkdir(parents=True, exist_ok=True)
    for name in FIXTURES:
        url = f"https://raw.githubusercontent.com/web-platform-tests/wpt/{WPT_REV}/url/resources/{name}"
        with urlopen(url, timeout=60) as response:
            data = response.read()
        cases = json.loads(data)
        if not isinstance(cases, list) or not any(isinstance(c, dict) for c in cases):
            raise ValueError(f"invalid WPT fixture: {name}")
        (directory / name).write_bytes(data)


def cases(directory, name):
    return (c for c in json.loads((directory / name).read_bytes()) if isinstance(c, dict))


def check_url(factory, case):
    try:
        base = case.get("base")
        url = factory(case["input"]) if base is None else factory(case["input"], base)
    except (ValueError, TypeError) as exc:
        return None if case.get("failure") is True else f"rejected: {exc!r}"
    if case.get("failure") is True:
        return f"accepted: {url.href!r}"
    for field in FIELDS:
        if field in case:
            actual = getattr(url, field)
            if actual != case[field]:
                return f"{field}: expected {case[field]!r}, got {actual!r}"
    return None


def check_idna(factory, case):
    # Mirror WPT's URL-constructor test, not URL host setters (not exposed by Fetch).
    host = case["input"]
    expected = case["output"]
    url = f"https://{host}/x"
    try:
        actual = factory(url)
    except (ValueError, TypeError) as exc:
        return None if expected is None else f"rejected: {exc!r}"
    if expected is None:
        return f"accepted: {actual.href!r}"
    for field, value in (("host", expected), ("hostname", expected),
                         ("pathname", "/x"), ("href", f"https://{expected}/x")):
        if getattr(actual, field) != value:
            return f"{field}: expected {value!r}, got {getattr(actual, field)!r}"
    return None


def audit(label, factory, directory):
    print(f"\n=== {label} ===", flush=True)
    results = {}
    for name in FIXTURES:
        totals = Counter()
        failures = []
        for index, case in enumerate(cases(directory, name)):
            check = check_url if name == "urltestdata.json" else check_idna
            try:
                detail = check(factory, case)
            except Exception as exc:
                detail = f"unexpected exception: {type(exc).__name__}: {exc}"
            group = "all"
            status = "pass" if detail is None else "fail"
            totals[group, status] += 1
            if name == "urltestdata.json":
                # This is a separately reported subset, not a filter of the complete suite.
                if case.get("protocol") in ("http:", "https:") or (
                    case.get("failure") and any(
                        isinstance(s, str) and s.lstrip().lower().startswith(("http:", "https:"))
                        for s in (case.get("input"), case.get("base"))
                    )
                ):
                    totals["http", status] += 1
            if detail is not None:
                failures.append({"case": index, "input": case["input"],
                                 "base": case.get("base"), "detail": detail})
        summary = {group: {s: totals[group, s] for s in ("pass", "fail")}
                   for group in ("all", "http") if any(totals[group, s] for s in ("pass", "fail"))}
        results[name] = {"summary": summary, "failures": failures}
        print(name, json.dumps(summary, sort_keys=True), flush=True)
        for failure in failures[:15]:
            print(json.dumps(failure, ensure_ascii=True))
        if len(failures) > 15:
            print(f"... {len(failures) - 15} further failures in JSON report")
    return results


def run(directory, *, include_ada=True):
    import pywhatwgurl
    from uts46 import Uts46Error
    from uts46.whatwg import domain_to_ascii

    print("Python:", sys.version, "platform:", sys.platform, "WPT:", WPT_REV)
    packages = ["pywhatwgurl", "idna", "uts46"]
    if include_ada:
        packages.append("ada-url")
    for package in packages:
        print(package, version(package))

    def alternative(domain, be_strict=False):
        try:
            return domain_to_ascii(domain, be_strict=be_strict)
        except Uts46Error:
            return None

    candidates = [("pywhatwgurl", pywhatwgurl.URL, nullcontext()),
                  ("pywhatwgurl + experimental uts46", pywhatwgurl.URL,
                   patch("pywhatwgurl.host.domain_to_ascii", alternative))]
    if include_ada:
        from ada_url import URL
        candidates.append(("ada-url", URL, nullcontext()))
    report = {}
    for label, factory, context in candidates:
        with context:
            report[label] = audit(label, factory, directory)
    return report


def bundle(directory, destination):
    # Match the existing web/build.py packaging strategy for pure Python packages.
    with ZipFile(destination, "w", ZIP_DEFLATED) as archive:
        archive.write(Path(__file__), "audit_fetch_url.py")
        for name in FIXTURES:
            archive.write(directory / name, f"fixtures/{name}")
        for name in ("pywhatwgurl", "idna", "uts46"):
            package = distribution(name)
            for entry in package.files or ():
                if ".." not in entry.parts and "__pycache__" not in entry.parts:
                    archive.write(package.locate_file(entry), str(entry))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, default=Path(".fetch-url-audit"))
    parser.add_argument("--report", type=Path, default=Path("fetch-url-audit.json"))
    parser.add_argument("--bundle", type=Path)
    args = parser.parse_args()
    download(args.fixtures)
    report = run(args.fixtures)
    args.report.write_text(json.dumps(report, ensure_ascii=True, indent=2) + "\n")
    if args.bundle:
        bundle(args.fixtures, args.bundle)


if __name__ == "__main__":
    main()
