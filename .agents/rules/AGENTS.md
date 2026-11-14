# Mandarin NTNU Pipeline Orchestration & Context Isolation Rules

## 1. Explicit Process Naming & Human Discoverability Convention

1. **Explicit Process Naming:** Whenever referring to pipeline stages, tasks, or skills (in user responses, plans, or subagent prompts), **never** rely solely on internal track letters (`Track A`, `Track B`, etc.). Always pair any track shorthand with the **explicit skill name and functional description** so future pipeline changes never point to the wrong process:
   * **`pipeline-status`** — Pipeline Status Inspection & Task Orchestration (`.agents/skills/pipeline-status/SKILL.md`)
   * **`textbook-vocab`** — Textbook Vocabulary OCR, MOE Stroke URLs & 1-Level Character Decomposition (`.agents/skills/textbook-vocab/SKILL.md`, currently Track A: `TASK_A1`–`TASK_A5`)
   * **`handwriting-crop`** — Handwriting Practice PDF 600 DPI Rasterization, Auto `16x9` Square Detection & Box Cropping (`.agents/skills/handwriting-crop/SKILL.md`, `src/extract_handwriting.py`, `src/render_contact_sheet.py`, currently Track B: `TASK_B1`–`TASK_B9`)
   * **`notion-sync`** — Vocabulary–Handwriting Reconciliation, Anki TSV Export & Notion Cloud Batch Synchronization (`.agents/skills/notion-sync/SKILL.md`, currently Track C: `TASK_C1`–`TASK_C4` & Track D: `TASK_D1`–`TASK_D6`; pre-Notion visual/golden audit via `src/verify_harness.py`; standalone Anki/vocab sync via `src/sync_vocabulary_and_anki.py`)
   * **`quiz-prep`** — Handwriting Quiz Practice Sheet Generation (`.agents/skills/quiz-prep/SKILL.md`, currently Track F: `TASK_F1`–`TASK_F4`; subagent `quiz-hook-drafter` for `TASK_F2`; strictly enforces visual selection mark filtering on input photos)

2. **Human Discoverability Rule (Self-Documenting Titles & Script Names):**
   * Whenever a pipeline output or capability is consolidated into an existing script, skill, or subagent, **surface all primary output artifacts directly in the script filename** (e.g., `src/sync_vocabulary_and_anki.py`) and **in the H1 title and frontmatter description** of the owning skill and subagent. A human browsing the directory tree must immediately see where each artifact (e.g., Anki TSV, Notion cards, quiz PDFs) is updated without grepping the codebase.

---

## 2. Strict Context Isolation & Subagent Justification Boundary

To prevent the main conversation context from bloating and compacting during pipeline runs:

1. **The Main Agent is Strictly the Big-Picture Orchestrator:**
   * In the main conversation, only read `.agents/skills/pipeline-status/SKILL.md` and run `src/check_status.py`, or coordinate interactive user hook confirmation for Track F quiz prep.
   * **Do NOT** read `textbook-vocab/SKILL.md`, `handwriting-crop/SKILL.md`, or `notion-sync/SKILL.md` in the main agent, unless the user explicitly asks to edit or audit those skill files themselves.
   * **Do NOT** load textbook scan PDFs, cropped handwriting images, `data/vocabulary.json`, `mcp_*.json` batch payloads, or Notion MCP create/update responses into the main agent's context.

2. **Mandatory Subagent Delegation for Pipeline Execution:**
   * Always delegate execution of individual pipeline stages to an isolated subagent (using the specialist agent definition in `.agents/agents/<name>.md`, or spawning a general subagent/task instructed to read the specialist agent/skill file in its own disposable context).
   * When both **`textbook-vocab`** (Textbook Vocabulary OCR & Decomposition, Track A) and **`handwriting-crop`** (Handwriting Practice PDF Cropping, Track B) are unblocked for a chapter, launch both subagents **in parallel**.

3. **Subagent vs. Deterministic Script Boundary Rule:**
   * **Create or keep a specialist subagent ONLY when** a stage requires:
     1. Multimodal vision or semantic LLM judgment (`vocab-extractor`, `handwriting-cropper` worksheet transcription & contact-sheet QA, `quiz-hook-drafter`), OR
     2. Multi-step MCP tool orchestration that produces large intermediate JSON payloads (`notion-syncer`).
   * **Never wrap a 100% deterministic local Python script in a standalone subagent or skill** — fold its execution into the adjacent pipeline step (`save_vocabulary()` / `src/reconcile_and_batch.py`) and expose a clearly named CLI script in `src/`.

