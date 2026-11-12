# Skills & Pipeline Audit To-Do List

This checklist tracks fixes for contradictions, redundancies, and unclear instructions across `.agents/skills/`, `references/`, `scripts/`, and `status/`.

---

## 1. Contradictions & Code-vs-Doc Drift

- [x] **1.1 Align `16_ROW` Grid Coordinates & Width Math (`handwriting-crop`)**
  - **Files:** `.agents/skills/handwriting-crop/SKILL.md`, `.agents/skills/handwriting-crop/references/layout_specs.md`, `.agents/skills/handwriting-crop/scripts/extract_handwriting.py`
  - **Done:** Aligned `layout_specs.md` with `extract_handwriting.py` (`y_offset: 680`, `row_step: 445.68`, `x_offset: 2420`, `box_height: 440`, `box_width_base: 400`, `box_stride: 380`) and documented the multi-character box width formula (`w = box_width_base + (char_count - 1) * box_stride`).

- [x] **1.2 Align `extract_book_vocab.py` Schema & Role (`textbook-vocab` & `pipeline-status`)**
  - **Files:** `.agents/skills/textbook-vocab/SKILL.md`, `.agents/skills/textbook-vocab/scripts/extract_book_vocab.py`, `.agents/skills/pipeline-status/SKILL.md`, `.agents/skills/pipeline-status/scripts/check_status.py`
  - **Done:** Added `--components` CLI flag to `extract_book_vocab.py` matching `master_list.json` schema (`components`, `--category`, `--id`, no `example_sentence`), and clarified across `textbook-vocab/SKILL.md`, `pipeline-status/SKILL.md`, `TASKS.md`, and `check_status.py` that `extract_book_vocab.py` is the record formatter & Zhuyin tone verifier used during `TASK_A2`/`TASK_A3`.

- [x] **1.3 Expand `reconcile_and_batch.py` into Deterministic State & MCP Payload Builder (`notion-sync`)**
  - **Files:** `.agents/skills/notion-sync/scripts/reconcile_and_batch.py`
  - **Done:** `reconcile_and_batch.py` now reads `manifest.json`, syncs dates into `master_list.json`/`.csv`, includes unwritten phrases (`TASK_C2`) and 1-level building blocks (`Tier 2` & `Tier 3`), preserves existing `Components` relations, and outputs ready-to-call MCP payloads (`mcp_create_tier3/2/1.json`, `mcp_update_existing.json`, `handwriting_batches.json`, and `--build-attach-payloads`).

- [x] **1.4 Standardize Page Body Format (Option A), `allow_async: false`, and Audit Rules (`notion-sync` & `TASKS.md`)**
  - **Files:** `.agents/skills/notion-sync/SKILL.md`, `.agents/skills/notion-sync/references/notion_schema.md`, `.agents/skills/pipeline-status/references/TASKS.md`
  - **Findings:** Chapter 5 error recovery stripped `content` during page creation and only ran `update_properties` in Phase 2, leaving **104 cards across Chapters 5–7** without embedded handwriting images in their page bodies.
  - **Done:** Hardcoded Option A (`# {Character} - {Pinyin}` + optional `![{Character}](file-upload://{id})`) and `"allow_async": false` directly inside `reconcile_and_batch.py`, and synced `TASKS.md` (`TASK_D2`–`TASK_D5`).

