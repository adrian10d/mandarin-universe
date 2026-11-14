# Pipeline Task Catalog (`TASKS.md`)

Canonical task definitions and dependencies for the Mandarin NTNU ingestion and study pipelines. Tracks A & B run independently in parallel; Track C reconciles both and auto-exports `data/anki.tsv`; Track D syncs and audits Notion; Track F prepares Notability quiz PDFs.

---

## Track A — Textbook Vocabulary (`textbook-vocab` -> `vocab-extractor`)
* **`TASK_A1_BOOK_SCAN_DEPOSIT`:** Chapter textbook scan deposited at `vocabulary/book-scans/vocabulary-chapter-{N}.pdf`.
* **`TASK_A2_BOOK_VOCAB_EXTRACTION`:** OCR textbook tables, cross-check Zhuyin tones & MOE stroke URLs (`src/extract_book_vocab.py`), decompose characters 1-level deep (`ATOMIC_BASE_CHARS` & Tier 2 promotion), and save sorted `data/vocabulary.json` + `data/components.json` via `save_vocabulary()` / `save_components()`. Runs `./venv/bin/pytest tests/test_data_integrity.py`.

## Track B — Handwriting Cropper (`handwriting-crop` -> `handwriting-cropper`)
* **`TASK_B1_CLASS_NOTES_DEPOSIT`:** Class note worksheet PDF(s) deposited in `class-notes/chapter-{N}/`.
* **`TASK_B2_HANDWRITING_GRID_EXTRACTION`:** Inspect handwritten `16x9` grids sequentially per PDF, transcribe 0-based `row`/`col` + 1-based `page` JSON (`words.json`), run `./venv/bin/python -m src.extract_handwriting` to render 380px JPGs, update `manifest.json`, and emit `contact_sheet.png`.
* **`TASK_B3` (Contact-Sheet QA):** Visually inspect `contact_sheet.png` to confirm zero clipped strokes or shifted labels; escalate to `Model: "pro"` on dense/ambiguous sheets.

## Track C — Local Reconciliation & Anki TSV Export (`notion-sync` -> `notion-syncer`)
* **`TASK_C1_VOCAB_HANDWRITING_RECONCILIATION`:** Match crops in `manifest.json` against `data/vocabulary.json`, populate `jpg_path` and `timestamp` (`YYYY-MM-DD`), auto-export 4-column `data/anki.tsv` (deduplicated Hanzi + numbered Pinyin + chapter/date tags), and generate Notion batch JSONs via `./venv/bin/python -m src.reconcile_and_batch --chapter {N}`.
* **`TASK_C2_ANKI_TSV_EXPORT`:** Standalone `./venv/bin/python -m src.sync_vocabulary_and_anki` re-sort of JSON stores and `data/anki.tsv` regeneration when vocabulary edits occur without new PDFs.

## Track D — Notion Cloud Sync & Audit (`notion-sync` -> `notion-syncer`)
* **`TASK_D1_NOTION_CLOUD_SYNC`:** Run pre-Notion QA (`./venv/bin/python -m src.verify_harness --chapter {N}`), create missing pages bottom-up (`Tier 3` -> `Tier 2` -> `Tier 1`, `allow_async: false`), upload handwriting images via `src/upload_batch.py` in `<= 10`-item batches, and attach Option A page bodies.
* **`TASK_D2` (Database Integrity Audit):** Fetch unfiltered (`view://...805a`) + filtered (`view://...8002`) Notion views and run `./venv/bin/python -m src.audit_database --strict-handwriting` (must pass `0 duplicates`, `0 broken S3 links`, `0 unattached crops`).
* **`TASK_D3` (Status Dashboard & Pipeline Status DB Sync):** Query Notion `Pipeline Status` DB (`view://418ce150-ad87-809b-b485-000ce3123ce1`), run `./venv/bin/python -m src.update_notion_status_page --existing-status-db ...`, apply DB row updates/creates (`418ce150-ad87-80f9-a62c-e13e31bed755`) and Status Dashboard page update (`402ce150-ad87-80a1-bd15-f371ad9a974a`), then run `./venv/bin/python -m src.check_status --mark-notion-synced {N}` to update `ingestion_status.json` and root `README.md`.

## Track F — Quiz Practice Sheet (`quiz-prep` -> Main Agent + `quiz-hook-drafter`)
* **`TASK_F1` (Target Extraction):** Inspect whiteboard photo/list (strictly filtering to **only** visually marked/checked characters) and run `src/lookup_quiz_words.py`.
* **`TASK_F2` (Hook Drafting & Grouping -> `quiz-hook-drafter`):** Anchor against known vocab (`Ch <= N`), cluster into semantic groups, sort by ascending `total_strokes`, and write 1–3 word ASCII hooks to `scratch/quiz_spec.json`.
* **`TASK_F3` (Inline Hook Confirmation):** Emit editable HTML hook widget via `--emit-widget-html`, gather user edits, and save final hooks.
* **`TASK_F4` (Vector Quiz PDF Render):** Run `MPLCONFIGDIR=/tmp/matplotlib ./venv/bin/python -m src.generate_quiz_pdf` to produce 100% vector (`Type 42`) Notability sheet at `quizes/chapter {N} quiz {M}.pdf`.