4. **Notion Full Ingestion Completion Invariant (`TASK_D6`):**
   * A chapter is **never** considered complete or marked fully ingested in Track D until both **`TASK_D5`** (post-sync database integrity audit via `src/audit_database.py`) AND **`TASK_D6`** (updating the live Notion Status Dashboard page `402ce150-ad87-80a1-bd15-f371ad9a974a` via `src/update_notion_status_page.py` + `notion-update-page`) have successfully completed.

---

## 3. Subagent Routing, Model Selection & Handoff Contract

### A. Routing & Model Selection Matrix (MANDATORY OVERRIDE)

> **CRITICAL RULE FOR SUBAGENT MODEL SELECTION:**
> When calling `invoke_subagent`, this table acts as an **explicit user mandate** overriding the tool's default `"inherit"` behavior. You **MUST** pass the exact `Model` enum value specified below for your runtime so mechanical tasks do not waste high-reasoning quota and vision tasks never run on lightweight models:

| Process & Skill Name | Specialist Subagent (`.agents/agents/`) | Antigravity `Model` Arg **(MANDATORY)** | Claude Code `model` Arg | Rationale |
| :--- | :--- | :--- | :--- | :--- |
| **`textbook-vocab`**: Textbook Vocabulary OCR & 1-Level Character Decomposition (Track A) | `vocab-extractor` | `"pro"` *(or `"inherit"` if parent is Pro/Opus)* | `"sonnet"` or `"opus"` | Requires high multimodal vision accuracy for dense Traditional Chinese scan tables and accurate radical/component decomposition. |
| **`handwriting-crop`**: Handwriting Practice PDF Cropping & Auto Grid Extraction (Track B) | `handwriting-cropper` | `"flash"` *(use `"pro"` only if visual debugging is needed)* | `"haiku"` *(or `"sonnet"` for debugging)* | `extract_handwriting.py` handles 600 DPI rasterization, automatic `16x9` square detection, proportional 70px padding, and 380px resize deterministically; upgrade only for dense stroke/transcription ambiguity. |
| **`notion-sync`**: Vocabulary–Handwriting Reconciliation, Anki TSV Export & Notion Cloud Batch Sync (Tracks C & D) | `notion-syncer` | `"flash"` | `"haiku"` | `reconcile_and_batch.py` syncs dates, auto-exports `data/anki.tsv`, and pre-builds deterministic JSON payloads; the subagent performs mechanical 10-item batch MCP calls and runs `audit_database.py`. |
| **`quiz-prep`**: Handwriting Quiz Mental Hook Drafting & Semantic Grouping (Track F: `TASK_F2`) | `quiz-hook-drafter` | `"flash"` *(or `"pro"` for complex semantic nuance)* | `"haiku"` *(or `"sonnet"`)* | Inspects known vocabulary and drafts super-short 1–3 word mental hooks and stroke-ordered groups in `scratch/quiz_spec.json`; Main Agent handles interactive HTML widget confirmation and final vector PDF render. |

### B. Mandatory Handoff Payload (Subagent Prompt Contract)

Because subagents start with a fresh, isolated context window and **do not** see the Main Agent's conversation history, the Main Agent **must** pass a complete, self-contained prompt whenever invoking a subagent:

1. **Target Chapter(s):** Explicit chapter number(s) to process (e.g., `Chapter 8`).
2. **Process & Skill Reference:** Both the explicit skill name/path and functional description alongside any track label (e.g., *"Execute `handwriting-crop` (`.agents/skills/handwriting-crop/SKILL.md`) — Handwriting Practice PDF 600 DPI Rasterization, Auto Square Detection & Box Cropping (Track B: `TASK_B2`–`TASK_B9`)"*).
3. **Concrete Input & Output Paths (from `check_status.py`):** Exact input file paths discovered by `check_status.py` (e.g., `vocabulary/book-scans/vocabulary-chapter-9.pdf` or `class-notes/chapter-8/*.pdf`) and expected target outputs (e.g., `class-notes/my-writing/chapter-8/manifest.json`).
4. **User Constraints / Overrides:** Any chapter-specific instructions or flags mentioned by the user (e.g., dry-run mode, specific page offsets, or specific characters to re-crop).
5. **Expected Return Summary:** Instruct the subagent to return only a compact status summary (counts, output paths, audit pass/fail, and any anomalies) without dumping raw JSON payloads or OCR tables.

---

## 4. Git, Branching, Issue & PR Change Lifecycle

