# Mandarin NTNU Pipeline Orchestration & Agent Handbook

## 1. Explicit Process Naming & Discoverability

1. **Explicit Process Naming:** Never cite internal track letters alone (`Track A`, `Track B`, etc.) in plans, user replies, or subagent prompts. Always pair track labels with the explicit skill name and role:
   * **`pipeline-status`** — Pipeline Status Inspection & Next-Step Orchestration (`.agents/skills/pipeline-status/SKILL.md`, `src/check_status.py`)
   * **`textbook-vocab`** — Textbook Vocabulary OCR, Zhuyin Check, MOE Stroke URLs & 1-Level Decomposition (`.agents/skills/textbook-vocab/SKILL.md`, Track A: `TASK_A1`–`TASK_A2`)
   * **`handwriting-crop`** — Handwriting Practice PDF 600 DPI Rasterization, Auto `16x9` Box Cropping & Contact-Sheet QA (`.agents/skills/handwriting-crop/SKILL.md`, Track B: `TASK_B1`–`TASK_B3`)
   * **`notion-sync`** — Vocabulary–Handwriting Reconciliation, Anki TSV Export & Notion Cloud Batch Sync (`.agents/skills/notion-sync/SKILL.md`, Track C: `TASK_C1`–`TASK_C2` & Track D: `TASK_D1`–`TASK_D3`; pre-Notion audit `src/pre_notion_audit.py`)
   * **`quiz-prep`** — Vector Notability Quiz Practice Sheet Generation (`.agents/skills/quiz-prep/SKILL.md`, Track F: `TASK_F1`–`TASK_F4`; hook subagent `quiz-hook-drafter` for `TASK_F2`; strictly enforces visual selection marks on whiteboard photos)
2. **Human Discoverability:** Any script consolidating pipeline outputs must surface primary artifacts in its filename (e.g., `src/sync_vocabulary_and_anki.py`) and in the owning skill/subagent H1 and description. Always verify changes via deterministic local/CI gates (`./venv/bin/pre-commit run --all-files`, `./venv/bin/pytest`, `./venv/bin/python -m src.check_status --check`); for optional multi-agent adversarial review on non-trivial engine changes, use native `swarm` or Antigravity `run_workflow(ScriptPath="tooling/builder_breaker.py", Args={"goal": "...", "builder_model": "flash", "breaker_model": "pro"})` backed by `./venv/bin/python -m tooling.breaker_harness` (never run `tooling/builder_breaker.py` via `python -m`, and skip for interactive `quiz-prep` or Notion MCP calls).

---

## 2. Context Isolation & Delegation Boundary

1. **Main Agent Role:** In the main conversation, only inspect status (`src/check_status.py` / `.agents/skills/pipeline-status/SKILL.md`), coordinate interactive **`quiz-prep`** confirmation, and manage Git/PR state.
   * **Do NOT** load textbook scans, handwriting crops, `data/vocabulary.json`, batch JSON payloads, or Notion MCP responses into the main agent's context.
   * **Do NOT** read `textbook-vocab`, `handwriting-crop`, or `notion-sync` `SKILL.md` files in the main agent unless directly editing or auditing those skill docs.
2. **Mandatory Subagent Delegation:**
   * Delegate Track A (`vocab-extractor`), Track B (`handwriting-cropper`), Tracks C & D (`notion-syncer`), and Track F `TASK_F2` (`quiz-hook-drafter`) to their isolated subagents. Launch Track A and Track B **in parallel** when both are unblocked.
   * **Track F (`quiz-prep`) Main-Agent Exception:** The Main Agent inspects whiteboard targets (`TASK_F1`), displays the interactive confirmation widget (`TASK_F3`), and renders the final PDF (`TASK_F4`) while delegating semantic grouping and hook drafting (`TASK_F2`) to `quiz-hook-drafter`.
3. **Subagent Boundary:** Keep subagents only for vision/semantic judgment (`vocab-extractor`, `handwriting-cropper`, `quiz-hook-drafter`) or heavy MCP tool fan-out (`notion-syncer`). Never wrap purely deterministic local scripts in a dedicated subagent.
4. **Notion Completion Invariant:** A chapter is never `FULLY_INGESTED` until both **`TASK_D2`** (`src/audit_database.py`) and **`TASK_D3`** (`src/update_notion_status_page.py --existing-status-db` -> `Pipeline Status` DB `418ce150-ad87-80f9-a62c-e13e31bed755` + Status Page `402ce150-ad87-80a1-bd15-f371ad9a974a` + `check_status.py --mark-notion-synced`) succeed.

---

## 3. Subagent Routing, Model Selection & Handoff Contract

> **MANDATORY OVERRIDE:** Pass the exact `Model` enum below on every `invoke_subagent` call rather than defaulting to `"inherit"`.

