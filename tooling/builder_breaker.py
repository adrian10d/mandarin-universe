"""Antigravity `run_workflow` Builder/Breaker verification orchestrator.

Pairs a Builder agent and an isolated adversarial Breaker agent with explicit
role-based model tier configuration (`builder_model` vs `breaker_model`),
file-based JSON IPC via `tooling.breaker_harness`, and deterministic CI gates.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    WORKSPACES: tuple[str, ...]
    args: dict[str, Any]
    log: Callable[..., None]
    phase: Callable[[str], None]
    agent: Callable[..., Any]
    call_tool: Callable[..., Awaitable[str]]

VALID_MODEL_TIERS = frozenset({"inherit", "flash_lite", "flash", "pro"})
GATE_COMMAND = (
    "./venv/bin/ruff format --check src tests tooling && "
    "./venv/bin/ruff check src tests tooling && "
    "./venv/bin/mypy src tests tooling && "
    "./venv/bin/vulture src tooling --min-confidence 60 && "
    "./venv/bin/python -m src.check_status --check && "
    "MANDARIN_MEDIA_DIR=/tmp/nonexistent_media_dir ./venv/bin/pytest -q"
)


def _resolve_model_tier(key: str, default: str) -> str:
    raw = args.get(key)
    tier = default if raw is None else str(raw).strip()
    if tier not in VALID_MODEL_TIERS:
        msg = f"Invalid {key}={tier!r}; expected one of {sorted(VALID_MODEL_TIERS)}"
        raise ValueError(msg)
    return tier


async def _load_breaker_schema(workspace_root: Path, schema_rel: str) -> dict[str, Any]:
    await call_tool(
        "run_command",
        CommandLine=f"./venv/bin/python -m tooling.breaker_harness --print-breaker-schema --out {schema_rel}",
        WaitMsBeforeAsync=5000,
        toolSummary="Write BreakerVerdict JSON schema",
    )
    schema_data: dict[str, Any] = json.loads((workspace_root / schema_rel).read_text(encoding="utf-8"))
    return schema_data


async def _run_deterministic_gates() -> tuple[bool, str]:
    try:
        output = await call_tool(
            "run_command",
            CommandLine=GATE_COMMAND,
            WaitMsBeforeAsync=10000,
            toolSummary="Run deterministic quality gates",
        )
    except Exception as exc:
        return False, str(exc)
    return True, output


async def _verify_verdict_file(workspace_root: Path, verdict_rel: str, verified_rel: str) -> dict[str, Any]:
    cmd = (
        f"./venv/bin/python -m tooling.breaker_harness "
        f"--validate-verdict {verdict_rel} --run-reproducers --out {verified_rel}"
    )
    try:
        await call_tool(
            "run_command",
            CommandLine=cmd,
            WaitMsBeforeAsync=10000,
            toolSummary="Verify Breaker reproducers deterministically",
        )
    except Exception as exc:
        verified_file = workspace_root / verified_rel
        if not verified_file.is_file():
            return {"status": "FAIL", "summary": f"Breaker verification command failed: {exc}", "findings": []}
    verified_data: dict[str, Any] = json.loads((workspace_root / verified_rel).read_text(encoding="utf-8"))
    return verified_data


async def _run_workflow() -> None:
    goal = str(args.get("goal", "")).strip()
    if not goal:
        raise ValueError("args['goal'] is required for tooling/builder_breaker.py")

    max_rounds = int(args.get("max_rounds", 2))
    builder_model = _resolve_model_tier("builder_model", "flash")
    breaker_model = _resolve_model_tier("breaker_model", "pro")
    verdict_rel = str(args.get("verdict_path", "scratch/breaker_verdict.json"))
    verified_rel = str(args.get("verified_verdict_path", "scratch/breaker_verified.json"))
    schema_rel = str(args.get("schema_path", "scratch/breaker_schema.json"))
    workspace_root = Path(WORKSPACES[0])

    phase("Load Schema")
    breaker_schema = await _load_breaker_schema(workspace_root, schema_rel)
    log(f"Loaded BreakerVerdict schema (builder_model={builder_model}, breaker_model={breaker_model})")

    builder = agent(
        (
            "You are the Builder engineer for Mandarin NTNU. Implement requested changes cleanly, "
            "respecting pyproject.toml strictness (ruff ALL, C901 <= 10, mypy strict, no mocks, "
            "no inline suppressions) and leaving all tests green."
        ),
        role="Builder Engineer",
        model=builder_model,
    )

    passed = False
    feedback = ""
    for round_idx in range(1, max_rounds + 1):
        phase(f"Round {round_idx}: Builder & Deterministic Gates")
        builder_prompt = (
            f"Goal:\n{goal}\n\n"
            + (f"Address prior round failures:\n{feedback}\n\n" if feedback else "")
            + "Implement or fix cleanly, then verify ruff, mypy, vulture, and pytest locally."
        )
        builder_summary = await builder(builder_prompt, {"type": "string"})
        log(f"Builder round {round_idx}: {builder_summary}")

        gates_ok, gates_out = await _run_deterministic_gates()
        if not gates_ok:
            log(f"Deterministic gates failed in round {round_idx}")
            feedback = f"Deterministic gates failed:\n{gates_out}"
            continue
        log(f"Deterministic gates passed in round {round_idx}")

        phase(f"Round {round_idx}: Adversarial Breaker")
        breaker_prompt = (
            f"You are an isolated adversarial Breaker reviewing workspace changes for goal:\n{goal}\n\n"
            f"Builder report:\n{builder_summary}\n\n"
            f"Deterministic gate summary:\n{gates_out}\n\n"
            "Inspect git diff and tests critically for edge cases, headless Linux parity "
            "(MANDARIN_MEDIA_DIR=/tmp/nonexistent_media_dir), coverage gaps, or doc parity. "
            "Any FAIL finding MUST cite an exact allowlisted reproducer_cmd (pytest, ruff, mypy, "
            "vulture, python, or python3, with optional MANDARIN_MEDIA_DIR/MPLCONFIGDIR prefix) "
            "that exits non-zero deterministically."
        )
        verdict = await agent(
            breaker_prompt,
            schema=breaker_schema,
            role=f"Breaker Round {round_idx}",
            model=breaker_model,
        )

        phase(f"Round {round_idx}: Deterministic Reproducer Verification")
        verdict_file = workspace_root / verdict_rel
        verdict_file.parent.mkdir(parents=True, exist_ok=True)
        verdict_file.write_text(json.dumps(verdict, ensure_ascii=False, indent=2), encoding="utf-8")

        verified = await _verify_verdict_file(workspace_root, verdict_rel, verified_rel)
        if verified.get("status") == "PASS":
            log(f"Verified verdict PASS: {verified.get('summary')}")
            passed = True
            break
        log(f"Confirmed Breaker findings in round {round_idx}: {verified.get('summary')}")
        feedback = json.dumps(verified, ensure_ascii=False, indent=2)

    del builder
    log(f"Builder/Breaker workflow finished: passed={passed}")


await _run_workflow()
