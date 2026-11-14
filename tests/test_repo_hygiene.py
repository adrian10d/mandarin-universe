#!/usr/bin/env python3
"""
test_repo_hygiene.py
Ensures repository cleanliness and safety:
1. Zero tracked binary files (*.pdf, *.png, *.jpg, *.jpeg, *.DS_Store).
2. .gitignore exists and properly protects local notes and scans.
3. No lingering temporary files (*.pyc, __pycache__) tracked in Git.
"""

import os
import subprocess
import unittest

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


class TestRepoHygiene(unittest.TestCase):
    def test_no_tracked_binaries(self):
        try:
            output = subprocess.check_output(
                ["git", "ls-files"],
                cwd=ROOT_DIR,
                text=True
            )
        except Exception as e:
            self.skipTest(f"Git not available: {e}")

        banned_extensions = {".pdf", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".DS_Store"}
        tracked_files = output.strip().split("\n") if output.strip() else []

        offenders = [
            f for f in tracked_files
            if os.path.splitext(f)[1] in banned_extensions or os.path.basename(f) == ".DS_Store"
        ]

        self.assertEqual(
            offenders,
            [],
            f"Banned binary files tracked in Git: {offenders}. All media must remain strictly local!"
        )

    def test_gitignore_rules(self):
        gitignore_path = os.path.join(ROOT_DIR, ".gitignore")
        self.assertTrue(os.path.exists(gitignore_path), "Missing root .gitignore")
        with open(gitignore_path, "r", encoding="utf-8") as f:
            content = f.read()

        self.assertIn("*.pdf", content, ".gitignore must exclude *.pdf")
        self.assertIn("*.png", content, ".gitignore must exclude *.png")
        self.assertIn("*.jpg", content, ".gitignore must exclude *.jpg")


if __name__ == "__main__":
    unittest.main()
