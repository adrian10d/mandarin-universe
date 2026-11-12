# Project Task Catalog & Pipeline Taxonomy

This document provides the task registry for status tracking, pipeline orchestration, and DAG dependency modeling in the **Mandarin NTNU** workspace. For the pipeline architecture diagram and subagent routing matrix, see [`../SKILL.md`](../SKILL.md).

---

## 1. Independent Ordering & Convergence Contract

The ingestion pipeline decouples data entry into two independent entry tracks that converge at reconciliation:
* **Book Scan First (`BOOK_SCAN_FIRST_PENDING_HANDWRITING`):** Textbook scans (`Track A`, `textbook-vocab`) can be extracted and decomposed before handwriting worksheets exist.
* **Handwriting First (`HANDWRITING_FIRST_PENDING_BOOK_SCAN`):** Class handwriting PDFs (`Track B`, `handwriting-crop`) can be cropped and indexed into `manifest.json` before textbook scans arrive.
* **Convergence (`Track C` $\rightarrow$ `Track D` & `Track E`):** Once both tracks have artifacts on disk, `reconcile_and_batch.py` merges dates and generates payloads for Notion (`notion-sync`) and Anki (`anki-export`).

---

## 2. Task Inventory by Skill & Track

### Track A: Textbook Vocabulary Pipeline ([`textbook-vocab`](../../textbook-vocab/SKILL.md))

* **`TASK_A1_BOOK_SCAN_DEPOSIT`**
  * **Preconditions:** None (user deposits scan).
  * **Output:** `vocabulary/book-scans/vocabulary-chapter-{N}.pdf`
* **`TASK_A2_BOOK_VOCAB_EXTRACTION`**
  * **Preconditions:** `TASK_A1`.
  * **Input:** `vocabulary/book-scans/vocabulary-chapter-{N}.pdf`
  * **Output:** Staged syllabus records (`Vocabulary`, `Proper Noun`, `Phrases`) with Zhuyin tone cross-check via `.agents/skills/textbook-vocab/scripts/extract_book_vocab.py`.
* **`TASK_A3_STROKE_URL_GENERATION`**
  * **Preconditions:** `TASK_A2`.
  * **Output:** URL-encoded MOE Stroke Order search URLs (`build_stroke_url` in `extract_book_vocab.py`).
* **`TASK_A4_BUILDING_BLOCK_DECOMPOSITION`**
  * **Preconditions:** `TASK_A2`, `data/static/dictionary.jsonl`.
  * **Output:** 1-level-deep building blocks: Tier 2 single characters (`Character`) and Tier 3 leaves (`Radical`, `Component` with `components: []`).
* **`TASK_A5_MASTER_LIST_BASE_SYNC`**
  * **Preconditions:** `TASK_A2`, `TASK_A3`, `TASK_A4`.
  * **Output:** Updated `data/vocabulary.json` and `data/components.json` (syllabus items get `chapter: {N}, timestamp: ""`; building blocks saved to `data/components.json`).

---

### Track B: Handwriting Practice Pipeline ([`handwriting-crop`](../../handwriting-crop/SKILL.md))

* **`TASK_B1_CLASS_NOTES_DEPOSIT`**
  * **Preconditions:** None (user deposits worksheet PDFs).
  * **Output:** `class-notes/chapter-{N}/Note <Date> <Time>.pdf`
* **`TASK_B2_NOTE_METADATA_EXTRACTION`**
  * **Preconditions:** `TASK_B1`.
  * **Output:** Session date `YYYY-MM-DD` parsed from the PDF filename by `.agents/skills/handwriting-crop/scripts/extract_handwriting.py`.
* **`TASK_B3_PDF_RASTERIZATION_600DPI`**
  * **Preconditions:** `TASK_B1`.
  * **Output:** Temporary 600 DPI page images in `scratch/tmp_page-*.jpg`.
* **`TASK_B4_GRID_LAYOUT_CALIBRATION`**
  * **Preconditions:** `TASK_B3`.
  * **Output:** Calibrated grid profile (`15_ROW` vs `16_ROW` from [`handwriting-crop/references/layout_specs.md`](../../handwriting-crop/references/layout_specs.md)).
* **`TASK_B5_PADDED_BOX_CROPPING`** & **`TASK_B6_IMAGE_STANDARDIZATION`**
  * **Preconditions:** `TASK_B4`.
  * **Output:** Standardized `380px`-tall crops with mandatory `+70px` four-edge padding in `class-notes/my-writing/chapter-{N}/{Character}.jpg`.
