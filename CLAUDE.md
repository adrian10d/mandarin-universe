# Mandarin NTNU — Assistant Guide (`CLAUDE.md`)

This repository automates the Mandarin learning workflow for the **NTNU Course in Contemporary Chinese** (Vols. 1–2). It handles textbook OCR ingestion, student handwriting box cropping, Notion knowledge graph page generation, and Anki study flashcard exports.

---

## 1. Quick CLI Commands

```bash
# Pipeline status & next unblocked actions
python3 -m src.check_status
python3 -m src.check_status --chapter 8

# Vocabulary & handwriting reconciliation + Anki TSV auto-export (Tracks C & D payload builder)
python3 -m src.reconcile_and_batch --chapter 8

# Standalone deterministic vocabulary sort & Anki flashcard TSV regeneration
python3 -m src.sync_vocabulary_and_anki

# Run unit & integration tests
pytest

# Extract student handwriting character boxes from class note PDF (Track B)
python3 -m src.extract_handwriting \
  --pdf "class-notes/chapter-8/Note.pdf" \
  --layout 16_ROW \
  --words-json scratch/words.json \
  --out-dir "class-notes/my-writing/chapter-8"

# Render or regenerate per-chapter visual QA contact sheet (Track B)
python3 -m src.render_contact_sheet --chapter 8

# Pre-Notion visual + golden oracle verification gate (or validate Breaker verdict JSON)
python3 -m src.verify_harness --chapter 8

# Notion database integrity audit
python3 -m src.audit_database scratch/existing_db.json
```

---

## 2. Architecture & Skills Inventory

Detailed step-by-step instructions and invariants live inside `.agents/skills/`:

* **[`pipeline-status`](.agents/skills/pipeline-status/SKILL.md):** Orchestrator and state machine across all 10 chapters. Evaluates unblocked tasks and chapter lifecycles (`src/check_status.py`).
* **[`textbook-vocab`](.agents/skills/textbook-vocab/SKILL.md) (Track A):** Scans textbook vocabulary tables, verifies Zhuyin tone diacritics (`src/extract_book_vocab.py`), generates MOE stroke order links, and builds 1-level radical/component building blocks.
* **[`handwriting-crop`](.agents/skills/handwriting-crop/SKILL.md) (Track B):** 600 DPI rasterization of student worksheets, 15-row/16-row grid calibration, mandatory +70px padding, 380px height normalization (`src/extract_handwriting.py`), and 1-shot PNG contact-sheet visual QA (`src/render_contact_sheet.py`).
* **[`notion-sync`](.agents/skills/notion-sync/SKILL.md) (Tracks C & D — Reconciliation, Anki TSV Export & Notion Cloud Sync):** Runs the pre-Notion QA and golden differential gate (`src/verify_harness.py`), reconciles dates into `data/vocabulary.json`, automatically exports the 4-column `data/anki.tsv` flashcard deck (Hanzi, numbered Pinyin, English, `Chapter_{N}` tag; also runnable standalone via `src/sync_vocabulary_and_anki.py`), prepares deterministic Notion MCP payloads (`src/reconcile_and_batch.py`, Tiers 3 $\rightarrow$ 2 $\rightarrow$ 1), attaches handwriting images in 10-item batches (`src/upload_batch.py`), and audits database integrity (`src/audit_database.py`, `src/update_notion_status_page.py`).
* **[`quiz-prep`](.agents/skills/quiz-prep/SKILL.md) (Track F):** Generates 100% vector Notability handwriting quiz sheets (`src/lookup_quiz_words.py`, `src/generate_quiz_pdf.py`).
* **Builder/Breaker Verification Workflow (`workflows/builder_breaker.py`):** Antigravity `run_workflow` script pairing implementation Builder and isolated adversarial Breaker governed by `src/models.py` (`BreakerVerdict`) and `src/verify_harness.py`.

---

## 3. Key Invariants & Rules

1. **Clean Git Tracking:** Never commit binary files (`*.pdf`, `*.jpg`, `*.png`). They are excluded by `.gitignore` and reside locally in `class-notes/` and `vocabulary/book-scans/`.
2. **Data Directory Architecture:**
   - `data/static/dictionary.jsonl`: Immutable 9.5k character reference dictionary (MakeMeAHanzi stroke counts & etymologies).
   - `data/vocabulary.json`: Canonical syllabus curriculum store (Chapters 1..15, learning dates, handwriting crops, POS), validated by `src/models.py`.
   - `data/components.json`: Warehouse of unlearned building blocks (radicals, components, sub-characters).
   - `data/anki.tsv`: Automatically synchronized 4-column flashcard export in lockstep with `vocabulary.json` (`save_vocabulary()` in `src/shared.py` and `src/sync_vocabulary_and_anki.py`, with Pinyin conversion in `src/pinyin.py`).
