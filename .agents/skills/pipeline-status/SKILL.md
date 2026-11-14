---
name: pipeline-status
description: >-
  Inspects Mandarin NTNU ingestion pipeline status, checks chapter readiness against
  the project task catalog (references/TASKS.md), runs the status inspector and orchestration
  script (scripts/check_status.py), and identifies unblocked next steps across Track A (Textbook OCR),
  Track B (Handwriting grid crops), Track C (Reconciliation), Track D (Notion sync), and Track E
  (Anki export). Use when the user asks about pipeline status, what tasks are ready to run,
  or what the next step is for any chapter.
---

# Mandarin NTNU Pipeline Status & Orchestrator

This skill manages and inspects the multi-track ingestion pipeline for Mandarin NTNU. It evaluates the workspace state against the project task catalog, identifies blocked vs unblocked tasks, and routes execution to the specialized child skills.

---

## 1. Quick Inspection Commands

To inspect the global status across all chapters and see immediate pending actions:
```bash
python3 .agents/skills/pipeline-status/scripts/check_status.py
```

To drill down into a specific chapter (e.g., Chapter 5) and get an exact list of unblocked steps:
```bash
python3 .agents/skills/pipeline-status/scripts/check_status.py --chapter 5
```

For programmatic / tool consumption (JSON output):
```bash
python3 .agents/skills/pipeline-status/scripts/check_status.py --chapter 5 --json
```

---

## 2. Pipeline Architecture & Independent Tracks

The ingestion pipeline decouples data entry into two independent tracks that converge at reconciliation:

```
[ Track A: Textbook Vocabulary ]               [ Track B: Handwriting Practice ]
  (Triggered by Book Scans)                      (Triggered by Class Notes)
           │                                                  │
   A1. Book Scan Deposit                             B1. Notes PDF Deposit
           │                                                  │
   A2. Vocab OCR & Table Parse                       B2. Note Metadata Parse
           │                                                  │
   A3. MOE Stroke URL Build                          B3. 600 DPI Rasterization
           │                                                  │
   A4. Building Block Decomp                         B4. Grid Calibration
           │                                                  │
   A5. Master List Base Sync                         B5. Padded Box Cropping
           │                                                  │
           │                                         B6. 380px Height Resize
           │                                                  │
           │                                         B7. Manifest Generation
           │                                                  │
           └───────────────────────┬──────────────────────────┘
                                   │
                   [ Track C: Reconciliation & Sync ]
                     C1. Vocab-Handwriting Match
                     C2. Non-Handwriting Phrase Pass
                     C3. Timestamp Synchronization
                     C4. Card Graduation Detection
                                   │
                   ┌───────────────┴───────────────┐
                   ▼                               ▼
       [ Track D: Notion Sync ]         [ Track E: Anki Export ]
        D1. Existing DB Snapshot         E1. Accented Pinyin Tokenize
        D2. Bottom-Up Page Seeding       E2. Queue Protection Filter
        D3. Card Graduation Update       E3. 4-Column TSV Export
        D4. 10-Item Batch CDN Upload     E4. User Anki Import
        D5. Database Integrity Audit
        D6. Status Dashboard Update
```

* **Track A (`textbook-vocab` — Textbook Vocabulary OCR & Decomposition):** Scans $\rightarrow$ OCR $\rightarrow$ Stroke URLs $\rightarrow$ 1-Level Building Blocks $\rightarrow$ Vocabulary Data Store (`data/vocabulary.json`, `data/components.json`).
* **Track B (`handwriting-crop` — Handwriting Practice PDF Cropping):** Notes PDFs $\rightarrow$ 600 DPI Rasterization $\rightarrow$ Padded Grid Cropping (70px padding) $\rightarrow$ 380px standardized resize (`class-notes/my-writing/chapter-{N}/`).
* **Track C (`notion-sync` — Vocabulary–Handwriting Reconciliation):** Merges Track A vocabulary with Track B cropped characters and populates class session dates (`YYYY-MM-DD`).
* **Track D (`notion-sync` — Notion Cloud Batch Sync & Audit):** Deduplicates against live database snapshot, seeds bottom-up knowledge graph pages, graduates cards, and uploads handwriting images via safe 10-item batches.
* **Track E (`anki-export` — Anki 4-Column TSV Export):** Generates 4-column TSV (`data/anki.tsv`) with syllable-based numbered Pinyin and protected queues.
* **Track F (`quiz-prep` — Handwriting Quiz Practice Sheet Generation):** Extracts quiz target words from whiteboard photos, delegates to `quiz-hook-drafter` to anchor against known vocab and draft super-short (1–3 word) mental hooks ordered by stroke count, presents an interactive HTML hook editor, and renders 100% vector Notability PDFs (`quizes/chapter {N} quiz {M}.pdf`).

