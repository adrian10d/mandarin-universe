---
name: notion-sync
description: >-
  Reconciles textbook vocabulary with handwriting practice crops, synchronizes learning dates,
  auto-exports the 4-column Anki flashcard TSV (data/anki.tsv), seeds bottom-up knowledge graph
  pages in Notion, executes card graduation protocols, and safely uploads image attachments in
  tight 10-item batches. Also runs comprehensive post-sync database audits. Use when reconciling
  dates, exporting Anki flashcards, synchronizing cards and handwriting crops to Notion, or
  auditing the Notion database.
---

# Vocabulary–Handwriting Reconciliation, Anki TSV Export & Notion Cloud Sync (Tracks C & D)

This skill reconciles local vocabulary with handwriting crops, runs the pre-Notion verification gate (`src/verify_harness.py`), automatically exports the 4-column Anki study deck (`data/anki.tsv`), and synchronizes cards and attachments to Notion using deterministic Python payload builders (`src/reconcile_and_batch.py`, `src/upload_batch.py`, `src/audit_database.py`, `src/update_notion_status_page.py`, and `src/sync_vocabulary_and_anki.py`). For database/view UUIDs and property types, see [`references/notion_schema.md`](./references/notion_schema.md).

---

## 1. Core Guardrails

1. **Let Python Build the Payloads:** Do not hand-craft Notion JSON payloads in context. `src/reconcile_and_batch.py` encodes all invariants (`data_source_id`, `"allow_async": false` to prevent Notion filter index desync, relation preservation, and Option A body `# {Character} - {Pinyin}`).
2. **Never Call `notion-delete-pages`:** Deleting pages triggers interactive UI modals. Never create throwaway test pages; update existing cards in-place via `notion-update-page`.
3. **4-Step File Attachment (`<= 10` per batch):** Upload tickets expire in 10 minutes. Always run: (1) `notion-create-file-upload` $\rightarrow$ (2) `src/upload_batch.py` $\rightarrow$ (3) `notion-create-attachment` $\rightarrow$ (4) `src/reconcile_and_batch.py --build-attach-payloads` + `notion-update-page`.
4. **Incremental Single-PDF Safety:** `src/reconcile_and_batch.py` safely supports running after a single handwriting worksheet PDF mid-chapter. By default, it only seeds/graduates syllabus items that have a handwriting crop or timestamp (deferring unwritten words to future PDFs unless `--include-unwritten` is passed), skips crops already attached in Notion (unless `--force-reupload-handwriting` is passed), and skips redundant property updates on already-synced cards.

---

## 2. Step-by-Step Synchronization Workflow

### Step 0: Pre-Notion Visual & Golden Oracle Audit Gate
Before modifying Notion, run the pre-Notion audit harness for target chapter `{N}`:
```bash
python3 -m src.verify_harness --chapter {N}
```
This verifies Ch 1–9 golden oracle immutability, validates `manifest.json` against disk `.jpg` crops, enforces `380px` normalized height, and ensures `contact_sheet.png` is present for 1-shot visual inspection.

### Step 1: Snapshot Live Database
Query all rows from `collection://3e9ce150-ad87-80a9-830f-000b635afc70` (or the unfiltered Audit View `view://3e9ce150-ad87-805a-b212-000c1af8df13`) via `notion-query-data-sources` and save to `scratch/existing_db.json`.

### Step 2: Reconcile, Sync Dates, Auto-Export Anki TSV & Generate MCP Payloads
Run the payload builder for target chapter `{N}`:
```bash
python3 -m src.reconcile_and_batch --chapter {N}
```
*(Or to standalone sort `data/vocabulary.json` and regenerate `data/anki.tsv` at any time: `python3 -m src.sync_vocabulary_and_anki`).*

This syncs `manifest.json` dates into `data/vocabulary.json`, **automatically regenerates `data/anki.tsv` via `src/shared.py` (`save_vocabulary(..., auto_export_anki=True)`)**, and writes ready-to-call MCP payloads to `scratch/`:
1. **Bottom-Up Creation (`notion-create-pages`):**
   * Call `notion-create-pages` with `scratch/upload_payload_mcp_create_tier3.json` (save returned pages to `scratch/created_t3.json`).
   * Re-run with `--created-pages scratch/created_t3.json`, then call `notion-create-pages` with `scratch/upload_payload_mcp_create_tier2.json` (save to `scratch/created_t2.json`).
   * Re-run with `--created-pages scratch/created_t3.json scratch/created_t2.json`, then call `notion-create-pages` with `scratch/upload_payload_mcp_create_tier1.json` (save to `scratch/created_t1.json`).
