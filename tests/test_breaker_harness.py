"""Tests for developer Breaker verdict harness, reproducer allowlist, and workflow DSL syntax."""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from tooling import breaker_harness
from tooling.breaker_harness import BreakerVerdict


def test_breaker_verdict_schema_and_validation_consistency() -> None:
    with pytest.raises(ValidationError):
        BreakerVerdict.model_validate({"status": "FAIL", "summary": "missing findings", "findings": []})
    with pytest.raises(ValidationError):
        BreakerVerdict.model_validate(
            {
                "status": "PASS",
                "summary": "extra finding",
                "findings": [
                    {
                        "severity": "LOW",
                        "file_path": "src/a.py",
                        "description": "bad",
                        "reproducer_cmd": "pytest",
                    },
                ],
            },
        )

    pass_verdict = breaker_harness.validate_breaker_verdict({"status": "PASS", "summary": "clean", "findings": []})
    assert pass_verdict.status == "PASS"

    schema = BreakerVerdict.model_json_schema()
    assert "findings" in schema["properties"]


def test_breaker_reproducer_execution_and_env_allowlist() -> None:
    false_alarm = {
        "status": "FAIL",
        "summary": "claimed failure",
        "findings": [
            {
                "severity": "HIGH",
                "file_path": "src/models.py",
                "line_number": 10,
                "description": "false positive",
                "reproducer_cmd": 'python3 -c "print(42)"',
            },
        ],
    }
    downgraded = breaker_harness.validate_breaker_verdict(false_alarm, run_reproducers=True)
    assert downgraded.status == "PASS"
    assert downgraded.findings == []

    env_and_real = {
        "status": "FAIL",
        "summary": "mixed findings",
        "findings": [
            false_alarm["findings"][0],
            {
                "severity": "CRITICAL",
                "file_path": "src/shared.py",
                "description": "reproduces with allowlisted MANDARIN_MEDIA_DIR override",
                "reproducer_cmd": (
                    "MANDARIN_MEDIA_DIR=/tmp/nonexistent_media_dir "
                    "python3 -c \"raise SystemExit(0 if __import__('os').environ.get('MANDARIN_MEDIA_DIR') else 1)\""
                ),
            },
            {
                "severity": "HIGH",
                "file_path": "tooling/breaker_harness.py",
                "description": "non-zero exit with allowlisted env",
                "reproducer_cmd": 'MPLCONFIGDIR=/tmp/mpl python3 -c "raise SystemExit(2)"',
            },
        ],
    }
    confirmed = breaker_harness.validate_breaker_verdict(env_and_real, run_reproducers=True)
    assert confirmed.status == "FAIL"
    assert len(confirmed.findings) == 1
    assert confirmed.findings[0].severity == "HIGH"


def test_breaker_reproducer_rejects_unsafe_cmds_and_env_vars() -> None:
    with pytest.raises(ValidationError):
        breaker_harness.validate_breaker_verdict(
            {
                "status": "FAIL",
                "summary": "empty cmd",
                "findings": [
                    {
                        "severity": "LOW",
                        "file_path": "src/a.py",
                        "description": "empty",
                        "reproducer_cmd": "",
                    },
                ],
            },
        )

    bad_cmds = [
        "   ",
        "MANDARIN_MEDIA_DIR=/tmp",
        "pytest && echo pwned",
        "/bin/sh -c 'exit 1'",
        "echo nope",
        "PATH=/tmp python3 -c 'print(1)'",
        "PYTHONPATH=. pytest",
        "./bin/pytest -q",
        "/usr/bin/python3 -c 'print(1)'",
    ]
    for bad_cmd in bad_cmds:
        with pytest.raises(ValueError, match=r"(Disallowed|must not be empty|must specify an executable)"):
            breaker_harness.validate_breaker_verdict(
                {
                    "status": "FAIL",
                    "summary": "unsafe",
                    "findings": [
                        {
                            "severity": "CRITICAL",
                            "file_path": "src/a.py",
                            "description": "unsafe",
                            "reproducer_cmd": bad_cmd,
                        },
                    ],
                },
                run_reproducers=True,
            )


def test_breaker_harness_cli_outputs_and_workflow_contract(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    schema_out = tmp_path / "schema.json"
    monkeypatch.setattr(sys, "argv", ["breaker_harness", "--print-breaker-schema", "--out", str(schema_out)])
    breaker_harness.main()
    assert "reproducer_cmd" in schema_out.read_text(encoding="utf-8")

    verdict_pass = tmp_path / "verdict_pass.json"
    verdict_pass.write_text(json.dumps({"status": "PASS", "summary": "all green", "findings": []}), encoding="utf-8")
    verified_out = tmp_path / "verified.json"
    monkeypatch.setattr(
        sys,
        "argv",
        ["breaker_harness", "--validate-verdict", str(verdict_pass), "--out", str(verified_out)],
    )
    breaker_harness.main()
    assert json.loads(verified_out.read_text(encoding="utf-8"))["status"] == "PASS"

    monkeypatch.setattr(
        sys,
        "argv",
        ["breaker_harness", "--validate-verdict", str(verdict_pass), "--json"],
    )
    breaker_harness.main()
    assert json.loads(capsys.readouterr().out)["status"] == "PASS"

    verdict_fail = tmp_path / "verdict_fail.json"
    verdict_fail.write_text(
        json.dumps(
            {
                "status": "FAIL",
                "summary": "repro failure",
                "findings": [
                    {
                        "severity": "HIGH",
                        "file_path": "tooling/breaker_harness.py",
                        "line_number": 5,
                        "description": "non-zero exit",
                        "reproducer_cmd": 'python3 -c "raise SystemExit(1)"',
                    },
                ],
            },
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["breaker_harness", "--validate-verdict", str(verdict_fail), "--run-reproducers"],
    )
    with pytest.raises(SystemExit):
        breaker_harness.main()
    assert "BreakerVerdict [FAIL]:" in capsys.readouterr().out

    monkeypatch.setattr(sys, "argv", ["breaker_harness"])
    with pytest.raises(SystemExit):
        breaker_harness.main()

    wf_path = Path("tooling/builder_breaker.py")
    wf_src = wf_path.read_text(encoding="utf-8")
    compiled = compile(wf_src, str(wf_path), "exec", flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)
    assert compiled is not None
    assert "tooling.breaker_harness" in wf_src
    assert "builder_model" in wf_src
    assert "breaker_model" in wf_src
