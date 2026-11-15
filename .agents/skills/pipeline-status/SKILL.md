---
name: pipeline-status
description: Inspects Mandarin NTNU ingestion pipeline status, checks chapter readiness against the task catalog (references/TASKS.md), runs the status inspector and orchestrator (src/check_status.py), and identifies unblocked next steps across Track A (Textbook OCR), Track B (Handwriting grid crops), Track C (Reconciliation & Anki TSV Export), Track D (Notion sync), and Track F (Quiz prep). Use when asked about pipeline status, ready tasks, or next steps for any chapter.
---

# Pipeline Status & Orchestration (`pipeline-status`)

**Inputs:** `book-scans/`, `class-notes/`, `crops/`, `data/crops.json`, `data/vocabulary.json`, `data/anki.tsv`, `ingestion_status.json`
**Outputs:** `ingestion_status.json`, synced root `README.md` dashboard & badges
**Script:** `./venv/bin/python -m src.check_status` (add `--check` for read-only CI validation)

---

## 1. Execution & Inspection

Always run `./venv/bin/python -m src.check_status` first before routing chapter work:
* `--book {BOOK} --chapter {N}` (or `--chapter {BOOK}:{N}`) — Inspect single-chapter task readiness and next actions.
* `--json` — Machine-readable output for orchestrators and subagents.
* `--check` — Read-only schema & synced-chapter validation (required for CI / unmounted media).
* `--mark-notion-synced {BOOK}:{N}` (or `--book {BOOK} --mark-notion-synced {N}`) — Record completed Notion sync + audit in `ingestion_status.json` (`summary.notion_synced_chapters`).

*(All volumes live under `<root>/{BOOK}/ch-{N}` — e.g. `book-scans/1-2/ch-10.pdf`, `class-notes/1-2/ch-10/`, `crops/1-2/ch-10/` — and `--book` or `<book>:<ch>` is required whenever a chapter number appears in multiple books.)*

---

## 2. Pipeline Architecture & Task Flow

Detailed task specs live in [`references/TASKS.md`](references/TASKS.md). High-level dependencies:

```text
Book Scan PDF (Track A1) ──▶ Vocab OCR + Decomposition -> data/vocabulary.json (Track A2) ──┐
                                                                                             ├──▶ Reconcile + Anki TSV (Track C1/C2)
Notes PDF (Track B1) ──────▶ 600 DPI 16x9 Auto-Crop (Track B2) ─▶ Contact-Sheet QA (Track B3)┘          │
                                                                                                        ▼
Quiz Photo/List (Track F1) ─▶ Hook Draft (F2) ─▶ HTML Edit (F3) ─▶ Vector PDF (F4)     Pre-Notion QA + Sync (Track D1–D3)
```

---

## 3. Chapter Lifecycle States (`src/check_status.py`)

1. `INPUTS_READY_PENDING_EXTRACTION` — Raw scan/notes PDFs exist, awaiting `TASK_A2` or `TASK_B2`.
2. `BOOK_SCAN_FIRST_PENDING_HANDWRITING` — `data/vocabulary.json` extracted (`TASK_A2` done); awaiting class notes (`TASK_B1`).
3. `HANDWRITING_FIRST_PENDING_BOOK_SCAN` — Crops + `data/crops.json` normalized (`TASK_B2` done); awaiting textbook scan (`TASK_A1`).
4. `READY_FOR_RECONCILIATION` — Both inputs present; awaiting `TASK_C1` date sync and `data/anki.tsv` export.
5. `PARTIALLY_INGESTED_AWAITING_MORE_NOTES` — Partial crops reconciled; awaiting remaining class sessions.
6. `READY_FOR_SYNC` — All chapter items reconciled and exported (`TASK_C1` + `TASK_C2` done); awaiting `TASK_D1`–`TASK_D3`.
7. `FULLY_INGESTED` — Notion cards seeded/uploaded (`D1`), audited (`D2`), and Pipeline Status DB + dashboard + `ingestion_status.json` synced (`D3`).

---

## 4. Subagent Delegation & Handoff

Follow `.agents/rules/AGENTS.md` (Sections 2 & 3) for specialist subagent routing (`vocab-extractor`, `handwriting-cropper`, `notion-syncer`, `quiz-hook-drafter`), mandatory `Model` overrides, parallel Track A + Track B dispatch, and the 5-bullet handoff contract.

---

## 5. Human Status Dashboard

Root [`README.md`](../../../README.md) (`## Curriculum Status`) is the single human-readable status dashboard and is automatically updated whenever `./venv/bin/python -m src.check_status` runs without `--check`.
