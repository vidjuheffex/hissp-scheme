import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import make_release


class ReleaseLogicTests(unittest.TestCase):
    def test_bump_version(self):
        self.assertEqual(make_release.bump_version("0.4.0", "patch"), "0.4.1")
        self.assertEqual(make_release.bump_version("0.4.0", "minor"), "0.5.0")
        self.assertEqual(make_release.bump_version("0.4.0", "major"), "1.0.0")

    def test_update_changelog_promotes_unreleased_body_exactly(self):
        original = (
            "# Changelog\n\n"
            "## [Unreleased]\n"
            "\n"
            "### Added\n\n"
            "- Kept exactly.\n"
            "- Including spacing.\n"
            "\n"
            "## [1.2.3] - 2026-01-02\n\n"
            "### Fixed\n\n"
            "- Earlier.\n\n"
            "[Unreleased]: https://github.com/vidjuheffex/ocotillo/compare/v1.2.3...HEAD\n"
            "[1.2.3]: https://github.com/vidjuheffex/ocotillo/compare/v1.2.2...v1.2.3\n"
        )
        updated, body = make_release.update_changelog(original, "1.2.4")
        self.assertEqual(body, "\n### Added\n\n- Kept exactly.\n- Including spacing.\n")
        self.assertIn(
            "## [Unreleased]\n\n## [1.2.4] - ",
            updated,
        )
        self.assertIn(
            "## [1.2.4] - "
            + make_release.date.today().isoformat()
            + "\n\n### Added\n\n- Kept exactly.\n- Including spacing.\n\n## [1.2.3] - 2026-01-02",
            updated,
        )
        self.assertIn(
            "[Unreleased]: https://github.com/vidjuheffex/ocotillo/compare/v1.2.4...HEAD\n",
            updated,
        )
        self.assertIn(
            "[1.2.4]: https://github.com/vidjuheffex/ocotillo/compare/v1.2.3...v1.2.4\n",
            updated,
        )

    def test_parse_changelog_rejects_empty_unreleased_section(self):
        with self.assertRaisesRegex(make_release.ReleaseError, "empty Unreleased"):
            make_release.parse_changelog(
                "# Changelog\n\n## [Unreleased]\n\n## [1.2.3] - 2026-01-02\n"
            )


