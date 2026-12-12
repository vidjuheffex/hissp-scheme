"""Generate a searchable Scheme reference and publish it with MkDocs."""

import argparse
from collections import Counter
import html
import json
import os
from pathlib import Path
import re
from shutil import copyfile, copytree, ignore_patterns
import subprocess
import tempfile

import ocotillo
from ocotillo import libraries
from ocotillo.lang.syntax import list_items, source
from ocotillo.runtime.ports import open_input_string
from ocotillo.runtime.pairs import Pair
from ocotillo.runtime.symbols import Symbol
from ocotillo.runtime.text import string_q

from web.doc_inventory import extract
from web.doc_specs import SOURCES, SMALL, credits, load_specs, standard, verify_sources

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
REPO = "https://github.com/vidjuheffex/ocotillo"
REVISION = os.environ.get("GITHUB_SHA", "main")
BLOB = f"{REPO}/blob/{REVISION}/"
MKDOCS = "mkdocs==1.6.1"


def code(text):
    # HTML inline code preserves punctuation in Scheme identifier spellings.
    return "<code>" + html.escape(str(text)) + "</code>"


def prose(text):
    return re.sub(r"([\\*_{}\[\]()#!|~" + chr(96) + r"])", r"\\\1", html.escape(text, quote=False))


def block(text):
    fence = "~" * max(3, max((len(x) + 1 for x in re.findall(r"~+", text)), default=3))
    return f"\n\n{fence}scheme\n{text.strip()}\n{fence}\n\n"


def scribble_parser():
    return libraries.load(("chibi", "scribble")).__scheme_exports__["scribble-parse"]


def render_scribble(markup, parse):
    """Render a small Chibi command vocabulary using its upstream parser.

    Unlike chibi-doc, this renderer does not evaluate documentation code.
    """
    def render(value):
        if string_q(value):
            return prose(str(value))
        if isinstance(value, Pair):
            tag, *args = list_items(value)
            if not isinstance(tag, Symbol):
                raise ValueError("Expected a Scribble command")
            name = tag.name
            if name in {"var", "code"}:
                return code("".join(str(arg) if string_q(arg) else source(arg) for arg in args))
            if name in {"bold", "italic", "emph"}:
                element = "strong" if name == "bold" else "em"
                return f"<{element}>" + "".join(map(render, args)) + f"</{element}>"
            if name == "hyperlink" and len(args) >= 2 and string_q(args[0]):
                url = str(args[0])
                if not url.startswith(("https://", "http://")):
                    raise ValueError("Scribble hyperlink must use HTTP(S)")
                return f'<a href="{html.escape(url, quote=True)}">' + "".join(map(render, args[1:])) + "</a>"
            if name in {"example", "codeblock"}:
                return block("".join(str(arg) if string_q(arg) else source(arg) + "\n" for arg in args))
            raise ValueError(f"Unsupported Scribble command: {name}")
        raise ValueError(f"Unsupported Scribble node: {value!r}")

    return "".join(render(node) for node in list_items(parse(open_input_string(markup))))


def library_name(parts):
    return "(" + " ".join(map(str, parts)) + ")"


def formals(name, arguments):
    if arguments == "()":
        return f"({name})"
    if arguments.startswith("(") and arguments.endswith(")"):
        return f"({name} {arguments[1:-1]})"
    return f"({name} . {arguments})"


def heading_id(name, kind):
    return "binding-" + kind + "-" + name.encode().hex()


def reference_module(library):
    parts = library["library"]
    return f"srfi{parts[1]}" if parts[0] == "srfi" else library["module"]


def read_guides():
    """Optional long-form tutorials, not per-binding implementation metadata."""
    guides = {}
    for path in (ROOT / "docs" / "library-guides").glob("*.md"):
        text = path.read_text(encoding="utf-8")
        guides[path.stem] = text.partition("\n")[2].strip()
    return guides