| Process & Skill Name | Subagent | Antigravity `Model` **(MANDATORY)** | Claude Code `model` | Rationale |
| :--- | :--- | :--- | :--- | :--- |
| **`textbook-vocab`** (Track A) | `vocab-extractor` | `"pro"` *(or `"inherit"` if Pro/Opus)* | `"sonnet"` or `"opus"` | Dense Traditional Chinese table OCR and accurate 1-level decomposition. |
| **`handwriting-crop`** (Track B) | `handwriting-cropper` | `"flash"` *(`"pro"` if visual QA fails)* | `"haiku"` *(`"sonnet"` for debug)* | Deterministic `src/extract_handwriting.py` handles 600 DPI `16x9` cropping; escalate on stroke/density ambiguity. |
| **`notion-sync`** (Tracks C & D) | `notion-syncer` | `"flash"` | `"haiku"` | Deterministic `src/reconcile_and_batch.py` builds payloads; subagent runs 10-item MCP batches & audit. |
| **`quiz-prep`** (Track F: `TASK_F2`) | `quiz-hook-drafter` | `"flash"` *(`"pro"` for complex nuance)* | `"haiku"` *(`"sonnet"`)* | Known-vocab anchoring, semantic grouping & 1–3 word ASCII hooks in `scratch/quiz_spec.json`. |

**Mandatory 5-Bullet Handoff Payload:** Every subagent prompt must be self-contained and include:
1. **Target Book & Chapter(s)** (e.g., `Book 1-2, Chapter 10` / `1-2:10` or `Book 2-1, Chapter 1` / `2-1:1`)
2. **Process & Skill Reference** (explicit skill name/path + functional description + task IDs)
3. **Concrete Input & Output Paths** (discovered from `src/check_status.py`, e.g., PDF path -> `data/crops.json` / `data/vocabulary.json`)
4. **User Constraints / Overrides** (partial batch scope, dry-run, specific page/word overrides)
5. **Expected Return Summary** (compact counts, output paths, pass/fail audit status — never raw JSON dumps)

---

## 4. Git, Issue & PR Change Lifecycle

* **Textbook Volumes:** Book `1-1` = Chapters 1–5 (complete); Book `1-2` = Chapters 6–10 (active); future `1-3` or `2-1`.
* **Branch Names:** `ingest/{book_id}-ch{N}` (e.g., `ingest/1-2-ch10`), `engine/{topic}`, `data/{topic}`, `docs/{topic}`.
* **Commit Style:** `ingest({book_id}-ch{N}): <summary>`, `engine: <summary>`, `data: <summary>`, `docs: <summary>`.

### Gate 1: GitHub Issue Creation
Create an Issue using `--body-file` (adapted from `.github/ISSUE_TEMPLATE/ingest_vocabulary.md` or `engine_or_data_task.md`), assign `@me`, attach domain labels (`ingest`, `data`, `engine`, `documentation`, `enhancement`, `bug`), and immediately set native `type`:
```bash
gh issue create --title "<concise summary>" --body-file scratch/issue_body.md --assignee "@me" --label "<labels>"
gh api -X PATCH repos/adrian10d/mandarin-universe/issues/{issue_number} -f type=Task  # Task | Bug | Feature
```
* **Approval Gate:** Stop and share the Issue link for user acceptance **only** when proposing unrequested work or major architectural choices. When the user explicitly requests executing a well-defined task or chapter ingestion, proceed straight to branch and Draft PR creation.

### Gate 2: Branch, PR Continuity & Incremental Checkpoints
* **PR Continuity Invariant:** All repository changes must live on a pushed feature branch linked to an open GitHub PR (`Closes #{issue_number}`) synchronized before ending any turn. Follow `.github/PULL_REQUEST_TEMPLATE.md` for `### Task Checklist` (`- [x]` **only** at 100% `N/N` completion) and `### Additional Changes` (any side fixes outside the Issue's 1:1 scope).
* **Draft PR Timing:** For multi-step `ingest/*` chapter work, create an initial empty commit, push, and open a **Draft PR** immediately before edits so incremental `k/N` checkpoints are visible as notes/vocab arrive (`git commit --allow-empty` + `gh pr create --draft ...`). For focused single-session PRs, open the Draft PR with or right after creating the branch.
* Whenever progress occurs, commit, push (`git push origin <branch>`), update the PR description (`gh pr edit <pr_number> --body-file ...`), and include the clickable PR link in your reply.

### Gate 3: Merge, Local Sync & Parity Verification
1. Before marking ready (`gh pr ready`), regenerate and verify live status & doc parity (or run `--check` in headless environments):
   ```bash
   ./venv/bin/python -m src.check_status          # updates ingestion_status.json + root README.md
   ./venv/bin/pytest tests/test_doc_parity.py tests/test_doc_command_paths.py
   ```
   Update `CLAUDE.md`, `AGENTS.md`, or `.agents/skills/` if any workflow changed.
2. When all checklist items are `[x]` and CI passes, squash-merge (`gh pr merge <pr_number> --squash --delete-branch`), then sync local `main`:
   ```bash
   git checkout main && git pull --ff-only origin main && git fetch --prune
   ```