For complete task definitions, invariants, and DAG contracts, consult [`references/TASKS.md`](./references/TASKS.md).

---

## 3. Chapter Lifecycle State Machine

`scripts/check_status.py` evaluates each chapter into one of 7 canonical states:

1. **`INPUTS_READY_PENDING_EXTRACTION`**: Raw inputs exist (`vocabulary-chapter-{N}.pdf` without extracted `master_list.json` entries, or `class-notes/chapter-{N}/*.pdf` without cropped `my-writing` images), awaiting `TASK_A2` or `TASK_B2`.
2. **`BOOK_SCAN_FIRST_PENDING_HANDWRITING`**: Textbook vocabulary has been extracted into `master_list.json` (`TASK_A2` complete), but handwriting practice sheets (`TASK_B1`) have not yet been deposited.
3. **`HANDWRITING_FIRST_PENDING_BOOK_SCAN`**: Class note PDFs have been cropped and normalized into `my-writing/` (`TASK_B2` complete), but the textbook scan (`TASK_A1`) has not yet arrived.
4. **`READY_FOR_RECONCILIATION`**: Both extracted vocabulary and handwriting crops exist on disk; awaiting matching and learning date synchronization (`TASK_C1`).
5. **`PARTIALLY_INGESTED_AWAITING_MORE_NOTES`**: Multi-batch chapter where current class note PDFs are reconciled, synced to Notion, and exported to Anki, while remaining unwritten chapter words await future class session notes.
6. **`READY_FOR_SYNC`**: Local reconciliation (`TASK_C1`) is complete for all chapter items; awaiting Notion batch upload/audit (`TASK_D1`–`TASK_D6`) or Anki TSV export (`TASK_E3`).
7. **`FULLY_INGESTED`**: All vocabulary, handwriting crops, Notion cards (`--mark-notion-synced`), and Anki study tags are complete.

---

## 4. Execution Routing to Isolated Specialist Subagents

> [!IMPORTANT]
> **Context Isolation Rule:** The Main Agent acts strictly as the **Big-Picture Pipeline Orchestrator**. Never execute OCR parsing, handwriting cropping, or Notion batch uploads directly in the main conversation context. Always delegate unblocked stages to an isolated subagent (using the specialist agent definition from `.agents/agents/<name>.md`, or spawning a general subagent instructed to read the target skill inside its disposable context).

When `check_status.py` identifies unblocked actions, dispatch the corresponding specialist subagent:

### 1. Textbook Vocabulary Extraction & 1-Level Character Decomposition (`textbook-vocab` skill — Track A: `TASK_A1`–`TASK_A5`)
* **Specialist Subagent:** [`vocab-extractor`](../../agents/vocab-extractor.md) (**MANDATORY** `Model: "pro"` or `"inherit"` in Antigravity; `model: "sonnet"`/`"opus"` in Claude)
* **Authoritative Skill:** [`.agents/skills/textbook-vocab/SKILL.md`](../textbook-vocab/SKILL.md)
* **Process Scope:** Multimodal OCR parsing of scanned textbook vocabulary tables (`vocabulary/book-scans/`), formatting records and cross-checking Zhuyin tones via `scripts/extract_book_vocab.py`, 1-level radical/component decomposition via `data/static/dictionary.jsonl`, and synchronizing `data/vocabulary.json` & `data/components.json`.