def render_exports(library, specs, parse, coverage, *, heading, namespace=""):
    parts = library["library"]
    module = library["module"]
    spec_key, url = standard(parts)
    external = url is not None and spec_key != "r7rs"
    lines = []
    for row in library["exports"]:
        name = row["name"]
        identifier = namespace + heading_id(name, row["kind"])
        lines.extend([f"{heading} {code(name)} {{#{identifier}}}", "",
                      f"**{row['kind'].capitalize()}**", ""])
        record = specs.get(spec_key, {}).get(name, {})
        signatures = record.get("signatures", [])
        if not signatures:
            signatures = [formals(name, args) for args in row.get("scheme_formals", [])]
        if not signatures:
            signatures = row.get("syntax_patterns", [])
        for signature in signatures:
            lines.extend([code(signature), ""])
        if not signatures and row.get("python_signature"):
            lines.extend(["Python implementation signature: "
                          + code(row["python_signature"]), ""])
        inherited = record.get("description")
        local = row.get("scribble")
        docstring = row.get("docstring")
        if inherited:
            lines.extend(["**Upstream specification excerpt**", "", prose(inherited), ""])
        if local:
            lines.extend(["**Ocotillo documentation**", "", render_scribble(local, parse), ""])
        elif docstring:
            lines.extend(["**Implementation docstring**", "", prose(docstring), ""])
        if not (inherited or local or docstring) and not external:
            coverage["missing_description"] += 1
        coverage["exports"] += 1
        coverage["standard_description"] += bool(inherited)
        coverage["local_description"] += bool(local or docstring)
        coverage["external_reference"] += external
        if row.get("origin_module") and row["origin_module"] != module:
            lines.extend(["Binding origin: " + code(row["origin_module"]) + " / "
                          + code(row["origin_name"]), ""])
        if row.get("source"):
            lines.extend([f"[Definition]({BLOB}{row['source']}#L{row['line']})", ""])
    return lines


def render_reference(libraries_in_page, specs, parse, coverage, guides, srfi_pages):
    first = libraries_in_page[0]
    parts = first["library"]
    module = reference_module(first)
    multi = len(libraries_in_page) > 1
    label = f"SRFI {parts[1]}" if multi else library_name(parts)
    spec_key, url = standard(parts)
    lines = [f"# {label if multi else code(label)}", ""]
    if not multi:
        lines.extend([block(f"(import {label})"),
                      f"[Library source]({BLOB}{first['source']})", ""])
    if url:
        lines.extend([f"[Official specification]({url})", ""])
    if multi:
        lines.extend(["## Libraries", ""])
        for lib in libraries_in_page:
            lines.append(f"- [{library_name(lib['library'])}](#{lib['module']})")
        lines.append("")
    if not multi and first.get("scribble"):
        lines.extend(["## Implementation notes", "", render_scribble(first["scribble"], parse), ""])
    if module in guides:
        lines.extend(["## Guide", "", guides[module], ""])
    if parts[0] != "srfi" and spec_key in srfi_pages:
        lines.extend([f"[SRFI {spec_key} implementation notes](srfi{spec_key}.md)", ""])
    if not multi:
        lines.extend(["## Exported identifiers", ""])
        lines.extend(render_exports(first, specs, parse, coverage, heading="###"))
    else:
        for lib in libraries_in_page:
            name = library_name(lib["library"])
            lines.extend([f"## {code(name)} {{#{lib['module']}}}", "",
                          block(f"(import {name})"),
                          f"[Library source]({BLOB}{lib['source']})", ""])
            if lib.get("scribble"):
                lines.extend([render_scribble(lib["scribble"], parse), ""])
            lines.extend(render_exports(
                lib, specs, parse, coverage, heading="###", namespace=lib["module"] + "-"
            ))
    return "\n".join(lines)