class ReleaseCommandTests(unittest.TestCase):
    def test_dry_run_checks_state_and_leaves_files_unchanged(self):
        with TemporaryDirectory() as directory:
            temp = Path(directory)
            repo = temp / "repo"
            root = Path(__file__).parents[1]
            repo.mkdir()
            subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True)
            subprocess.run(
                ["git", "config", "user.name", "Release Test"], cwd=repo, check=True
            )
            subprocess.run(
                ["git", "config", "user.email", "release@example.com"],
                cwd=repo,
                check=True,
            )
            for path in [
                ".github",
                "ocotillo",
                "tests",
                "tools",
                "CHANGELOG.md",
                "pyproject.toml",
            ]:
                source = root / path
                target = repo / path
                if source.is_dir():
                    shutil.copytree(source, target)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(source.read_text())
            subprocess.run(["git", "add", "."], cwd=repo, check=True)
            subprocess.run(
                ["git", "commit", "-m", "Initial import"],
                cwd=repo,
                check=True,
                capture_output=True,
                text=True,
            )
            changelog = repo / "CHANGELOG.md"
            changelog_before = changelog.read_text()
            init_path = repo / "ocotillo" / "__init__.py"
            init_before = init_path.read_text()
            changelog.write_text(
                changelog_before.replace(
                    "## [Unreleased]\n",
                    "## [Unreleased]\n\n### Added\n\n- Dry run release entry.\n",
                    1,
                )
            )
            result = subprocess.run(
                [sys.executable, str(repo / "tools" / "make_release.py"), "--patch", "--dry-run"],
                cwd=repo,
                text=True,
                capture_output=True,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("git tree is not clean", result.stderr)
            self.assertEqual(changelog.read_text(), changelog_before.replace(
                "## [Unreleased]\n",
                "## [Unreleased]\n\n### Added\n\n- Dry run release entry.\n",
                1,
            ))
            self.assertEqual(init_path.read_text(), init_before)

    def test_no_push_run_updates_files_commits_and_tags(self):
        with TemporaryDirectory() as directory:
            temp = Path(directory)
            repo = temp / "repo"
            root = Path(__file__).parents[1]
            repo.mkdir()
            subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True)
            subprocess.run(
                ["git", "config", "user.name", "Release Test"], cwd=repo, check=True
            )
            subprocess.run(
                ["git", "config", "user.email", "release@example.com"],
                cwd=repo,
                check=True,
            )
            for path in [
                ".github",
                "ocotillo",
                "tests",
                "tools",
                "CHANGELOG.md",
                "pyproject.toml",
            ]:
                source = root / path
                target = repo / path
                if source.is_dir():
                    shutil.copytree(source, target)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(source.read_text())
            subprocess.run(["git", "add", "."], cwd=repo, check=True)
            subprocess.run(
                ["git", "commit", "-m", "Initial import"],
                cwd=repo,
                check=True,
                capture_output=True,
                text=True,
            )
            subprocess.run(["git", "tag", "v0.1.0"], cwd=repo, check=True)
            subprocess.run(["git", "tag", "v0.2.0"], cwd=repo, check=True)
            subprocess.run(["git", "tag", "v0.2.1"], cwd=repo, check=True)
            subprocess.run(["git", "tag", "v0.3.0"], cwd=repo, check=True)
            subprocess.run(["git", "tag", "v0.3.1"], cwd=repo, check=True)
            subprocess.run(["git", "tag", "v0.3.2"], cwd=repo, check=True)
            subprocess.run(["git", "tag", "v0.4.0"], cwd=repo, check=True)
            changelog = repo / "CHANGELOG.md"
            changelog.write_text(
                changelog.read_text().replace(
                    "## [Unreleased]\n",
                    "## [Unreleased]\n\n### Added\n\n- Test release entry.\n",
                    1,
                )
            )
            subprocess.run(["git", "add", "CHANGELOG.md"], cwd=repo, check=True)
            subprocess.run(
                ["git", "commit", "-m", "Prepare unreleased notes"],
                cwd=repo,
                check=True,
                capture_output=True,
                text=True,
            )
            result = subprocess.run(
                [sys.executable, str(repo / "tools" / "make_release.py"), "--patch", "--no-push"],
                cwd=repo,
                text=True,
                capture_output=True,
                check=True,
            )
            self.assertIn("Releasing 0.4.0 -> 0.4.1", result.stdout)
            self.assertIn("Released v0.4.1", result.stdout)
            self.assertIn("Skipped push", result.stdout)
            self.assertIn(
                '__version__ = "0.4.1"', (repo / "ocotillo" / "__init__.py").read_text()
            )
            updated = changelog.read_text()
            self.assertIn(
                "## [0.4.1] - " + make_release.date.today().isoformat(), updated
            )
            self.assertIn("### Added\n\n- Test release entry.\n", updated)
            self.assertIn(
                "[Unreleased]: https://github.com/vidjuheffex/ocotillo/compare/v0.4.1...HEAD",
                updated,
            )
            self.assertIn(
                "[0.4.1]: https://github.com/vidjuheffex/ocotillo/compare/v0.4.0...v0.4.1",
                updated,
            )
            log = subprocess.run(
                ["git", "log", "-1", "--pretty=%s"],
                cwd=repo,
                text=True,
                capture_output=True,
                check=True,
            )
            self.assertEqual(log.stdout.strip(), "0.4.1")
            tag = subprocess.run(
                ["git", "tag", "--list", "v0.4.1"],
                cwd=repo,
                text=True,
                capture_output=True,
                check=True,
            )
            self.assertEqual(tag.stdout.strip(), "v0.4.1")


if __name__ == "__main__":
    unittest.main()