- [x] **1.4b Backfill Notion Page Content Across Database (Option A)**
  - **Done:** Successfully backfilled all cards across Chapters 5, 6, and 7:
    1. Re-uploaded and embedded handwriting practice images into page bodies using Option A (`# {Character} - {Pinyin}\n\n![{Character}](file-upload://{file_upload_id})`) and updated `Handwriting` file properties synchronously (`allow_async: false`) for all 104 cards with local crops:
       - Chapter 5: 35 cards (`得`, `有一點`, `甜點`, `真`, `這麼`, `小吃`, `所以`, `做飯`, `小籠包`, `最`, `是啊`, `辣`, `好吃`, `自己`, `太好了`, `昨天`, `到`, `店`, `不錯`, `麵`, `份`, `知道`, `一定`, `碗`, `會`, `教`, `牛肉`, `有名`, `餐廳`, `湯`, `怕`, `可是`, `點`, `說`, `臭豆腐`)
       - Chapter 6: 35 cards (`美`, `在`, `風景`, `樓`, `海`, `樓下`, `上課`, `教室`, `花蓮`, `學校`, `近`, `山`, `旁邊`, `這裡`, `東西`, `前面`, `裡面`, `後面`, `附近`, `圖書館`, `商店`, `朋友`, `方便`, `宿舍`, `棟`, `找`, `游泳池`, `真的`, `學生`, `吃飯`, `遠`, `地方`, `外面`, `大樓`, `哪裡`)
       - Chapter 7: 34 cards (`問`, `字`, `天`, `分`, `每`, `課`, `等一下`, `有事`, `寫`, `有意思`, `開始`, `最近`, `書法`, `忙`, `結束`, `比賽`, `午餐`, `半`, `下課`, `剛`, `下午`, `對了`, `再見`, `沒問題`, `有空`, `下次`, `中午`, `銀行`, `後天`, `時候`, `大安`, `唱歌`, `從`, `見面`)
    2. Updated page bodies to Option A `# {Character} - {Pinyin}` for all 7 cards without handwriting:
       - Chapter 5: `不好`, `少`
       - Chapter 6: `他們`, `山上`, `聽說`, `那裡`
       - Chapter 7: `KTV`
    3. Confirmed live via `notion-fetch` that property attachment and body block point to the same internal Notion S3 asset, cleaned up temporary backfill scripts, leaving production skills completely bloat-free.



- [x] **1.5 Fix State Machine & Task Evaluation Logic (`pipeline-status`)**
  - **Files:** `.agents/skills/pipeline-status/SKILL.md`, `.agents/skills/pipeline-status/scripts/check_status.py`
  - **Done:** Aligned `check_status.py` and `pipeline-status/SKILL.md` on the 7 canonical lifecycle states (`INPUTS_READY_PENDING_EXTRACTION`, `BOOK_SCAN_FIRST_PENDING_HANDWRITING`, `HANDWRITING_FIRST_PENDING_BOOK_SCAN`, `READY_FOR_RECONCILIATION`, `PARTIALLY_INGESTED_AWAITING_MORE_NOTES`, `READY_FOR_SYNC`, `FULLY_INGESTED`), added `--mark-notion-synced <ch>` and prior-state preservation so `D1_notion_sync` is not falsely marked `COMPLETED` before Notion sync, and ensured `BOOK_SCAN_FIRST_PENDING_HANDWRITING` requires `A2_book_vocab_extraction` completion (so Chapters 9 & 10 report `INPUTS_READY_PENDING_EXTRACTION`).

- [x] **1.6 Standardize Category Taxonomy Across All Skills**
  - **Files:** `.agents/scripts/shared.py`, `.agents/skills/pipeline-status/scripts/check_status.py`, `.agents/skills/anki-export/SKILL.md`, `.agents/skills/anki-export/scripts/generate_anki_import.py`, `.agents/skills/textbook-vocab/SKILL.md`, `.agents/skills/notion-sync/references/notion_schema.md`
  - **Done:** Centralized `SYLLABUS_CATEGORIES = ("Vocabulary", "Proper Noun", "Phrases")` and `DERIVATIVE_CATEGORIES = ("Radical", "Component", "Character")` in `.agents/scripts/shared.py` and updated all scripts and documentation (removing legacy `"Name/Surname"`).

---

## 2. Redundant Information

- [x] **2.1 Deduplicate `notion-sync/SKILL.md` vs. `notion-sync/references/notion_schema.md`**
  - **Files:** `.agents/skills/notion-sync/SKILL.md`, `.agents/skills/notion-sync/references/notion_schema.md`
  - **Done:** Cut combined line count from 267 lines (369 peak) down to **111 lines** (`notion_schema.md`: 38 lines; `SKILL.md`: 73 lines) by moving all payload construction into `reconcile_and_batch.py`.