### A. Textbook Volume Mapping
* **Book `1-1`:** Lessons / Chapters 1–5 (Fully ingested)
* **Book `1-2`:** Lessons / Chapters 6–10 (CURRENT ACTIVE BOOK; Chapters 6–9 ingested, Chapter 10 active)
* **Future Books:** Anticipated as either `1-3` or `2-1` (migration managed via dedicated Issue & PR).

### B. Gate 1 — Issue Creation & Complete Metadata Contract
Issues serve as concise, high-level trackers (never hardcode brittle file paths, arbitrary "milestone" headers, or micro-task checklists in issue descriptions). Every GitHub issue **MUST** be created with all 4 metadata fields set in the **same turn** before reporting back to the user for acceptance:
* **Templates:** `.github/ISSUE_TEMPLATE/ingest_vocabulary.md` (for chapter ingestion) or `.github/ISSUE_TEMPLATE/engine_or_data_task.md` (for engine, data, or documentation changes).
* **Mandatory Metadata on Every Issue (Zero-Roundtrip Creation):**
  1. **Native Issue Type:** Must be set to `Task`, `Bug`, or `Feature` immediately after creation via the GitHub API (`gh api -X PATCH repos/adrian10d/mandarin-universe/issues/{issue_number} -f type=Task`).
  2. **Labels:** Must include relevant domain/category labels (`ingest`, `data`, `engine`, `enhancement`, `documentation`, `bug`).
  3. **Assignee:** Always assign to `@me` (`adrian10d`).
  4. **Branch Link in Body:** Always link to the target branch URL (`* **Branch:** [<branch>](https://github.com/adrian10d/mandarin-universe/tree/<branch>)`).
* **CLI Commands:**
  ```bash
  # Chapter Ingestion Issue
  gh issue create --title "Ingest vocabulary - textbook 1-2 chapter: 9" --template ingest_vocabulary.md --assignee "@me" --label "ingest,enhancement"
  gh api -X PATCH repos/adrian10d/mandarin-universe/issues/{issue_number} -f type=Task

  # Engine / Data / Docs Issue
  gh issue create --title "<concise summary>" --body-file scratch/issue_body.md --assignee "@me" --label "engine,enhancement"
  gh api -X PATCH repos/adrian10d/mandarin-universe/issues/{issue_number} -f type=Task
  ```
* **Approval Gate:** When proposing a new change via a GitHub Issue, **stop and report the Issue link for user acceptance** before creating the branch or modifying repository files.

### C. Gate 2 & Gate 3 — Branch, Draft PR, Execution & Post-Merge Sync
1. **Branch Naming:** `ingest/{book_id}-ch{chapter_number}` (e.g., `ingest/1-2-ch9`), `data/{topic}`, `engine/{topic}`, `docs/{topic}`.
2. **Gate 2 — Immediate Draft PR (Before Code Edits):**
   * Once the Issue is accepted, create the branch, push an initial empty commit (`git commit --allow-empty -m "<prefix>: initialize branch for #<issue_id>"`) so the branch exists on `origin` and resolves the Issue's branch link, and immediately open a **Draft PR** (`--assignee "@me"` and matching `--label`) with all checklist items initially unchecked (`- [ ]`):
     ```bash
     git checkout -b engine/{topic}
     git commit --allow-empty -m "engine: initialize branch for #{issue_number}"
     git push -u origin engine/{topic}
     gh pr create --draft --title "<title>" --body-file scratch/pr_body.md --assignee "@me" --label "engine,enhancement"
     ```
3. **Universal 1:1 Issue-to-Checklist Rule & `### Additional Changes` Separation:**
   * **Main Checklist Scope Invariant (All PR Types):** Keep the main `### Task Checklist` / `### Ingestion Checklist` strictly 1:1 with the linked Issue's scope items. **Never** mix opportunistic fixes, rule updates, or side tasks into the main checklist bullets.
   * **Separate `### Additional Changes` Section:** Whenever any PR branch (whether `ingest/*`, `engine/*`, or `data/*`) includes changes outside the linked Issue's core objectives, document them in a separate section below `---` under `### Additional Changes (Engine, Tooling, Skills & Documentation)`.
   * **Ingestion Checklist Progression:** For chapter ingestion PRs, Stage 1 sets the bold benchmark target goal (e.g., `**30** extracted`), and Stages 2–5 track intermediate states using fixed-width tags `` ` 0/30 ` ``: Vocab (1) $\rightarrow$ Handwriting Crops (2) $\rightarrow$ Date Reconciliation (3) $\rightarrow$ Anki Export (4, auto-exported in Step 3 via `reconcile_and_batch.py` / `sync_vocabulary_and_anki.py`) $\rightarrow$ Notion Cloud Sync (5) $\rightarrow$ Database Audit (6) $\rightarrow$ Status Dashboard (7).
   * **Strict Completion Invariant:** A checklist task (`- [ ]`) **MUST NEVER** be marked completed (`- [x]`) if ANY items are missing or pending (e.g., `14/30` cropped **MUST** remain unchecked `- [ ]` until 100% (`30/30`) are completed). Only 100% full completion ($N/N$) earns `[x]`.