def guide_links(text):
    # In tracked Markdown, reference links work on GitHub too. In the
    # generated manual resolve the same links against the current build.
    prefix = "https://vidjuheffex.github.io/ocotillo/docs/reference/"
    text = re.sub(
        r"\]\(" + re.escape(prefix) + r"([a-z0-9_]*)/?\)",
        lambda m: "](reference/" + (m[1] or "index") + ".md)", text,
    )
    return re.sub(r"\]\(\.\./([^)\s]+)\)", lambda m: "](" + BLOB + m[1] + ")", text)


def group(library):
    if library[0] == "srfi":
        return "SRFIs"
    if library[0] == "scheme":
        if len(library) == 2 and library[1] in SMALL:
            return "R7RS-small"
        if library[1] != "python":
            return "R7RS-large"
    return "Ocotillo extensions"


def prepare(directory):
    verify_sources()
    specs = load_specs()
    guides = read_guides()
    directory.mkdir(parents=True, exist_ok=True)
    copytree(ROOT / "docs", directory, dirs_exist_ok=True, ignore=ignore_patterns("library-guides"))
    for guide in directory.glob("*.md"):
        guide.write_text(guide_links(guide.read_text(encoding="utf-8")), encoding="utf-8")
    reference = directory / "reference"
    reference.mkdir(exist_ok=True)
    coverage = Counter()
    pages = {key: [] for key in ("R7RS-small", "R7RS-large", "SRFIs", "Ocotillo extensions")}
    # Import only the trusted bundled libraries and the pinned Scribble parser.
    # Keep the documentation compiler cache independent of the browser build.
    with tempfile.TemporaryDirectory(prefix="ocotillo-docs-") as cache:
        libraries.configure(library_path=[SOURCES], package_path=[], build_dir=Path(cache),
                            prebuilt=None)
        inventory = extract()
        parse = scribble_parser()
        by_page = {}
        for library in inventory:
            by_page.setdefault(reference_module(library), []).append(library)
        srfi_pages = {lib["library"][1] for lib in inventory if lib["library"][0] == "srfi"}
        for module, members in by_page.items():
            first = members[0]
            parts = first["library"]
            label = f"SRFI {parts[1]}" if len(members) > 1 else library_name(parts)
            filename = module + ".md"
            (reference / filename).write_text(
                render_reference(members, specs, parse, coverage, guides, srfi_pages),
                encoding="utf-8",
            )
            pages[group(parts)].append({label: "reference/" + filename})
        # SRFI identifiers are numbers, not lexicographically sorted strings.
        pages["SRFIs"].sort(key=lambda page: int(next(iter(page.values())).removeprefix("reference/srfi").removesuffix(".md")))
    (reference / "index.md").write_text(
        "# Library reference\n\n"
        "Browse the bundled libraries, implementation notes and exported identifiers. "
        "Browser-only helpers are described in the [REPL guide](../repl.md).\n\n"
        + "\n\n".join(f"## {title}\n\n" + "\n".join(
            f"- [{label}]({path.removeprefix('reference/')})"
            for page in entries for label, path in page.items()
        ) for title, entries in pages.items()) + "\n",
        encoding="utf-8",
    )
    (directory / "index.md").write_text(
        f"# Ocotillo {ocotillo.__version__}\n\n"
        "R7RS Scheme that compiles to Python.\n\n"
        "[Browse API Reference](reference/index.md)\n\n"
        "Start with the [REPL guide](repl.md), "
        "[Python interoperability](python.md), [editor support](lsp.md), or [libraries](libraries.md). "
        "See [R7RS status](r7rs.md) for known limitations.\n\n"
        "R7RS-small excerpts come from the pinned report. SRFI pages include local implementation notes and links to their official specifications. See "
        "[credits](credits.md) and [documentation coverage](coverage.md).\n",
        encoding="utf-8",
    )
    (directory / "coverage.md").write_text(
        "# Documentation coverage\n\n"
        + f"- Bundled public libraries: {len(inventory)}\n"
        + f"- Public export entries: {coverage['exports']}\n"
        + f"- With an upstream description excerpt: {coverage['standard_description']}\n"
        + f"- With a local annotation or docstring: {coverage['local_description']}\n"
        + f"- With an external specification reference: {coverage['external_reference']}\n"
        + f"- Without a description or external specification reference: {coverage['missing_description']}\n\n"
        "Aliases count once per exporting library. The description categories can "
        "overlap. SRFI semantics are intentionally documented upstream, so external "
        "specification references count as references, not missing descriptions. "
        "R7RS-small excerpts are best-effort extracts from the report.\n",
        encoding="utf-8",
    )
    (directory / "credits.md").write_text(
        "# Documentation sources and notices\n\n"
        + "\n\n".join(f"## {title}\n\n{prose(notice)}" for title, notice in credits())
        + f"\n\n[Pinned source manifest]({BLOB}web/doc_sources/sources.json)\n",
        encoding="utf-8",
    )
    # Export the machine-readable inventory too. This is an internal schema,
    # not yet a stable Scheme Index-compatible format.
    (directory / "inventory.json").write_text(
        json.dumps({"ocotillo": ocotillo.__version__, "libraries": inventory},
                   indent=2, ensure_ascii=False) + "\n", encoding="utf-8",
    )
    # A normal MkDocs page guarantees a project-relative search URL.
    (directory / "search.md").write_text(
        "---\ntemplate: search.html\nsearch:\n  exclude: true\n---\n\n# Search documentation\n",
        encoding="utf-8",
    )
    config = {
        "site_name": "Ocotillo",
        "site_url": "https://vidjuheffex.github.io/ocotillo/docs/",
        "repo_url": REPO,
        "theme": {"name": None, "custom_dir": str(WEB / "doc_theme")},
        "plugins": [{"search": {"min_search_length": 1}}],
        "markdown_extensions": ["fenced_code", "attr_list", "tables"],
        "nav": [
            {"Home": "index.md"}, {"Search": "search.md"}, {"REPL": "repl.md"},
            {"Editor support": "lsp.md"}, {"Python interop": "python.md"},
            {"Using libraries": "libraries.md"}, {"Fetch": "fetch.md"}, {"R7RS status": "r7rs.md"},
            {"API reference": [{"Library index": "reference/index.md"},
                               *[{title: entries} for title, entries in pages.items() if entries]]},
            {"Internals": "internals.md"}, {"Benchmarks": "benchmarks.md"},
            {"Development": "development.md"}, {"Coverage": "coverage.md"},
            {"Credits": "credits.md"},
        ],
    }
    print(f"Documentation: {len(inventory)} libraries; {dict(coverage)}")
    return config


