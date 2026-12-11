"""Recreate or explicitly update the offline R7RS documentation snapshot."""

import argparse
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from web.doc_specs import (
    REPORT_ARCHIVE,
    SOURCES,
    git_blob_hash,
    r7rs_entries,
    report_permission,
)


def refresh(revision=None):
    manifest_path = SOURCES / "sources.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    report = [item for item in manifest["sources"] if item["file"].startswith("r7rs/")]
    if not report:
        raise ValueError("No report sources in the manifest")
    if revision is not None and not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("Pass a full 40-character upstream commit hash")
    previous = r7rs_entries() if REPORT_ARCHIVE.exists() else None
    previous_permission = report_permission() if REPORT_ARCHIVE.exists() else None
    if revision is not None and previous is None:
        raise ValueError("Recreate the pinned archive before updating its revision")

    with TemporaryDirectory(dir=SOURCES) as directory:
        candidate = Path(directory) / REPORT_ARCHIVE.name
        with ZipFile(candidate, "w") as archive:
            for item in sorted(report, key=lambda item: item["file"]):
                if item["repository"] != "johnwcowan/r7rs-spec":
                    raise ValueError("Unexpected report repository")
                commit = revision or item["revision"]
                if not re.fullmatch(r"[0-9a-f]{40}", commit):
                    raise ValueError("Expected a pinned commit hash")
                url = f"https://raw.githubusercontent.com/{item['repository']}/{commit}/{item['path']}"
                with urlopen(url, timeout=30) as response:
                    data = response.read()
                digest = git_blob_hash(data)
                if commit == item["revision"] and digest != item["git_blob"]:
                    raise ValueError(f"Source hash mismatch: {item['file']}")
                info = ZipInfo(item["file"])
                info.compress_type = ZIP_DEFLATED
                archive.writestr(info, data, compresslevel=9)
                item.update(revision=commit, git_blob=digest)

        entries = r7rs_entries(candidate)
        permission = report_permission(candidate)
        if not entries or "map" not in entries:
            raise ValueError("Report extraction failed")
        if previous is not None:
            missing = sorted(name for name, old in previous.items() if (
                name not in entries
                or old["description"] and not entries[name]["description"]
                or old["signatures"] and not entries[name]["signatures"]
            ))
            if missing:
                raise ValueError("Lost documentation for: " + ", ".join(missing))
            if " ".join(permission.split()) != " ".join(previous_permission.split()):
                raise ValueError("Report permission notice changed; review it before updating")
        next_manifest = Path(directory) / manifest_path.name
        next_manifest.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        candidate.replace(REPORT_ARCHIVE)
        next_manifest.replace(manifest_path)
        print(f"R7RS snapshot: {len(entries)} documented names; {REPORT_ARCHIVE.stat().st_size} bytes")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", help="Explicit new upstream commit; default: rebuild the pinned snapshot")
    args = parser.parse_args()
    refresh(args.revision)


if __name__ == "__main__":
    main()