* **`TASK_B7_HANDWRITING_MANIFEST_GENERATION`** & **`TASK_B8_SCRATCH_SCAN_CLEANUP`**
  * **Preconditions:** `TASK_B2`, `TASK_B6`.
  * **Output:** Updated `class-notes/my-writing/chapter-{N}/manifest.json` and purged `scratch/tmp_page-*.jpg`.

---

### Track C: Reconciliation & Master List Integration ([`notion-sync`](../../notion-sync/SKILL.md))

All Track C tasks are executed deterministically by `.agents/skills/notion-sync/scripts/reconcile_and_batch.py`:

* **`TASK_C1_VOCAB_HANDWRITING_RECONCILIATION`** — Matches `data/vocabulary.json` chapter items against `class-notes/my-writing/chapter-{N}/manifest.json` (applying `CHAR_ALIASES` from `.agents/scripts/shared.py` and storing logical workspace-relative `jpg_path`).
* **`TASK_C2_PHRASE_HANDWRITING_EXCEPTION`** — Flags multi-character phrases (e.g. `好不好`, `哪國`) that proceed as legitimate syllabus flashcard items without dedicated individual handwriting crops once chapter learning dates are assigned.
* **`TASK_C3_TIMESTAMP_SYNCHRONIZATION`** — Writes updated `timestamp` and `jpg_path` fields to `data/vocabulary.json` and auto-regenerates `data/anki.tsv` via `shared.py` `save_vocabulary()`.
* **`TASK_C4_CHARACTER_GRADUATION_DETECTION`** — Detects existing derivative cards (`Character`, `Component`) that are graduating to standalone syllabus `Vocabulary` while preserving existing `Components` relations.

---

### Track D: Notion Knowledge Graph & Sync Pipeline ([`notion-sync`](../../notion-sync/SKILL.md))

See [`notion-sync/SKILL.md`](../../notion-sync/SKILL.md) and [`notion-sync/references/notion_schema.md`](../../notion-sync/references/notion_schema.md) for full execution details:

* **`TASK_D1_NOTION_DATABASE_QUERY`** — Live snapshot of the Notion database into `scratch/existing_db.json` for deduplication.
* **`TASK_D2_NOTION_BOTTOM_UP_SEEDING`** — Creates Tier 3 (`mcp_create_tier3.json`) $\rightarrow$ Tier 2 (`mcp_create_tier2.json`) $\rightarrow$ Tier 1 (`mcp_create_tier1.json`) pages with Option A H1 body (`# {Character} - {Pinyin}`).
* **`TASK_D3_NOTION_CARD_GRADUATION`** — Updates existing pages via `mcp_update_existing.json` with `"allow_async": false`.
* **`TASK_D4_NOTION_HANDWRITING_BATCH_UPLOAD`** — Uploads and dual-attaches handwriting crops in strict 10-item batches via the 4-Step Native File Attachment Protocol (`upload_batch.py` + `--build-attach-payloads`).
* **`TASK_D5_NOTION_DATABASE_AUDIT`** — Runs `.agents/skills/notion-sync/scripts/audit_database.py` to verify zero duplicates, zero broken links, 100% crop attachment, and filtered view synchronization, followed by `check_status.py --mark-notion-synced {N}`.
* **`TASK_D6_NOTION_STATUS_PAGE_UPDATE`** — Updates the dedicated Notion Status Dashboard Page (`402ce150-ad87-80a1-bd15-f371ad9a974a`) and synchronizes local `status/README.md` via `.agents/skills/notion-sync/scripts/update_notion_status_page.py` + `notion-update-page` with the latest metrics, chapter matrix, and completed breakdown.

---

### Track E: Anki Study Queue Export Pipeline ([`anki-export`](../../anki-export/SKILL.md))

* **`TASK_E1_PINYIN_NUMBERED_CONVERSION`** — Tokenizes accented Pinyin from `data/vocabulary.json` into numbered Pinyin via `.agents/scripts/shared.py` (`pinyin_helper.py`).
* **`TASK_E2_ANKI_QUEUE_FILTER`** — Includes only items where `Timestamp` is non-empty and `Category` is in `['Vocabulary', 'Proper Noun', 'Phrases']` (`SYLLABUS_CATEGORIES`). Building blocks in `data/components.json` are automatically excluded.
* **`TASK_E3_ANKI_TSV_GENERATION`** — Generates 4-column `data/anki.tsv` (`Hanzi \t Pinyin \t English \t Chapter_{N}`) via `.agents/skills/anki-export/scripts/generate_anki_import.py` or `shared.py` `export_anki_tsv()`.
* **`TASK_E4_ANKI_USER_IMPORT`** — User imports `data/anki.tsv` into Anki mapping Fields 1–4 to `Hanzi`, `Pinyin`, `English`, `Tags`.

