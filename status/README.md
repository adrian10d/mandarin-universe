# Ingestion Status & Task Management

This directory (`/status`) tracks the operational state of the **Mandarin NTNU** ingestion pipeline across all textbook chapters and class sessions.

---

## 1. Directory & Skill Structure

This directory (`/status`) stores the persistent status ledger. The inspection script and task taxonomy are encapsulated inside the `pipeline-status` skill:

```
Mandarin NTNU/
├── status/
│   ├── README.md                                          # Dashboard & instructions (this file)
│   └── ingestion_status.json                              # Machine-readable SSOT status ledger
└── .agents/skills/pipeline-status/
    ├── SKILL.md                                           # Agent operational skill definition
    ├── references/
    │   └── TASKS.md                                       # Comprehensive task catalog & DAG rules
    └── scripts/
        └── check_status.py                                # Dynamic inspector & next-step orchestrator
```

---

## 2. Current Chapter Ingestion Matrix

| Chapter | Overall State | Track A: Book Scan | Track A: Vocab OCR | Track B: Notes PDF | Track B: Writing Crops | Track C: Reconciled | Track D: Notion Sync | Track E: Anki Export |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Chapter 1** | `FULLY_INGESTED` | ✅ | ✅ (42 words) | ✅ (4 notes) | ✅ (40 crops) | ✅ (42/42 dates) | ✅ | ✅ (42 exported) |
| **Chapter 2** | `FULLY_INGESTED` | ✅ | ✅ (46 words) | ✅ (3 notes) | ✅ (46 crops) | ✅ (46/46 dates) | ✅ | ✅ (46 exported) |
| **Chapter 3** | `FULLY_INGESTED` | ✅ | ✅ (41 words) | ✅ (4 notes) | ✅ (39 crops) | ✅ (41/41 dates) | ✅ | ✅ (41 exported) |
| **Chapter 4** | `FULLY_INGESTED` | ✅ | ✅ (35 words) | ✅ (4 notes) | ✅ (35 crops) | ✅ (35/35 dates) | ✅ | ✅ (35 exported) |
| **Chapter 5** | `FULLY_INGESTED` | ✅ | ✅ (37 words) | ✅ (4 notes) | ✅ (36 crops) | ✅ (37/37 dates) | ✅ | ✅ (37 exported) |
| **Chapter 6** | `FULLY_INGESTED` | ✅ | ✅ (39 words) | ✅ (2 notes) | ✅ (35 crops) | ✅ (39/39 dates) | ✅ | ✅ (39 exported) |
| **Chapter 7** | `FULLY_INGESTED` | ✅ | ✅ (39 words) | ✅ (3 notes) | ✅ (36 crops) | ✅ (39/39 dates) | ✅ | ✅ (39 exported) |
| **Chapter 8** | `FULLY_INGESTED` | ✅ | ✅ (34 words) | ✅ (5 notes) | ✅ (35 crops) | ✅ (34/34 dates) | ✅ | ✅ (34 exported) |
| **Chapter 9** | `FULLY_INGESTED` | ✅ | ✅ (30 words) | ✅ (4 notes) | ✅ (32 crops) | ✅ (30/30 dates) | ✅ | ✅ (30 exported) |
| **Chapter 10** | `INPUTS_READY_PENDING_EXTRACTION` | ✅ | ⏳ | ❌ | ❌ | ⏸️ | ⏸️ | ⏸️ |

> [!NOTE]
> **Current Active State (Chapters 1–9 Fully Ingested):**
> Chapters 1 through 9 are fully reconciled, uploaded, and verified in the Notion database and exported to Anki:
> - **Track A (`textbook-vocab`):** 30 Chapter 9 syllabus vocabulary items extracted with MOE stroke URLs and building block decompositions.
> - **Track B (`handwriting-crop`):** 32 standardized 380px handwriting crops with 70px border padding generated and indexed in `manifest.json`.
> - **Track C (`notion-sync` — Reconciliation & Anki TSV Export):** All 30 syllabus items reconciled and dated (`2026-11-11` through `2026-11-13`), and exported to `data/anki.tsv` (338 total active cards across Ch 1–9 via `reconcile_and_batch.py` / `sync_vocabulary_and_anki.py`).
> - **Track D (`notion-sync` — Notion Cloud Sync):** All Tier 3, Tier 2, and Tier 1 pages seeded; all 31 handwriting crops uploaded in safe 10-item batches and verified via `audit_database.py` (0 integrity discrepancies across 790 cards).
> Chapter 10 awaits textbook vocabulary extraction (`TASK_A2`) and class note deposits (`TASK_B1`).

---

## 3. How the Ingestion Status Works

### Independent Entry Tracks
The workflow supports flexible ingestion order:
1. **Book Scan First (`textbook-vocab`):** Deposit textbook scan $\rightarrow$ extract vocabulary $\rightarrow$ generate building blocks $\rightarrow$ stage master list. (Handwriting crops and timestamps can be attached later).
2. **Handwriting First (`handwriting-crop`):** Deposit class notes $\rightarrow$ rasterize to 600 DPI $\rightarrow$ calibrate grid $\rightarrow$ crop character boxes with 70px padding $\rightarrow$ resize to 380px $\rightarrow$ generate manifest. (Vocabulary and Notion sync occur once the book scan arrives).
3. **Reconciliation, Anki TSV Export & Cloud Sync (`notion-sync`):** Merges both tracks, syncs class dates to master list, auto-exports studied flashcards to `data/anki.tsv` (`reconcile_and_batch.py` / `.agents/scripts/sync_vocabulary_and_anki.py`), identifies graduating cards, and prepares 10-item Notion upload batches.

---

## 4. How to Inspect & Refresh Status

To dynamically scan the workspace, check all files, and update `ingestion_status.json`:

```bash
python3 .agents/skills/pipeline-status/scripts/check_status.py
```

To drill down into a specific chapter and see exact unblocked tasks:

```bash
python3 .agents/skills/pipeline-status/scripts/check_status.py --chapter 8
```

This will output an immediate terminal summary and update the structured JSON ledger.