- [x] **2.2 Deduplicate `handwriting-crop/SKILL.md` vs. `handwriting-crop/references/layout_specs.md`**
  - **Files:** `.agents/skills/handwriting-crop/SKILL.md`, `.agents/skills/handwriting-crop/references/layout_specs.md`
  - **Done:** Consolidated grid coordinates and calibration math in `references/layout_specs.md` and slimmed `handwriting-crop/SKILL.md` to reference it.

- [x] **2.3 Slim Down `pipeline-status/references/TASKS.md` vs. Child Skills**
  - **Files:** `.agents/skills/pipeline-status/SKILL.md`, `.agents/skills/pipeline-status/references/TASKS.md`
  - **Done:** Removed the duplicate 35-line ASCII diagram and low-level child-skill implementation details from `TASKS.md` (reducing it from 435 lines to 156 lines focused on task IDs, inputs/outputs, and DAG dependencies).

- [x] **2.4 Clean Up Stale Commentary & Unimplemented Track F (`TASKS.md` & `status/README.md`)**
  - **Files:** `.agents/skills/pipeline-status/references/TASKS.md`, `status/README.md`, `.agents/skills/pipeline-status/SKILL.md`
  - **Done:** Removed stale roadmap/Chapter 5 notes and speculative `run_pipeline.py` references, updated Chapters 9 & 10 in `status/README.md` to `INPUTS_READY_PENDING_EXTRACTION`, and formalized Track F (`quiz-prep`: `TASK_F1`–`TASK_F4`) across `pipeline-status/SKILL.md` and `TASKS.md`.

- [x] **2.5 Deduplicate Shared Python Primitives & External Media Path Resolution (`.agents/scripts/shared.py`)**
  - **Files:** `.agents/scripts/shared.py`, `.agents/skills/pipeline-status/scripts/check_status.py`, `.agents/skills/textbook-vocab/scripts/extract_book_vocab.py`, `.agents/skills/notion-sync/scripts/reconcile_and_batch.py`, `.agents/skills/notion-sync/scripts/audit_database.py`, `.agents/skills/anki-export/scripts/pinyin_helper.py`, `.agents/skills/anki-export/scripts/generate_anki_import.py`, `.agents/skills/quiz-prep/scripts/lookup_quiz_words.py`
  - **Done:** Extracted Pinyin syllable tokenization & accent tables, `CHAR_ALIASES` / `DISK_CROP_ALIASES` / `clean_character_name`, `SYLLABUS_CATEGORIES` / `DERIVATIVE_CATEGORIES`, and `WORKSPACE_ROOT` / `MEDIA_ROOT` (`MANDARIN_MEDIA_DIR`) / `format_logical_jpg_path` / `resolve_media_path` into `.agents/scripts/shared.py` and imported them across all skill scripts.

---

## 3. Unclear or Underspecified Details

- [x] **3.1 Rename "3-Step Native File Attachment Protocol" to 4-Step Protocol**
  - **Files:** `.agents/skills/notion-sync/SKILL.md`, `.agents/skills/notion-sync/references/notion_schema.md`, `.agents/skills/pipeline-status/references/TASKS.md`
  - **Done:** Updated to 4-step protocol across all files.

- [x] **3.2 Document Input JSON Schemas for `extract_handwriting.py` (and `upload_batch.py`)**
  - **Files:** `.agents/skills/handwriting-crop/SKILL.md`, `.agents/skills/notion-sync/SKILL.md`
  - **Done:** Added explicit JSON schema examples for `--words-json` (`[["Character", char_count], ...]`) and `manifest.json` (including `"char_count"`) in `handwriting-crop/SKILL.md`.

- [x] **3.3 Clarify Empty Timestamp Convention & Master List Sync (`textbook-vocab` & `anki-export`)**
  - **Files:** `.agents/skills/textbook-vocab/SKILL.md`, `.agents/skills/anki-export/scripts/generate_anki_import.py`
  - **Done:** Documented the exact `null` (derivative JSON) vs `""` (syllabus JSON & all CSV rows) conventions and `master_list.json` $\leftrightarrow$ `master_list.csv` synchronization in `textbook-vocab/SKILL.md`.

---

## 4. Fresh-Eyes Audit & Pre-Migration Fixes

