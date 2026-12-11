"""Read API descriptions from the pinned Scheme standards snapshots."""

import hashlib
import json
import re
from html.parser import HTMLParser
from pathlib import Path

SOURCES = Path(__file__).with_name("doc_sources")
REPORT = "https://standards.scheme.org/corrected-r7rs/"
SMALL = frozenset(
    "base case-lambda char complex cxr eval file inexact lazy load "
    "process-context r5rs read repl time write".split()
)
LARGE = {
    "box": 111, "comparator": 128, "list": 1, "list-queue": 117,
    "sort": 132, "vector": 133, "bitwise": 151, "division": 141,
    "generator": 158,
}


def verify_sources():
    manifest = json.loads((SOURCES / "sources.json").read_text(encoding="utf-8"))
    for item in manifest["sources"]:
        data = (SOURCES / item["file"]).read_bytes()
        digest = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
        if digest != item["git_blob"]:
            raise ValueError(f"Documentation source hash mismatch: {item['file']}")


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


def r7rs_entries():
    result = {}
    for file in ("procs.tex", "expr.tex", "prog.tex"):
        text = (SOURCES / "r7rs" / file).read_text(encoding="utf-8")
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


class Text(HTMLParser):
    BLOCKS = {"p", "br", "li", "tr", "div", "pre"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def handle_starttag(self, tag, attrs):
        if tag in self.BLOCKS:
            self.parts.append("\n\n")
        elif tag in {"td", "th"}:
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in self.BLOCKS:
            self.parts.append("\n\n")


def html_text(value):
    parser = Text()
    parser.feed(value)
    parser.close()
    return "\n\n".join(
        " ".join(part.split()) for part in re.split(r"\n\s*\n", "".join(parser.parts))
        if part.strip()
    )


def inline_html(value):
    return " ".join(html_text(value).split())


def examples(value):
    result = []
    for match in re.finditer(r"<pre(?:\s[^>]*)?>(.*?)</pre>", value, re.S | re.I):
        parser = Text()
        parser.feed(match[1])
        parser.close()
        result.append("".join(parser.parts).strip("\n"))
    return result


def srfi_entry(signature, body):
    prose = re.sub(r"<pre(?:\s[^>]*)?>.*?</pre>", "", body, flags=re.S | re.I)
    return {
        "signatures": [signature], "description": html_text(prose),
        "examples": examples(body),
    }


def generator_entries(html):
    result = {}
    pending = []
    for match in re.finditer(r"<(dt|dd)(?:\s[^>]*)?>(.*?)</\1>", html, re.S | re.I):
        tag, body = match.groups()
        if tag.lower() == "dt":
            if code := re.search(r"<code>(.*?)</code>", body, re.S | re.I):
                pending.append((inline_html(code[1]), "(" + inline_html(body) + ")"))
        else:
            for name, signature in pending:
                result[name] = srfi_entry(signature, body)
            pending = []
    return result


def logging_entries(html):
    api = html.split('<h3 id="api">', 1)[1].split('<h3 id="keys">', 1)[0]
    result = {}
    heads = list(re.finditer(r"<b>(Procedure|Parameter):</b>\s*<code>(.*?)</code>", api, re.S))
    for i, match in enumerate(heads):
        signature = inline_html(match[2])
        name = signature.lstrip("(").split()[0].rstrip(")")
        end = heads[i + 1].start() if i + 1 < len(heads) else len(api)
        body = api[match.end():end]
        body = re.sub(r"<table\b.*?</table>", "", body, flags=re.S | re.I)
        result[name] = srfi_entry(signature, body)
    for row in re.finditer(r"<tr>\s*<td>([A-Z]+)</td>\s*<td>(\d+)</td>\s*<td>(.*?)</td>", api, re.S):
        result[row[1]] = {
            "signatures": [row[1]],
            "description": f"{row[1]} = {row[2]}. " + inline_html(row[3]),
        }
    return result


def srfi_text(number):
    return (SOURCES / f"srfi-{number}.html").read_text(encoding="utf-8")


def load_specs():
    return {
        "r7rs": r7rs_entries(),
        158: generator_entries(srfi_text(158)),
        215: logging_entries(srfi_text(215)),
    }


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


def credits():
    report = (SOURCES / "r7rs" / "intro.tex").read_text(encoding="utf-8")
    permission = re.search(r"We intend this report.*?as\s+necessary\.", report, re.S)
    if not permission:
        raise ValueError("Missing R7RS permission notice")
    result = [
        ("R7RS", "Alex Shinn, John Cowan and Arthur A. Gleckler (editors).\n\n"
         + permission[0]),
    ]
    for number in (158, 215):
        html = srfi_text(number)
        start = re.search(r"<h[12][^>]*>\s*Copyright\s*</h[12]>", html, re.I)
        if not start:
            raise ValueError(f"Missing SRFI {number} copyright notice")
        result.append((f"SRFI {number}", html_text(html[start.end():].split("<hr", 1)[0])))
    result.append(("Chibi Scribble", (SOURCES / "chibi" / "COPYING").read_text(encoding="utf-8")))
    return result
