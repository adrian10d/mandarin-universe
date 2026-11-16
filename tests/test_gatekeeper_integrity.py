"""Gatekeeper integrity lock: enforces zero lint/type/coverage suppressions, config strictness, and test ratcheting."""

from __future__ import annotations

import ast
import re
import subprocess
import tomllib
from pathlib import Path
from typing import Any

from src.shared import WORKSPACE_ROOT

ROOT = Path(WORKSPACE_ROOT)

FORBIDDEN_COMMENT_RE = re.compile(
    r"#\s*(?:(?:ruff:\s*)?noqa\b|type:\s*ignore\b|pragma:\s*no\s+cover\b|fmt:\s*(?:off|skip)\b)",
    re.IGNORECASE,
)
SKIP_XFAIL_NAMES = frozenset({"skip", "skipif", "skipunless", "xfail"})


def _all_python_sources() -> list[Path]:
    src_files = sorted((ROOT / "src").glob("*.py"))
    test_files = sorted((ROOT / "tests").glob("*.py"))
    tooling_files = sorted((ROOT / "tooling").glob("*.py"))
    return [*src_files, *test_files, *tooling_files]


def test_zero_suppression_comments_in_src_and_tests() -> None:
    violations: list[str] = []
    for py_path in _all_python_sources():
        rel = py_path.relative_to(ROOT).as_posix()
        for line_no, line in enumerate(py_path.read_text(encoding="utf-8").splitlines(), 1):
            match = FORBIDDEN_COMMENT_RE.search(line)
            if match:
                violations.append(f"{rel}:{line_no} contains forbidden marker '{match.group(0)}'")
    assert violations == [], "Suppression comments are strictly banned:\n" + "\n".join(violations)


def test_suppression_regex_catches_all_variants() -> None:
    sample_markers = [
        "#" + " noqa",
        "#" + "noqa: F401",
        "#" + " ruff: noqa",
        "#" + " type: ignore",
        "#" + " type:ignore[attr-defined]",
        "#" + " pragma: no cover",
        "#" + " pragma:no cover",
        "#" + " fmt: off",
        "#" + " fmt: skip",
    ]
    for marker in sample_markers:
        assert FORBIDDEN_COMMENT_RE.search(f"x = 1  {marker}") is not None, f"Failed to detect {marker}"


def test_pyproject_strict_configuration_lock() -> None:
    pyproject_path = ROOT / "pyproject.toml"
    assert pyproject_path.is_file(), "pyproject.toml must exist"
    cfg: dict[str, Any] = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    tool = cfg.get("tool", {})

    mypy_cfg = tool.get("mypy", {})
    assert mypy_cfg.get("strict") is True, "[tool.mypy] must enforce strict = true"
    assert "pydantic.mypy" in mypy_cfg.get("plugins", []), "[tool.mypy] must enable pydantic.mypy plugin"

    ruff_lint = tool.get("ruff", {}).get("lint", {})
    assert "ALL" in ruff_lint.get("select", []), '[tool.ruff.lint] select must include "ALL"'
    mccabe = ruff_lint.get("mccabe", {})
    assert mccabe.get("max-complexity", 99) <= 10, "[tool.ruff.lint.mccabe] max-complexity must be <= 10"

    banned_api = ruff_lint.get("flake8-tidy-imports", {}).get("banned-api", {})
    assert "unittest.mock" in banned_api, "unittest.mock must be banned in pyproject.toml"
    assert "pytest_mock" in banned_api, "pytest_mock must be banned in pyproject.toml"

    cov_run = tool.get("coverage", {}).get("run", {})
    assert cov_run.get("branch") is True, "[tool.coverage.run] must enforce branch = true"


def _is_skip_or_xfail_decorator(dec: ast.expr) -> bool:
    unwrapped = dec.func if isinstance(dec, ast.Call) else dec
    if isinstance(unwrapped, ast.Attribute):
        return unwrapped.attr.lower() in SKIP_XFAIL_NAMES
    if isinstance(unwrapped, ast.Name):
        return unwrapped.id.lower() in SKIP_XFAIL_NAMES
    return False


def _is_inline_skip_or_xfail_call(node: ast.Call) -> bool:
    if isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
        return node.func.value.id == "pytest" and node.func.attr.lower() in {"skip", "xfail"}
    return False


def _count_ast_test_metrics(source: str) -> tuple[int, int, int]:
    """Returns (test_function_count, assertion_count, skip_xfail_count) from Python AST."""
    tree = ast.parse(source)
    test_funcs = 0
    assertions = 0
    skips = 0
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name.startswith("test_"):
                test_funcs += 1
            for dec in node.decorator_list:
                if _is_skip_or_xfail_decorator(dec):
                    skips += 1
        elif isinstance(node, ast.Call) and _is_inline_skip_or_xfail_call(node):
            skips += 1
        elif isinstance(node, ast.Assert) or (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and (node.func.attr.startswith("assert") or node.func.attr == "raises")
        ):
            assertions += 1
    return test_funcs, assertions, skips


def _has_override_trailer() -> bool:
    proc = subprocess.run(
        ["git", "log", "origin/main..HEAD", "--format=%B"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return False
    return "Gatekeeper-Override-Justification:" in proc.stdout or "Tests-Reduced-Justification:" in proc.stdout


def _git_show_origin_main(rel_path: str) -> str | None:
    proc = subprocess.run(
        ["git", "show", f"origin/main:{rel_path}"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.stdout if proc.returncode == 0 else None


def test_ast_test_and_assertion_ratchet_against_origin_main() -> None:
    if _has_override_trailer():
        return

    for test_path in sorted((ROOT / "tests").glob("test_*.py")):
        rel = test_path.relative_to(ROOT).as_posix()
        cur_funcs, cur_asserts, cur_skips = _count_ast_test_metrics(test_path.read_text(encoding="utf-8"))
        assert cur_funcs >= 1, f"{rel} must define at least 1 test function"
        assert cur_asserts >= 1, f"{rel} must contain at least 1 assertion"

        base_src = _git_show_origin_main(rel)
        if base_src is None:
            assert cur_skips == 0, f"New test file {rel} must not introduce skip/xfail decorators"
            continue

        base_funcs, base_asserts, base_skips = _count_ast_test_metrics(base_src)
        assert cur_skips <= base_skips, f"{rel} added skip/xfail decorators ({cur_skips} > {base_skips})"
        assert cur_funcs >= base_funcs, f"{rel} reduced test function count ({cur_funcs} < {base_funcs} on origin/main)"
        assert cur_asserts >= base_asserts, (
            f"{rel} reduced assertion count ({cur_asserts} < {base_asserts} on origin/main)"
        )
