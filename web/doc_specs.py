"""Read API descriptions from the pinned Scheme standards snapshots."""

import hashlib
import json
import re
from pathlib import Path
from zipfile import ZipFile

SOURCES = Path(__file__).with_name("doc_sources")
REPORT_ARCHIVE = SOURCES / "r7rs.zip"
REPORT = "https://standards.scheme.org/corrected-r7rs/"
SMALL = frozenset(
    "base case-lambda char complex cxr eval file inexact lazy load "
    "process-context r5rs read repl time write".split()
)
LARGE = {
    "box": 111, "comparator": 128, "list": 1, "list-queue": 117,
    "sort": 132, "vector": 133, "bitwise": 151, "division": 141,
    "generator": 158, "charset": 14, "text": 135,
}


def git_blob_hash(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()


def verify_sources():
    manifest = json.loads((SOURCES / "sources.json").read_text(encoding="utf-8"))
    expected = {item["file"] for item in manifest["sources"] if item["file"].startswith("r7rs/")}
    with ZipFile(REPORT_ARCHIVE) as archive:
        if sorted(archive.namelist()) != sorted(expected):
            raise ValueError("R7RS archive entries differ from the pinned source manifest")
        for item in manifest["sources"]:
            name = item["file"]
            data = archive.read(name) if name in expected else (SOURCES / name).read_bytes()
            if git_blob_hash(data) != item["git_blob"]:
                raise ValueError(f"Documentation source hash mismatch: {name}")


def report_text(name, archive=REPORT_ARCHIVE):
    # Read the pinned bytes directly; no extraction directory or network access.
    with ZipFile(archive) as report:
        return report.read("r7rs/" + name).decode("utf-8")


def braced(text, start):
    while start < len(text) and text[start].isspace():
        start += 1
    if text[start] != "{":
        raise ValueError(f"Expected TeX group at {start}")
    depth = 1
    index = start + 1
    while index < len(text):
        char = text[index]
        if char == "\\" and index + 1 < len(text) and text[index + 1] in "{}%":
            index += 2
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start + 1:index], index + 1
        index += 1
    raise ValueError("Unclosed TeX group")


def tex_text(text):
    """Render common inline commands; omit unfamiliar TeX rather than guess."""
    text = re.sub(r"(?<!\\)%[^\n]*", "", text)
    text = re.sub(
        r"\\(vari|varii|variii|hyperi|hyperii|hyperiii)\{([^{}]+)\}",
        lambda m: m[2] + str({"vari": 1, "varii": 2, "variii": 3,
                             "hyperi": 1, "hyperii": 2, "hyperiii": 3}[m[1]]),
        text,
    )
    text = re.sub(r"\\(?:var|hyper|ide|texttt|emph)\{([^{}]+)\}", r"\1", text)
    text = re.sub(r"\{\\(?:cf|it|em|tt)\s+([^{}]+)\}", r"\1", text)
    text = re.sub(r"\\(?:mainindex|index|mainschindex|schindex)\{[^{}]*\}", "", text)
    for before, after in (
        (r"\dotsfoo", "..."), (r"\schtrue", "#t"), (r"\schfalse", "#f"),
        (r"\sharpsign", "#"), (r"\#", "#"), (r"\%", "%"),
        (r"\ ", " "), ("{}", ""), ("~", " "),
        (chr(96) * 2, '"'), ("''", '"'),
    ):
        text = text.replace(before, after)
    if any(ch in text for ch in "\\{}$"):
        return None
    return " ".join(text.split())


def r7rs_entries(archive=REPORT_ARCHIVE):
    result = {}
    for file in ("procs.tex", "expr.tex", "prog.tex"):
        text = report_text(file, archive)
        for match in re.finditer(r"\\begin\{entry\}", text):
            header, after = braced(text, match.end())
            end = text.index(r"\end{entry}", after)
            paragraph = re.split(r"\n\s*\n", text[after:end].strip(), maxsplit=1)[0]
            description = tex_text(paragraph)
            for proto in re.finditer(r"\\(proto|rproto|vproto)\b", header):
                name, cursor = braced(header, proto.end())
                if proto[1] == "vproto":
                    signature = name
                else:
                    args, _ = braced(header, cursor)
                    rendered = tex_text(args)
                    signature = None if rendered is None else f"({name}{' ' + rendered if rendered else ''})"
                entry = result.setdefault(name, {"signatures": [], "description": description})
                if signature and signature not in entry["signatures"]:
                    entry["signatures"].append(signature)
                if not entry["description"]:
                    entry["description"] = description
    return result


def load_specs():
    return {"r7rs": r7rs_entries()}


def standard(library):
    if library[0] == "srfi":
        return library[1], f"https://srfi.schemers.org/srfi-{library[1]}/"
    if library[0] != "scheme":
        return None, None
    name = library[1]
    if len(library) == 2 and name in SMALL:
        return "r7rs", REPORT
    if name == "vector" and len(library) > 2:
        return 160, "https://srfi.schemers.org/srfi-160/"
    if name == "bytevector":
        return None, "https://www.r6rs.org/"
    if name in LARGE:
        number = LARGE[name]
        return number, f"https://srfi.schemers.org/srfi-{number}/"
    return None, None


def report_permission(archive=REPORT_ARCHIVE):
    report = report_text("intro.tex", archive)
    permission = re.search(r"We intend this report.*?as\s+necessary\.", report, re.S)
    if not permission:
        raise ValueError("Missing R7RS permission notice")
    return permission[0]


def credits():
    result = [
        ("R7RS", "Alex Shinn, John Cowan and Arthur A. Gleckler (editors).\n\n"
         + report_permission()),
    ]
    result.append(("Chibi Scribble", (SOURCES / "chibi" / "COPYING").read_text(encoding="utf-8")))
    return result