3. **Queue Protection:** Only learned syllabus items with non-empty `Timestamp` (`YYYY-MM-DD`) are exported to Anki. Unlearned radicals, components, and single characters remain excluded in `components.json`.
4. **Subagent & Process Contracts:** Consult [`.agents/rules/AGENTS.md`](.agents/rules/AGENTS.md) for context isolation, subagent justification boundaries (never wrap deterministic Python scripts in standalone subagents), and human-discoverable script/skill naming rules.
5. **Quiz Marking Invariant (Track F):** When identifying quiz words from a classroom whiteboard photo or slide, if visual selection marks (e.g. red/colored check marks, circles, stars) are present on ANY items, ONLY the marked characters/words are extracted down the line. Unmarked items or crossed-out boxes are strictly excluded.
6. **Documentation & README Parity Invariant:** Never allow documentation to lag behind the current development stage. Whenever chapters graduate, tasks progress, metrics change, or engine updates occur, the agent must proactively audit and update all project documentation (root `README.md` badges/tables, `status/README.md` matrix/notes, and `.agents/` rules/skills) before concluding the task or synchronizing the PR.

---

## 4. Git Workflow, Branching & 3-Gate Change Lifecycle

To ensure clean history and effortless discovery across textbook volumes (`1-1`, `1-2`, `1-3`, `2-1`, etc.):

* **Branch Naming:**
  * `ingest/{book_id}-ch{chapter_number}` — Chapter ingestion milestones (e.g., `ingest/1-2-ch9`, `ingest/1-2-ch10`).
  * `data/{topic}` — Curriculum content/vocabulary fixes (e.g., `data/canguan-pinyin`).
  * `engine/{topic}` — Tooling, scripts, subagents, and CI/CD upgrades (e.g., `engine/consolidate-anki-export`).
* **Commit Messages:**
  * `ingest({book_id}-ch{chapter_number}): <summary>` — Chapter curriculum milestones (e.g., `ingest(1-2-ch9): extract textbook vocabulary`).
  * `data: <summary>` or `data({book_id}-ch{chapter_number}): <summary>` — Content/vocabulary corrections.
  * `engine: <summary>` or `fix(engine): <summary>` — Script, prompt, or test improvements.
  * `docs: <summary>` — Documentation updates.
* **3-Gate Change Lifecycle (Issues & Pull Requests):**
  1. **Gate 1 — Issue Creation & Full Metadata:** Create a brief GitHub Issue (`Summary`, `Scope`, `* **Branch:** [...]`) with all 4 metadata fields set in the same turn: native GitHub Issue **Type** (`Task`, `Bug`, or `Feature` via `gh api -X PATCH repos/adrian10d/mandarin-universe/issues/{id} -f type=Task`), **Labels** (`ingest`, `data`, `engine`, `enhancement`, `documentation`, `bug`), **Assignee** (`@me`), and **Branch Link**. Wait for user acceptance before touching code.
  2. **Gate 2 — Branch + Empty-Commit Draft PR Initialization:** Create the branch, push an initial empty commit (`git commit --allow-empty`), and open the **Draft PR** (`gh pr create --draft --assignee "@me" --label ...`) with unchecked `- [ ]` tasks matching the Issue scope 1:1. Any side fixes or session-discovered rule updates MUST be placed in a separate section below `---` under `### Additional Changes (Engine, Tooling, Skills & Documentation)`—never mixed into the main checklist.
  3. **Gate 3 — Execute, Sync PR & Post-Merge Local Sync:**
     * **Strict Completion Invariant:** A stage MUST remain unchecked (`- [ ]`) with its count updated until 100% complete (`{N}/{N}`); never mark `[x]` on partial counts.
     * **Mandatory PR Continuity Invariant (Everything in a PR):** Everything done by the assistant must ALWAYS be reflected in an open GitHub PR. Never leave completed tasks or changes sitting only in local commits or uncommitted files without pushing to `origin` and synchronizing the PR description and checklist.
     * **Squash Merge & Mandatory Post-Merge Local Sync:** Always merge PRs using **squash merge** (`gh pr merge <pr_number> --squash --delete-branch`). Immediately after merging into `main`, switch to `main`, pull the latest remote state (`git checkout main && git pull --ff-only origin main && git fetch --prune`), delete the local merged branch if still present (`git branch -D <branch>`), and verify `git status -sb` shows a clean `## main...origin/main`.
