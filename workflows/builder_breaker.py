"""Antigravity `run_workflow` Builder/Breaker verification orchestrator.

Pairs an implementation Builder agent with an isolated adversarial Breaker agent
governed by `src.models.BreakerVerdict` and `src.verify_harness` (max 2 rounds).
Findings count ONLY when their allowlisted `reproducer_cmd` fails deterministically.
"""

import json
from pathlib import Path

goal = str(args.get("goal", "")).strip()
if not goal:
    raise ValueError("args['goal'] is required for workflows/builder_breaker.py")

max_rounds = int(args.get("max_rounds", 2))
verdict_out = str(args.get("verdict_path", "scratch/breaker_verdict.json"))

phase("Load Schema")
schema_json = await call_tool(
    "run_command",
    CommandLine="./venv/bin/python -m src.verify_harness --print-breaker-schema",
    WaitMsBeforeAsync=5000,
    toolSummary="Load BreakerVerdict JSON schema",
)
breaker_schema = json.loads(schema_json)
log("Loaded strict BreakerVerdict schema from src.models")

builder = agent(
    (
        "You are the Builder engineer for Mandarin NTNU. Implement requested changes cleanly, "
        "respecting pyproject.toml strictness (ruff ALL, C901 <= 10, mypy strict, no mocks, "
        "no inline suppressions) and leaving all tests green."
    ),
    role="Builder Engineer",
)

passed = False
feedback = ""
for round_idx in range(1, max_rounds + 1):
    phase(f"Round {round_idx}: Builder & Deterministic Gates")
    builder_prompt = (
        f"Goal:\n{goal}\n\n"
        + (f"Address the confirmed Breaker findings from prior round:\n{feedback}\n\n" if feedback else "")
        + "Implement or fix cleanly, then run ruff, mypy, vulture, and pytest locally."
    )
    builder_summary = await builder(builder_prompt, {"type": "string"})
    log(f"Builder round {round_idx}: {builder_summary}")

    gates_out = await call_tool(
        "run_command",
        CommandLine=(
            "./venv/bin/ruff format --check src tests && "
            "./venv/bin/ruff check src tests && "
            "./venv/bin/mypy src tests && "
            "./venv/bin/vulture src --min-confidence 60 && "
            "MANDARIN_MEDIA_DIR=/tmp/nonexistent_media_dir ./venv/bin/pytest -q"
        ),
        WaitMsBeforeAsync=10000,
        toolSummary="Run deterministic quality gates",
    )
    log(f"Deterministic gates passed in round {round_idx}")

    phase(f"Round {round_idx}: Adversarial Breaker")
    breaker_prompt = (
        f"You are an isolated adversarial Breaker reviewing workspace changes for goal:\n{goal}\n\n"
        f"Builder report:\n{builder_summary}\n\n"
        f"Deterministic gate summary:\n{gates_out}\n\n"
        "Inspect git diff and tests critically. Try to break edge cases, CI headless Linux parity "
        "(MANDARIN_MEDIA_DIR=/tmp/nonexistent_media_dir), coverage gaps, or doc parity. "
        "Any FAIL finding MUST cite an exact allowlisted reproducer_cmd (pytest, ruff, mypy, vulture, "
        "python, or python3) that exits non-zero deterministically."
    )
    verdict = await agent(
        breaker_prompt,
        schema=breaker_schema,
        role=f"Breaker Round {round_idx}",
    )

    phase(f"Round {round_idx}: Deterministic Reproducer Verification")
    verdict_file = Path(WORKSPACES[0]) / verdict_out
    verdict_file.parent.mkdir(parents=True, exist_ok=True)
    verdict_file.write_text(json.dumps(verdict, ensure_ascii=False, indent=2), encoding="utf-8")

    try:
        verified_json = await call_tool(
            "run_command",
            CommandLine=(
                f"./venv/bin/python -m src.verify_harness "
                f"--validate-verdict {verdict_out} --run-reproducers --json"
            ),
            WaitMsBeforeAsync=10000,
            toolSummary="Verify Breaker reproducers deterministically",
        )
        verified = json.loads(verified_json)
        log(f"Verified verdict PASS: {verified.get('summary')}")
        passed = True
        break
    except Exception as exc:
        log(f"Confirmed Breaker findings in round {round_idx}: {exc}")
        feedback = verdict_file.read_text(encoding="utf-8")

del builder
log(f"Builder/Breaker workflow finished: passed={passed}")