def copy_assets(directory):
    """Use exactly the same branding assets as the browser REPL."""
    assets = directory / "assets"
    assets.mkdir(exist_ok=True)
    for name in ("style.css", "logo.png", "favicon.png"):
        copyfile(WEB / name, assets / name)
    font = WEB / "node_modules" / "@fontsource-variable" / "lexend-deca"
    copyfile(font / "files" / "lexend-deca-latin-wght-normal.woff2", assets / "lexend-deca.woff2")
    copyfile(font / "LICENSE", assets / "lexend-deca-LICENSE.txt")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("destination", type=Path)
    cli.add_argument("--markdown-only", action="store_true",
                     help="Generate Markdown without MkDocs or npm assets")
    args = cli.parse_args()
    destination = args.destination.resolve()
    if args.markdown_only:
        prepare(destination)
        return
    with tempfile.TemporaryDirectory(prefix="ocotillo-manual-") as tmp:
        root = Path(tmp)
        config = prepare(root / "docs")
        copy_assets(root / "docs")
        config.update({"docs_dir": str(root / "docs"), "site_dir": str(destination)})
        # JSON is valid YAML. Keep the renderer outside the runtime environment.
        config_path = root / "mkdocs.yml"
        config_path.write_text(json.dumps(config), encoding="utf-8")
        subprocess.run(
            ["uvx", "--from", MKDOCS, "mkdocs", "build", "--config-file", str(config_path)],
            check=True,
        )


if __name__ == "__main__":
    main()