---

### Track F: Handwriting Quiz Practice Sheet Pipeline ([`quiz-prep`](../../quiz-prep/SKILL.md))

* **`TASK_F1_QUIZ_WORD_LOOKUP`** — Extracts target quiz words from classroom whiteboard photos or lists (strictly filtering to only marked/checked characters whenever visual indicators are present) and builds `scratch/quiz_spec.json` via `.agents/skills/quiz-prep/scripts/lookup_quiz_words.py`.
* **`TASK_F2_QUIZ_GROUPING_AND_HOOK_DRAFT`** — Delegated to `quiz-hook-drafter` subagent to anchor words against previously learned vocabulary, cluster into semantic/radical groups, sort by ascending `total_strokes`, and draft super-short (1–3 word, zero Hanzi) mental hooks.
* **`TASK_F3_INLINE_WIDGET_HOOK_CONFIRMATION`** — Presents the interactive HTML mental hook editor (`generate_quiz_pdf.py --emit-widget-html`).
* **`TASK_F4_VECTOR_QUIZ_PDF_GENERATION`** — Renders the 100% vector Notability practice PDF (`quizes/chapter {N} quiz {M}.pdf`) via `.agents/skills/quiz-prep/scripts/generate_quiz_pdf.py`.

---

## 3. Task Interdependency Matrix

| Task ID | Name | Prerequisite Tasks | Can Precede | Blocks |
| :--- | :--- | :--- | :--- | :--- |
| **A1** | Book Scan Deposit | None | A2 | Vocab Extraction |
| **A2** | Vocab OCR & Parsing | A1 | A3, A4, A5 | Master List Base Sync |
| **A3** | Stroke URL Generation | A2 | A5 | Master List Base Sync |
| **A4** | Building Block Decomp | A2 | A5 | Knowledge Graph Seeding |
| **A5** | Master List Base Sync | A2, A3, A4 | C1, C4, F1 | Reconciliation |
| **B1** | Notes PDF Deposit | None | B2, B3 | Notes Processing |
| **B2** | Note Metadata Extract | B1 | B7, C3 | Timestamp Accuracy |
| **B3** | 600 DPI Rasterization | B1 | B4, B5 | Cropping |
| **B4** | Grid Calibration | B3 | B5 | Cropping Alignment |
| **B5** | Padded Box Cropping | B4 | B6 | Image Normalization |
| **B6** | 380px Height Resize | B5 | B7, C1, F1 | Handwriting Availability |
| **B7** | Manifest Generation | B2, B6 | C3 | Timestamp Sync |
| **B8** | Scan Cleanup | B6 | None | Hygiene |
| **C1** | Vocab-Writing Reconcile | A5, B6 | C2, C3, C4 | Upload Payloads |
| **C2** | Non-Writing Phrases | C1 | D2 | Phrase Notion Upload |
| **C3** | Timestamp Sync | C1, B7 | D3, E2 | Anki Export & Notion Sync |
| **C4** | Graduation Detection | A5, D1 | D3 | Graduation Updates |
| **D1** | Notion DB Snapshot | None (API) | D2, D3 | Duplicate Prevention |
| **D2** | Notion Bottom-Up Seed | C1, D1 | D4 | Image Attachment |
| **D3** | Notion Card Graduation | C4, D1 | D4 | Graduated Card Upload |
| **D4** | Notion 10-Batch Upload | D2/D3, B6 | D5 | Audit Verification |
| **D5** | Notion Audit | D4 | D6 | Release Complete |
| **D6** | Notion Status Page Update | D5 | None | Dashboard Complete |
| **E1** | Pinyin Conversion | Master CSV | E3 | Anki TSV |
| **E2** | Queue Protection Filter | C3, Master CSV | E3 | Anki TSV |
| **E3** | Anki TSV Export | E1, E2 | E4 | Anki Import |
| **E4** | Anki User Import | E3 | None | User Study |
| **F1** | Quiz Word Lookup | A5, B6 (opt) | F2 | Quiz Enrichment |
| **F2** | Grouping & Hook Draft | F1 | F3 | Inline Hook Editor |
| **F3** | Inline Hook Confirm | F2 | F4 | Vector PDF Render |
| **F4** | Vector Quiz PDF Render | F3 | None | User Quiz Practice |