- [x] **4.1 Unified Pinyin Engine & Erhua/Umlaut Fix (`shared.py` & `tests/`)**
  - **Files:** `.agents/scripts/shared.py`, `tests/test_pinyin.py`
  - **Done:** Fixed `tone_to_tone3` so `ü` is preserved (`nǚ` $\rightarrow$ `nü3`, `lǜ` $\rightarrow$ `lü4`) rather than collapsed into `u`, unified syllable splitting to absorb trailing Erhua `r` (`nǎr` $\rightarrow$ `nar3`, `yìdiǎnr` $\rightarrow$ `yi4 dianr3`), unified `CHAR_ALIASES` with `DISK_CROP_ALIASES` (`台南` $\rightarrow$ `臺南`), and added comprehensive unit tests in `tests/test_pinyin.py`.

- [x] **4.2 Restored Missing Chapter 1 Phrases to Anki (`你好`, `哪國`)**
  - **Files:** `vocabulary/extracted/master_list.json`, `vocabulary/extracted/master_list.csv`, `anki_import_master.txt`, `.agents/skills/pipeline-status/references/TASKS.md`
  - **Done:** Assigned valid class learning timestamps to `你好` (`2026-09-09`) and `哪國` (`2026-09-11`), regenerated `anki_import_master.txt` (bringing Chapter 1 to 100% real Anki coverage with all 42 items exported), and removed the fabricated `--no-phrase-fallback` mention from `TASKS.md`.

- [x] **4.3 Corrected CSV Schema in Documentation**
  - **Files:** `.agents/skills/textbook-vocab/SKILL.md`
  - **Done:** Updated `textbook-vocab/SKILL.md` to accurately document the 10-column header of `master_list.csv`.

- [x] **4.4 Environment Configuration & Media Mount Validation**
  - **Files:** `.agents/scripts/shared.py`, `.env.example`
  - **Done:** Added a standard-library `load_dotenv()` parser in `shared.py`, added warning if `MANDARIN_MEDIA_DIR` is set to an unmounted/missing folder, and provided `.env.example`.

- [x] **4.5 Permanent Notion Sync Ledger & Stable Status Checks**
  - **Files:** `status/ledger.json`, `.agents/skills/pipeline-status/scripts/check_status.py`, `status/README.md`
  - **Done:** Created `status/ledger.json` to permanently record Notion-synced chapters, and updated `check_status.py` to preserve `last_updated` when status contents haven't changed, preventing spurious Git diffs.

- [x] **4.6 Claude Code Support & Dependency Documentation**
  - **Files:** `CLAUDE.md`, `requirements.txt`
  - **Done:** Added root `CLAUDE.md` with CLI commands and skill references for Claude Code, and documented Python dependencies in `requirements.txt`.

- [x] **4.7 Chapter 8 100% Ingestion Reconciliation**
  - **Files:** `class-notes/my-writing/chapter-8/manifest.json`, `data/vocabulary.json`, `data/anki.tsv`
  - **Done:** Reconciled all 13 newly dropped Chapter 8 crops across all 5 class note PDFs. All 34 Chapter 8 syllabus items are now timestamped and exported to Anki (308 active cards total across Chapters 1–8). Ready for Batch 2 Notion cloud sync.

- [x] **4.8 Data Architecture Simplification & Automatic Anki Synchronization**
  - **Files:** `data/static/dictionary.jsonl`, `data/vocabulary.json`, `data/components.json`, `data/anki.tsv`, `.agents/scripts/shared.py`, `tests/test_vocabulary_sync.py`
  - **Done:** Dropped redundant `master_list.csv` and flattened root structure into clean `data/` hierarchy (`data/static/dictionary.jsonl`, `data/vocabulary.json`, `data/components.json`, `data/anki.tsv`). Implemented automated multi-tier sorting in `shared.py` (Chapter $\rightarrow$ Date $\rightarrow$ Pinyin for syllabus; Radical $\rightarrow$ Component $\rightarrow$ Character, Stroke count $\rightarrow$ Pinyin for building blocks). Automated Anki TSV regeneration on every vocabulary save. Fixed syllable boundary detection for `...ng` preceding a vowel (`cānguān` $\rightarrow$ `can1 guan1`), and added independent integration tests in `tests/test_vocabulary_sync.py`.

