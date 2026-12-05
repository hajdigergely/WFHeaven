"""Checks that no key or CV can end up in the repository.

The pre-commit hook in .githooks/ blocks them locally, but it can be skipped,
so these tests also run in CI on every pull request.
"""

import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BLOCKED = re.compile(r"(^|/)\.env(\..*)?$|(^|/)\.dev\.vars$|^private/|\.(pdf|docx?)$", re.IGNORECASE)


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


@unittest.skipUnless(shutil.which("git") and (ROOT / ".git").exists(), "needs a git checkout")
class PrivateFilesTests(unittest.TestCase):
    def test_no_key_or_cv_is_tracked(self):
        tracked = git("ls-files").stdout.splitlines()
        self.assertEqual([path for path in tracked if BLOCKED.search(path)], [])

    def test_private_paths_are_ignored(self):
        for path in (".env", ".env.local", "private/cv.txt", "private/profile.yaml", "cv.pdf", "CV.docx",
                     "samples/cv.doc", "demo/.dev.vars"):
            with self.subTest(path=path):
                self.assertEqual(git("check-ignore", "--no-index", "-q", path).returncode, 0)

    def test_hook_uses_the_same_rule(self):
        hook = (ROOT / ".githooks" / "pre-commit").read_text()
        self.assertIn(r"grep -iE '(^|/)\.env(\..*)?$|(^|/)\.dev\.vars$|^private/|\.(pdf|docx?)$'", hook)


if __name__ == "__main__":
    unittest.main()
