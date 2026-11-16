"""Developer Breaker verdict schema and allowlisted deterministic reproducer runner."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

WORKSPACE_ROOT = str(Path(__file__).resolve().parent.parent)

BreakerSeverity = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
VerdictStatus = Literal["PASS", "FAIL"]

ALLOWED_REPRODUCER_BINS = frozenset({"pytest", "ruff", "mypy", "vulture", "python", "python3"})
ALLOWED_ENV_VARS = frozenset({"MANDARIN_MEDIA_DIR", "MPLCONFIGDIR"})
FORBIDDEN_SHELL_TOKENS = ("&&", "||", ";", "|", ">", "<", "`", "$(", "\n", "\r")


class BreakerFinding(BaseModel):
    """Single deterministic bug or regression finding reported by a Breaker reviewer."""

    model_config = ConfigDict(extra="forbid", strict=True)

    severity: BreakerSeverity
    file_path: str = Field(min_length=1)
    line_number: int | None = Field(default=None, ge=1)
    description: str = Field(min_length=1)
    reproducer_cmd: str = Field(min_length=1)


class BreakerVerdict(BaseModel):
    """Adversarial Breaker review verdict governed by deterministic reproducer proof."""

    model_config = ConfigDict(extra="forbid", strict=True)

    status: VerdictStatus
    summary: str = Field(min_length=1)
    findings: list[BreakerFinding] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_status_findings_consistency(self) -> BreakerVerdict:
        if self.status == "FAIL" and not self.findings:
            msg = "BreakerVerdict with status='FAIL' must include at least one finding."
            raise ValueError(msg)
        if self.status == "PASS" and self.findings:
            msg = "BreakerVerdict with status='PASS' must not include findings."
            raise ValueError(msg)
        return self


def _split_env_and_cmd(tokens: list[str]) -> tuple[dict[str, str], list[str]]:
    """Extracts leading allowlisted KEY=VALUE environment overrides from tokenized command."""
    env_overrides: dict[str, str] = {}
    for idx, tok in enumerate(tokens):
        if "=" not in tok or tok.startswith(("-", "/", ".", "\\")):
            return env_overrides, tokens[idx:]
        key, val = tok.split("=", 1)
        if key not in ALLOWED_ENV_VARS:
            msg = f"Disallowed environment override {key!r}; allowed: {sorted(ALLOWED_ENV_VARS)}"
            raise ValueError(msg)
        env_overrides[key] = val
    return env_overrides, []


def _resolve_executable(raw_exe: str) -> str:
    """Validates executable against allowlisted QA binaries inside the active Python environment."""
    exe_name = Path(raw_exe).name
    if exe_name not in ALLOWED_REPRODUCER_BINS:
        msg = f"Disallowed reproducer executable {raw_exe!r}; allowed: {sorted(ALLOWED_REPRODUCER_BINS)}"
        raise ValueError(msg)

    venv_bin = Path(sys.executable).resolve().parent
    if "/" in raw_exe or "\\" in raw_exe:
        candidate = Path(raw_exe)
        resolved = (Path(WORKSPACE_ROOT) / candidate).resolve() if not candidate.is_absolute() else candidate
        if resolved != Path(sys.executable).resolve() and resolved.parent != venv_bin:
            msg = f"Disallowed executable path outside active Python environment: {raw_exe!r}"
            raise ValueError(msg)
        return str(resolved)
    if exe_name in {"python", "python3"}:
        return sys.executable
    sibling = venv_bin / exe_name
    return str(sibling) if sibling.exists() else exe_name


def _parse_allowlisted_cmd(cmd: str) -> tuple[dict[str, str], list[str]]:
    """Parses a reproducer command and enforces allowlisted env overrides and QA binaries."""
    if any(tok in cmd for tok in FORBIDDEN_SHELL_TOKENS):
        msg = f"Disallowed shell metacharacter in reproducer command: {cmd!r}"
        raise ValueError(msg)

    tokens = shlex.split(cmd)
    if not tokens:
        msg = "Reproducer command must not be empty."
        raise ValueError(msg)

    env_overrides, argv = _split_env_and_cmd(tokens)
    if not argv:
        msg = "Reproducer command must specify an executable after environment overrides."
        raise ValueError(msg)

    argv[0] = _resolve_executable(argv[0])
    return env_overrides, argv


def _run_reproducer(cmd: str, *, cwd: str | None = None) -> tuple[bool, str]:
    """Executes an allowlisted reproducer command and returns (failed_as_claimed, summary_output)."""
    env_overrides, argv = _parse_allowlisted_cmd(cmd)
    run_env = os.environ.copy()
    run_env.update(env_overrides)
    proc = subprocess.run(
        argv,
        shell=False,
        env=run_env,
        cwd=cwd or WORKSPACE_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    output = (proc.stdout + "\n" + proc.stderr).strip()
    snippet = output.splitlines()[-1] if output else f"exit={proc.returncode}"
    return proc.returncode != 0, snippet


def format_breaker_finding(finding: BreakerFinding) -> str:
    """Formats a BreakerFinding into a concise human-readable line."""
    loc = f"{finding.file_path}:{finding.line_number}" if finding.line_number is not None else finding.file_path
    return f"[{finding.severity}] {loc} — {finding.description} (repro: `{finding.reproducer_cmd}`)"


def validate_breaker_verdict(
    verdict_data: dict[str, Any],
    *,
    run_reproducers: bool = False,
    cwd: str | None = None,
) -> BreakerVerdict:
    """Validates Breaker verdict JSON and optionally verifies FAIL reproducer commands deterministically."""
    verdict = BreakerVerdict.model_validate(verdict_data)
    if verdict.status == "PASS" or not run_reproducers:
        return verdict

    kept: list[BreakerFinding] = []
    dismissed_logs: list[str] = []
    for finding in verdict.findings:
        failed, snippet = _run_reproducer(finding.reproducer_cmd, cwd=cwd)
        if failed:
            kept.append(finding)
        else:
            dismissed_logs.append(f"{format_breaker_finding(finding)} -> {snippet}")

    if not kept:
        return BreakerVerdict(
            status="PASS",
            summary=(
                f"Downgraded FAIL to PASS: 0/{len(verdict.findings)} finding(s) reproduced "
                f"({verdict.summary}; dismissed={len(dismissed_logs)})"
            ),
            findings=[],
        )

    return BreakerVerdict(
        status="FAIL",
        summary=f"Confirmed {len(kept)}/{len(verdict.findings)} finding(s): {verdict.summary}",
        findings=kept,
    )


def _emit_json_output(payload_json: str, out_path: str | None, *, print_stdout: bool = True) -> None:
    if out_path:
        dest = Path(out_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(payload_json, encoding="utf-8")
    if print_stdout:
        print(payload_json)


def main() -> None:
    """CLI entry point for Breaker JSON schema emission and deterministic reproducer checks."""
    parser = argparse.ArgumentParser(description="Developer QA harness for Breaker verdicts and reproducer checks")
    parser.add_argument("--print-breaker-schema", action="store_true", help="Print or write BreakerVerdict JSON schema")
    parser.add_argument("--validate-verdict", default=None, help="Path to BreakerVerdict JSON file")
    parser.add_argument("--run-reproducers", action="store_true", help="Run allowlisted reproducer commands on FAIL")
    parser.add_argument("--out", default=None, help="Optional file path to write JSON schema or verified verdict")
    parser.add_argument("--json", action="store_true", help="Emit JSON output to stdout")
    args = parser.parse_args()

    if args.print_breaker_schema:
        schema_json = json.dumps(BreakerVerdict.model_json_schema(), indent=2)
        _emit_json_output(schema_json, args.out, print_stdout=not args.out or args.json)
        return

    if not args.validate_verdict:
        parser.error("Provide --print-breaker-schema or --validate-verdict <path>.")

    raw = json.loads(Path(args.validate_verdict).read_text(encoding="utf-8"))
    verdict = validate_breaker_verdict(raw, run_reproducers=args.run_reproducers)
    verdict_json = verdict.model_dump_json(indent=2)
    if args.out or args.json:
        _emit_json_output(verdict_json, args.out, print_stdout=args.json or not args.out)
    else:
        print(f"BreakerVerdict [{verdict.status}]: {verdict.summary}")
        for finding in verdict.findings:
            print(f"  - {format_breaker_finding(finding)}")

    if verdict.status != "PASS":
        sys.exit(1)


if __name__ == "__main__":
    main()
