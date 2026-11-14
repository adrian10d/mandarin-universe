"""Ensures repository cleanliness, zero tracked binary files, and .gitignore rules."""

from __future__ import annotations

import subprocess
from pathlib import Path

from src.shared import WORKSPACE_ROOT

ROOT_DIR = Path(WORKSPACE_ROOT)
BANNED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".DS_Store"}


def test_no_tracked_binaries() -> None:
    output = subprocess.check_output(["git", "ls-files"], cwd=str(ROOT_DIR), text=True)
    tracked_files = output.strip().splitlines() if output.strip() else []
    offenders = [f for f in tracked_files if Path(f).suffix in BANNED_EXTENSIONS or Path(f).name == ".DS_Store"]
    assert offenders == [], f"Banned binary files tracked in Git: {offenders}"


def test_gitignore_rules() -> None:
    gitignore_path = ROOT_DIR / ".gitignore"
    assert gitignore_path.exists(), "Missing root .gitignore"
    content = gitignore_path.read_text(encoding="utf-8")
    assert "*.pdf" in content, ".gitignore must exclude *.pdf"
    assert "*.png" in content, ".gitignore must exclude *.png"
    assert "*.jpg" in content, ".gitignore must exclude *.jpg"
    assert "__pycache__" in content, ".gitignore must exclude __pycache__"
