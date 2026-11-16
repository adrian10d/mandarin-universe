"""Bidirectional reachability tests between documentation (.md), src/ modules, and vulture dead-code gate."""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from pathlib import Path

from src.shared import WORKSPACE_ROOT

ROOT = Path(WORKSPACE_ROOT)


def _tracked_markdown_files() -> list[Path]:
    md_files: list[Path] = []
    for path in sorted(ROOT.rglob("*.md")):
        rel = path.relative_to(ROOT).as_posix()
        if rel.startswith(("venv/", "archive/", "scratch/", ".git/")):
            continue
        md_files.append(path)
    return md_files


def test_agents_dir_is_pure_markdown_without_python_or_pycache() -> None:
    agents_dir = ROOT / ".agents"
    py_files = list(agents_dir.rglob("*.py"))
    pycache_dirs = [p for p in agents_dir.rglob("__pycache__") if p.is_dir()]
    assert py_files == [], f"Unexpected Python files in .agents/: {py_files}"
    assert pycache_dirs == [], f"Unexpected __pycache__ directories in .agents/: {pycache_dirs}"


def test_docs_to_code_every_referenced_src_script_exists() -> None:
    src_path_pattern = re.compile(r"\bsrc/([a-zA-Z0-9_]+\.py)\b")
    mod_pattern = re.compile(r"\bpython3?\s+-m\s+src\.([a-zA-Z0-9_]+)\b")
    legacy_script_pattern = re.compile(r"\.agents/(?:scripts|skills/[^/\s]+/scripts)/[a-zA-Z0-9_]+\.py")

    referenced_scripts: set[str] = set()
    for md_path in _tracked_markdown_files():
        text = md_path.read_text(encoding="utf-8")
        legacy_hits = legacy_script_pattern.findall(text)
        assert legacy_hits == [], f"Stale .agents/.../scripts/ path in {md_path}: {legacy_hits}"

        for match in src_path_pattern.findall(text):
            referenced_scripts.add(match)
            target = ROOT / "src" / match
            assert target.is_file(), f"Broken doc reference src/{match} in {md_path}"

        for mod_name in mod_pattern.findall(text):
            script_name = f"{mod_name}.py"
            referenced_scripts.add(script_name)
            target = ROOT / "src" / script_name
            assert target.is_file(), f"Broken module reference src.{mod_name} in {md_path}"

    assert len(referenced_scripts) >= 10


def _imported_src_modules() -> set[str]:
    imported: set[str] = set()
    src_dir = ROOT / "src"
    for py_path in sorted(src_dir.glob("*.py")):
        tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                if node.module.startswith("src."):
                    submod = node.module.split(".", maxsplit=1)[1].split(".", maxsplit=1)[0]
                    imported.add(f"{submod}.py")
                elif node.module == "src":
                    for alias in node.names:
                        imported.add(f"{alias.name}.py")
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("src."):
                        submod = alias.name.split(".", maxsplit=1)[1].split(".", maxsplit=1)[0]
                        imported.add(f"{submod}.py")
    return imported


def test_code_to_docs_or_imports_every_src_module_is_reachable() -> None:
    src_dir = ROOT / "src"
    all_modules = {p.name for p in src_dir.glob("*.py") if p.name != "__init__.py"}
    assert len(all_modules) >= 12

    imported_by_src = _imported_src_modules()
    doc_texts = "\n".join(p.read_text(encoding="utf-8") for p in _tracked_markdown_files())

    unreached: list[str] = []
    for mod_file in sorted(all_modules):
        stem = mod_file[:-3]
        in_docs = (f"src/{mod_file}" in doc_texts) or (f"src.{stem}" in doc_texts)
        if mod_file not in imported_by_src and not in_docs:
            unreached.append(mod_file)

    assert unreached == [], f"Orphaned src/ modules neither imported nor documented: {unreached}"


def test_vulture_reports_zero_unused_code_in_src() -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "vulture", "src/", "--min-confidence", "60"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Vulture found dead code in src/:\n{proc.stdout}\n{proc.stderr}"


def test_docs_referenced_agents_status_and_data_paths_exist() -> None:
    pattern = re.compile(
        r"(?:^|[\s(`\"'])((?:\.agents|data|status)/[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*\.(?:jsonl|json|md|tsv))\b"
    )
    missing: list[str] = []
    for md_path in _tracked_markdown_files():
        text = md_path.read_text(encoding="utf-8")
        for match in pattern.finditer(text):
            rel_ref = match.group(1)
            if not (ROOT / rel_ref).exists():
                missing.append(f"{md_path.relative_to(ROOT)} -> {rel_ref}")
    assert not missing, f"Dead .agents/data/status doc references found: {missing}"


def test_no_stale_verification_harness_references_in_docs_or_src() -> None:
    stale_tokens = (
        "verify_harness",
        "VisualAuditVerdict",
        "workflows/builder_breaker",
        "workflows.builder_breaker",
        "src.models.BreakerVerdict",
    )
    tooling_path_pattern = re.compile(r"\btooling/([a-zA-Z0-9_]+\.py)\b")
    tooling_mod_pattern = re.compile(r"\bpython3?\s+-m\s+tooling\.([a-zA-Z0-9_]+)\b")
    hits: list[str] = []
    for md_path in _tracked_markdown_files():
        text = md_path.read_text(encoding="utf-8")
        hits.extend(f"{md_path.relative_to(ROOT)} -> {token}" for token in stale_tokens if token in text)
        for match in tooling_path_pattern.findall(text):
            assert (ROOT / "tooling" / match).is_file(), f"Broken doc reference tooling/{match} in {md_path}"
        for mod_name in tooling_mod_pattern.findall(text):
            assert (ROOT / "tooling" / f"{mod_name}.py").is_file(), (
                f"Broken module reference tooling.{mod_name} in {md_path}"
            )
    assert hits == [], f"Stale meta-QA references in tracked docs: {hits}"
    assert not (ROOT / "src" / "verify_harness.py").exists()
    assert not (ROOT / "workflows").exists()