4. **Commits:** `ingest({book_id}-ch{chapter_number}): <summary>`, `data: <summary>`, `engine: <summary>`, `docs: <summary>`.
5. **Squash Merge & Post-Merge Local Workspace Sync Invariant:**
   * **Always Use Squash Merge (`--squash`):** When all checklist stages show `[x]`, any additional changes are documented, and CI passes, mark the PR ready for review (`gh pr ready`) and **squash-merge** into `main` (`gh pr merge <pr_number> --squash --delete-branch`), which automatically closes the linked Issue via `Closes #{issue_id}` and keeps `main` history linear with one commit per PR.
   * **Mandatory Post-Merge Local Sync:** Immediately after squash-merging any PR into `main`, the agent **MUST** synchronize the local workspace with `origin/main` and prune merged branches so local state never drifts behind remote:
     ```bash
     git checkout main
     git pull --ff-only origin main
     git fetch --prune
     git branch -D <merged_branch> # if still present locally after squash merge
     git status -sb                # verify clean '## main...origin/main'
     ```

### D. Mandatory PR Continuity Invariant (Everything Must Be in a PR)

1. **Zero Local-Only Work (PR Invariant):**
   * **Everything you do must always be captured in a GitHub Pull Request.** No feature, ingestion task, crop update, bug fix, engine tweak, or documentation edit is considered done while sitting only in uncommitted local changes or in a local-only branch.
   * Every branch must have an associated PR on GitHub (opened immediately as draft upon branch creation).
   * Any new changes made must be committed, pushed to the remote branch, and appended/reflected in the open PR immediately.

2. **Continuous PR Synchronization:**
   * Whenever progress is made (e.g. intermediate pipeline tracks complete, task checklists progress, or unexpected fixes occur), the agent must:
     1. Stage and commit the changes with conventional commit messages.
     2. Push the commits to `origin <branch>`.
     3. Update the GitHub PR description (`gh pr edit <pr_number> --body ...`) to reflect the latest checklist status (`- [ ]` / `- [x]`), intermediate counts, and any additional changes.
   * **Never conclude a turn or inform the user that work is completed without having pushed the commits and synchronized the PR.**

3. **Traceability in Responses:**
   * Always surface the clickable GitHub PR link in chat responses whenever a task or pipeline stage is completed so the user can immediately review the latest PR state on GitHub.

### E. Mandatory Documentation Synchronization Invariant (Docs & README Parity)

1. **Continuous Documentation Parity Rule:**
   * **Never allow documentation to lag behind development.** Whenever pipeline stages progress, chapters graduate, metrics change, or engine/tooling updates are made, the agent MUST proactively audit and update all relevant documentation across the repository:
     - **Root `README.md`:** 
       - Update shields/badges: Ingested Chapters (`X / 10`), Anki Deck card count (`data/anki.tsv` line count), Syllabus Vocabulary count (`data/vocabulary.json` item count).
       - Update `Curriculum Status` text and `Chapter Ingestion Matrix` table with latest completion states.
       - Update `Architecture & Data Layout` comment counts (`data/vocabulary.json`, `data/components.json`).
     - **Status Dashboard Ledger (`status/README.md`):**
       - Update the chapter ingestion status matrix table.
       - Update the narrative `[!NOTE]` block describing the current active milestone state, word counts, and verified metrics.
     - **Agent Rules & Skills (`.agents/rules/AGENTS.md`, `CLAUDE.md`, `.agents/skills/*/SKILL.md`):**
       - If any workflows, scripts, invariants, or conventions are modified or added, reflect them immediately in rules and skill documentation.

2. **Pre-Completion Parity Verification Checklist:**
   * Before committing, pushing, or concluding a turn where state or code changed:
     1. Are the counts in `README.md` badges and tables 100% identical to `data/vocabulary.json`, `data/anki.tsv`, and `status/ledger.json`?
     2. Is `status/README.md` narrative and table completely up-to-date?
     3. Are all documentation edits committed, pushed, and documented under `### Additional Changes (Engine, Tooling, Skills & Documentation)` in the active PR?