### 2. Handwriting Practice PDF Cropping & Grid Normalization (`handwriting-crop` skill — Track B: `TASK_B1`–`TASK_B7`)
* **Specialist Subagent:** [`handwriting-cropper`](../../agents/handwriting-cropper.md) (**MANDATORY** `Model: "flash"` for standard extraction, or `"pro"` if visual grid calibration is required; `model: "haiku"`/`"sonnet"` in Claude)
* **Authoritative Skill:** [`.agents/skills/handwriting-crop/SKILL.md`](../handwriting-crop/SKILL.md)
* **Process Scope:** 600 DPI PDF rasterization, `15_ROW` vs `16_ROW` grid calibration, 70px padded character box cropping, 380px height normalization, and generating `class-notes/my-writing/chapter-{N}/manifest.json` (`scripts/extract_handwriting.py`).
* **Parallelism Note:** If both `textbook-vocab` (Track A) and `handwriting-crop` (Track B) are unblocked for a chapter, launch `vocab-extractor` and `handwriting-cropper` **in parallel**.

### 3. Vocabulary–Handwriting Reconciliation & Notion Cloud Batch Synchronization (`notion-sync` skill — Tracks C & D: `TASK_C1`–`TASK_C4`, `TASK_D1`–`TASK_D6`)
* **Specialist Subagent:** [`notion-syncer`](../../agents/notion-syncer.md) (**MANDATORY** `Model: "flash"` in Antigravity; `model: "haiku"` in Claude)
* **Authoritative Skill:** [`.agents/skills/notion-sync/SKILL.md`](../notion-sync/SKILL.md)
* **Process Scope:**
  * **Reconciliation (`TASK_C1`–`TASK_C4`):** Matching extracted textbook vocabulary with cropped handwriting manifests, syncing class session dates (`YYYY-MM-DD`), and building deterministic Notion MCP payloads via `.agents/skills/notion-sync/scripts/reconcile_and_batch.py`.
  * **Notion Cloud Sync (`TASK_D1`–`TASK_D4`):** Bottom-up knowledge graph page seeding (`Tier 3` $\rightarrow$ `Tier 2` $\rightarrow$ `Tier 1`) with `"allow_async": false` and Option A page bodies, plus 10-item batch handwriting image uploads (`scripts/upload_batch.py`).
  * **Database Integrity Audit (`TASK_D5`):** Post-sync verification via `.agents/skills/notion-sync/scripts/audit_database.py`.
  * **Status Dashboard Update (`TASK_D6`):** Real-time Notion Status Dashboard update on page `402ce150-ad87-80a1-bd15-f371ad9a974a` via `scripts/update_notion_status_page.py`.

### 4. Anki 4-Column TSV Flashcard Export (`anki-export` skill — Track E: `TASK_E1`–`TASK_E4`)
* **Specialist Subagent:** [`anki-exporter`](../../agents/anki-exporter.md) (**MANDATORY** `Model: "flash_lite"` or `"flash"` in Antigravity; `model: "haiku"` in Claude)
* **Authoritative Skill:** [`.agents/skills/anki-export/SKILL.md`](../anki-export/SKILL.md)
* **Process Scope:** Filtering out unlearned building blocks, applying syllable-based numbered Pinyin conversion (`scripts/pinyin_helper.py`), and generating `data/anki.tsv` via `.agents/skills/anki-export/scripts/generate_anki_import.py`.

### 5. Subagent Handoff Prompt Contract

Because each subagent runs in an isolated context and does **not** see the Main Agent's chat history, always populate the subagent prompt with the specific context discovered by `check_status.py`:

* **Chapter & Task IDs:** e.g., `Chapter 8 (TASK_B2–TASK_B7)`
* **Skill Name, Path & Process Description:** e.g., `handwriting-crop` (`.agents/skills/handwriting-crop/SKILL.md`) — Handwriting Practice PDF 600 DPI Rasterization, Grid Calibration & Padded Box Cropping (Track B)
* **Exact Input & Output Paths:** e.g., input PDFs in `class-notes/chapter-8/` and output manifest `class-notes/my-writing/chapter-8/manifest.json`
* **User Overrides (if any):** e.g., grid profile overrides or dry-run flags
* **Return Format:** Request a concise summary only (counts, paths, audit pass/fail) with no raw JSON dumps.

---

## 5. Artifacts and State Ledger

* **Task Catalog & Invariants:** [`references/TASKS.md`](./references/TASKS.md).
* **State Ledger:** `status/ingestion_status.json` (auto-updated by `scripts/check_status.py`).
* **Human Dashboard:** `status/README.md`.
