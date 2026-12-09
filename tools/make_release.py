from __future__ import annotations

import argparse
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/vidjuheffex/ocotillo"
VERSION_RE = re.compile(r'__version__\s*=\s*"(?P<version>\d+\.\d+\.\d+)"')
HEADING_RE = re.compile(
    r"## \[(?P<version>[^\]]+)\](?: - (?P<date>\d{4}-\d{2}-\d{2}))?\n"
)


class ReleaseError(Exception):
    pass


@dataclass(frozen=True)
class ReleasePlan:
    current_version: str
    new_version: str
    released_body: str
    new_changelog: str
    new_init: str


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Cut a release from CHANGELOG.md and ocotillo.__version__"
    )
    level = parser.add_mutually_exclusive_group(required=True)
    level.add_argument(
        "--patch", action="store_true", help="Release the next patch version"
    )
    level.add_argument(
        "--minor", action="store_true", help="Release the next minor version"
    )
    level.add_argument(
        "--major", action="store_true", help="Release the next major version"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and show changes without editing or git writes",
    )
    parser.add_argument(
        "--no-push", action="store_true", help="Do not push the branch or tag"
    )
    return parser.parse_args()


def repo_paths(root: Path) -> tuple[Path, Path]:
    return root / "CHANGELOG.md", root / "ocotillo" / "__init__.py"


def run_git(*args: str, check: bool = True, root: Path = ROOT) -> str:
    result = subprocess.run(["git", *args], cwd=root, text=True, capture_output=True)
    if check and result.returncode:
        raise ReleaseError(
            result.stderr.strip()
            or result.stdout.strip()
            or f"git {' '.join(args)} failed"
        )
    return result.stdout.strip()


def require_clean_tree(*, root: Path = ROOT) -> None:
    if run_git("status", "--porcelain", root=root):
        raise ReleaseError("git tree is not clean")


def require_main_branch(*, root: Path = ROOT) -> None:
    branch = run_git("branch", "--show-current", root=root)
    if branch != "main":
        raise ReleaseError(f"current branch is {branch!r}, expected 'main'")


def read_current_version(init_text: str) -> str:
    match = VERSION_RE.search(init_text)
    if not match:
        raise ReleaseError("could not find __version__ in ocotillo/__init__.py")
    return match.group("version")


def bump_version(version: str, part: str) -> str:
    major, minor, patch = [int(piece) for piece in version.split(".")]
    if part == "patch":
        return f"{major}.{minor}.{patch + 1}"
    if part == "minor":
        return f"{major}.{minor + 1}.0"
    if part == "major":
        return f"{major + 1}.0.0"
    raise AssertionError(part)


def parse_changelog(changelog_text: str) -> tuple[str, str, str]:
    unreleased = re.search(
        r"## \[Unreleased\]\n(?P<body>.*?)(?=\n## \[\d+\.\d+\.\d+\] - )",
        changelog_text,
        re.S,
    )
    if not unreleased:
        raise ReleaseError(
            "could not find Unreleased section followed by a released version"
        )
    body = unreleased.group("body")
    if body.strip() == "":
        raise ReleaseError("CHANGELOG.md has an empty Unreleased section")

    released = re.findall(
        r"^## \[(\d+\.\d+\.\d+)\] - (\d{4}-\d{2}-\d{2})$", changelog_text, re.M
    )
    if not released:
        raise ReleaseError("CHANGELOG.md has no released version sections")
    latest_version = released[0][0]
    return latest_version, body, unreleased.group(0)


def update_changelog(changelog_text: str, new_version: str) -> tuple[str, str]:
    latest_version, body, unreleased_block = parse_changelog(changelog_text)
    released_section = (
        f"## [Unreleased]\n\n## [{new_version}] - {date.today().isoformat()}\n{body}"
    )
    updated = changelog_text.replace(unreleased_block, released_section, 1)

    compare_block = (
        f"[Unreleased]: {REPO}/compare/v{new_version}...HEAD\n"
        f"[{new_version}]: {REPO}/compare/v{latest_version}...v{new_version}\n"
    )
    updated = re.sub(
        r"^\[Unreleased\]: .*\n",
        compare_block,
        updated,
        count=1,
        flags=re.M,
    )
    return updated, body


def build_plan(part: str, *, root: Path = ROOT) -> ReleasePlan:
    changelog_path, init_path = repo_paths(root)
    init_text = init_path.read_text()
    changelog_text = changelog_path.read_text()
    current_version = read_current_version(init_text)
    latest_version, _, _ = parse_changelog(changelog_text)
    if current_version != latest_version:
        raise ReleaseError(
            f"ocotillo/__init__.py version {current_version} does not match latest changelog version {latest_version}"
        )
    new_version = bump_version(current_version, part)
    if run_git("rev-parse", "-q", "--verify", f"refs/tags/v{new_version}", check=False, root=root):
        raise ReleaseError(f"tag v{new_version} already exists")
    new_changelog, released_body = update_changelog(changelog_text, new_version)
    new_init = VERSION_RE.sub(f'__version__ = "{new_version}"', init_text, count=1)
    return ReleasePlan(
        current_version=current_version,
        new_version=new_version,
        released_body=released_body,
        new_changelog=new_changelog,
        new_init=new_init,
    )


def write_plan(plan: ReleasePlan, *, root: Path = ROOT) -> None:
    changelog_path, init_path = repo_paths(root)
    init_path.write_text(plan.new_init)
    changelog_path.write_text(plan.new_changelog)


def commit_tag_and_push(plan: ReleasePlan, *, no_push: bool, root: Path = ROOT) -> None:
    changelog_path, init_path = repo_paths(root)
    run_git("add", str(init_path), str(changelog_path), root=root)
    run_git("commit", "-m", plan.new_version, root=root)
    run_git("tag", f"v{plan.new_version}", root=root)
    if not no_push:
        run_git("push", "origin", "main", root=root)
        run_git("push", "origin", f"v{plan.new_version}", root=root)


def selected_part(args: argparse.Namespace) -> str:
    return "patch" if args.patch else "minor" if args.minor else "major"


def main() -> int:
    args = parse_args()
    root = Path.cwd()
    try:
        require_clean_tree(root=root)
        require_main_branch(root=root)
        plan = build_plan(selected_part(args), root=root)
        print(f"Releasing {plan.current_version} -> {plan.new_version}")
        if args.dry_run:
            print("Dry run: no files changed, no git commit/tag/push performed")
            return 0
        write_plan(plan, root=root)
        commit_tag_and_push(plan, no_push=args.no_push, root=root)
        print(f"Released v{plan.new_version}")
        if args.no_push:
            print("Skipped push because --no-push was given")
        return 0
    except ReleaseError as error:
        print(f"release: error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
