from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.check_repository import check_changes, check_origin, git


class RepositoryPreflightTests(unittest.TestCase):
    def test_checks_identity_without_trusting_directory_names(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            git(root, "init", "-q")
            git(root, "remote", "add", "origin", "git@github.com:adgo07/GHGTOOL.git")
            check_origin(root, "adgo07/GHGTOOL")
            git(root, "remote", "set-url", "origin", "https://github.com/another-owner/GHGTOOL.git")
            with self.assertRaisesRegex(ValueError, "origin"):
                check_origin(root, "adgo07/GHGTOOL")

    def test_rejects_removed_and_duplicate_ids_and_changes_to_tracked_user_files(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            git(root, "init", "-q")
            register = root / "STANDARD_ISSUES_REGISTER.md"
            one = "### GHG-STD-32150-001 — original\n"
            two = "### GHG-STD-32150-002 — another\n"
            register.write_text(one, encoding="utf-8")
            source = root / "计算表" / "reference.xlsx"
            source.parent.mkdir()
            source.write_bytes(b"original")
            git(root, "add", "-f", ".")
            git(root, "-c", "user.name=Test", "-c", "user.email=test@example.com",
                "-c", "commit.gpgsign=false", "commit", "-qm", "fixture")
            for contents, message in ((one + one, "duplicate"), (two, "disappeared")):
                register.write_text(contents, encoding="utf-8")
                with self.assertRaisesRegex(ValueError, message):
                    check_changes(root, "HEAD")
            register.write_text(one + two, encoding="utf-8")
            check_changes(root, "HEAD")
            source.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "reference files"):
                check_changes(root, "HEAD")
            source.unlink()
            with self.assertRaisesRegex(ValueError, "reference files"):
                check_changes(root, "HEAD")
