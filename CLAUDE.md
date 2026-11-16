# Mandarin NTNU Agent Instructions

@.agents/rules/AGENTS.md

> [!IMPORTANT]
> If your runtime does not automatically expand `@.agents/rules/AGENTS.md`, **you MUST read `.agents/rules/AGENTS.md` immediately** before planning or executing any pipeline, quiz, or Git task.

## Environment & Active Scope
* **Python Virtualenv:** Always run `./venv/bin/python`, `./venv/bin/pytest`, `./venv/bin/ruff`, and `./venv/bin/mypy`. Dependencies live in `pyproject.toml` (`pip install -e ".[dev]"`).
* **Active Textbook:** Composite `(book, chapter)` indexing (`ChapterRef`) supports Practical Audio-Visual Chinese `1-1` (Chapters `1–5` complete), `1-2` (Chapters `6–10` active), and future volumes (`1-3`, `2-1`, etc.) under `<book>/ch-<N>` paths; CLI flags accept `--book <id> --chapter <N>` or `<book>:<N>`.

## Hard Stops (Always Enforce)
1. **Quiz Selection Marks (`quiz-prep` / Track F):** When classroom whiteboard photos show visual selection marks (checkmarks, stars, circles), extract **ONLY** marked/checked items and exclude all unmarked characters on the same board.
2. **Vector PDF & Linguistic Fidelity:** Quiz PDFs (`src/generate_quiz_pdf.py`) must use system CJK TTF (`Type 42`, zero `text-to-path`); Anki exports (`data/anki.tsv`) must use syllable-spaced tone numbers and hierarchical `Book_<id>::Chapter_<nn>` tags; keep official Taiwan MOE stroke-order URLs intact.
3. **Notion Graph & Batch Safety:** Never duplicate Hanzi cards, never attach raw S3 URLs, always pass `"allow_async": false`, seed dependencies bottom-up (`Tier 3` -> `Tier 2` -> `Tier 1`), and batch handwriting uploads to **max 10 items**.
4. **Git Continuity & Status Parity:** All repo changes require a GitHub Issue, feature branch, and synchronized PR (Draft PR for multi-step ingestion). Run `./venv/bin/python -m src.check_status` (or `--check`) and verify doc parity before concluding.

## Skill & Automation Directory
* **Status & Routing:** `.agents/skills/pipeline-status/SKILL.md` (`src/check_status.py`, task catalog in `references/TASKS.md`)
* **Track A (`textbook-vocab`):** `.agents/skills/textbook-vocab/SKILL.md` — OCR & 1-level decomposition -> `vocab-extractor`
* **Track B (`handwriting-crop`):** `.agents/skills/handwriting-crop/SKILL.md` — 600 DPI auto `16x9` crops & QA -> `handwriting-cropper`
* **Tracks C & D (`notion-sync`):** `.agents/skills/notion-sync/SKILL.md` — Reconciliation, `data/anki.tsv` export & Notion sync -> `notion-syncer`
* **Track F (`quiz-prep`):** `.agents/skills/quiz-prep/SKILL.md` — Progressive-disclosure Notability vector quiz PDFs (`TASK_F2` -> `quiz-hook-drafter`)
* **Quality & Pre-Notion Gates:** Run `./venv/bin/pytest`, `./venv/bin/pre-commit run --all-files` (Ruff, strict Mypy, Vulture across `src`, `tests`, and `tooling`), and `./venv/bin/python -m src.check_status --check` locally (CI runs headless with `MANDARIN_MEDIA_DIR` unmounted); pre-Notion chapter QA runs `./venv/bin/python -m src.pre_notion_audit --book <id> --chapter <N>`.
* **Developer Meta-QA (`tooling/`):** Run `./venv/bin/python -m tooling.breaker_harness` for standalone Breaker verdict/reproducer verification, or invoke Antigravity `run_workflow(ScriptPath="tooling/builder_breaker.py", Args={"goal": "...", "builder_model": "flash", "breaker_model": "pro"})` (never `python -m`) for bounded adversarial code review on complex engine PRs (skip for Notion MCP or interactive `quiz-prep` steps).