2. **Graduation & Expansion (`notion-update-page`):**
   * Execute each call in `scratch/upload_payload_mcp_update_existing.json` via `notion-update-page`.

### Step 3: 10-Item Handwriting Batch Upload & Dual Attachment
Read the pre-chunked batches in `scratch/upload_payload_handwriting_batches.json`. For each batch `K`:
1. **Issue Tickets:** Call `notion-create-file-upload` (`filename: "{char}.jpg"`) for each item in batch `K`. Save `scratch/batch{K}_tickets.json`:
   ```json
   [{"char": "學", "file_path": "class-notes/my-writing/chapter-6/學.jpg", "file_upload_id": "<uuid>", "upload_url": "<url>", "upload_headers": {"authorization": "..."}}]
   ```
2. **Stream Binaries (`BypassSandbox: true`):**
   ```bash
   python3 -m src.upload_batch scratch/batch{K}_tickets.json
   ```
3. **Commit Attachments:** Call `notion-create-attachment` (`{"source_file_id": "<file_upload_id>"}`) for each ticket in batch `K`.
4. **Attach to Property & Page Body (`allow_async: false`):**
   Generate the exact `update_properties` + `replace_content` calls:
   ```bash
   python3 -m src.reconcile_and_batch \
     --build-attach-payloads scratch/batch{K}_tickets.json \
     --created-pages scratch/created_t2.json scratch/created_t1.json
   ```
   Pass each entry in `scratch/batch{K}_tickets_mcp_attach.json` directly to `notion-update-page`.

---

## 3. Anki 4-Column TSV Auto-Export Rules (`data/anki.tsv`)

Whenever `src/reconcile_and_batch.py` or `src/sync_vocabulary_and_anki.py` saves `data/vocabulary.json`, `export_anki_tsv()` in `src/shared.py` enforces:

1. **Syllable-Based Numbered Pinyin (`convert_to_numbered`):** Never guess Pinyin from Hanzi (which causes tone sandhi and polyphone corruption). Tokenize accented Pinyin straight from `data/vocabulary.json` into numbered syllables (e.g., `nǎr` $\rightarrow$ `nar3`, `nǚ` $\rightarrow$ `nü3`).
2. **Queue Protection Filter:** Only items where `timestamp` is populated and `category` is in `('Vocabulary', 'Proper Noun', 'Phrases')` are exported. Unlearned building blocks in `data/components.json` are strictly excluded.
3. **4-Column TSV Layout & User Mapping:**
   * Field 1 $\rightarrow$ `Hanzi`
   * Field 2 $\rightarrow$ `Pinyin`
   * Field 3 $\rightarrow$ `English` *(Warning: never map `English` to `Tags` in Anki, as space-separated words will pollute Anki tags)*
   * Field 4 $\rightarrow$ `Tags` (`Chapter_{X}`)

---

## 4. Post-Sync Database Integrity Audit (`TASK_D5`)

1. Query unfiltered view `view://3e9ce150-ad87-805a-b212-000c1af8df13` (`mode: "view"`) $\rightarrow$ `scratch/full_db_audit.json`.
2. Query filtered view `view://3e9ce150-ad87-8002-92f9-000c2755be66` (`By chapter`, `mode: "view"`) $\rightarrow$ `scratch/filtered_view_audit.json`.
3. Run the audit script:
```bash
python3 -m src.audit_database scratch/full_db_audit.json \
  --filtered-view-json scratch/filtered_view_audit.json \
  --chapter {N}
```
*(Enforces: 0 duplicate Hanzi, 0 expiring S3 URLs, 0 unattached disk crops, 0 derivatives with Chapter/Timestamp/Handwriting, 100% syllabus Chapter & Timestamp coverage, and 0 missing rows in Notion's filtered view index).*

---

## 5. Status Dashboard Update (`TASK_D6`)

After the database integrity audit (`TASK_D5`) succeeds, the Notion Status Dashboard page (`402ce150-ad87-80a1-bd15-f371ad9a974a`) and `status/README.md` must be synchronized:

1. **Build Dashboard Payload:**
   ```bash
   python3 -m src.update_notion_status_page
   ```
2. **Update Notion Dashboard Page:**
   Pass `scratch/notion_status_payload.json` (`page_id: "402ce150-ad87-80a1-bd15-f371ad9a974a"`, `command: "replace_content"`) directly to `notion-update-page`.
3. **Record Status:**
   ```bash
   python3 -m src.check_status --mark-notion-synced {N}
   ```
