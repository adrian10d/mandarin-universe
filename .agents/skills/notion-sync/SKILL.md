---
name: notion-sync
description: Reconciles textbook vocabulary with handwriting crops (data/vocabulary.json + manifest.json), syncs learning dates, auto-exports the 4-column Anki TSV (data/anki.tsv via src/reconcile_and_batch.py or src/sync_vocabulary_and_anki.py), seeds Notion pages bottom-up in 10-item upload batches, audits Notion database integrity (src/audit_database.py), and updates the Notion Status Dashboard & root README.md. Use when reconciling dates, exporting Anki flashcards, syncing Notion cards/images, or auditing Notion.
---

# Reconciliation, `data/anki.tsv` Export & Notion Cloud Sync (`notion-sync`, Tracks C & D)

**Inputs:** `data/vocabulary.json`, `data/components.json`, `class-notes/my-writing/chapter-{N}/manifest.json` (or `class-notes/my-writing/book-{BOOK}/chapter-{N}/manifest.json` for future volumes)
**Outputs:** Synced timestamps/`jpg_path` in `data/vocabulary.json`, regenerated `data/anki.tsv` (`Book_{book}::Chapter_{NN}` tags), live Notion pages + attachments, updated `Pipeline Status` DB + Status Dashboard, updated `ingestion_status.json` + root `README.md`
**Scripts:** `src/reconcile_and_batch.py`, `src/sync_vocabulary_and_anki.py`, `src/verify_harness.py`, `src/upload_batch.py`, `src/audit_database.py`, `src/update_notion_status_page.py`, `src/check_status.py` | **Schema & IDs:** [`references/notion_schema.md`](references/notion_schema.md)

Read [`references/notion_schema.md`](references/notion_schema.md) first for all Notion database/view UUIDs, Option A body format, `allow_async: false`, and batch constraints. Use `./venv/bin/python`.

---

## Step 1: Pre-Notion QA, Reconciliation & `data/anki.tsv` Export (`TASK_C1` / `TASK_C2`)

1. **Snapshot Live Notion Database:** Query the unfiltered view URL (`mode: "view"`, UUID in `references/notion_schema.md`) using `notion-query-data-sources` and save rows JSON to `scratch/existing_db.json`.
2. **Pre-Notion Visual & Regression Check:** Run `./venv/bin/python -m src.verify_harness --book {BOOK} --chapter {N}` to confirm crop geometry, manifest integrity, and Ch 1–9 golden compatibility before cloud mutations.
3. **Reconcile & Build Batch Payloads (`TASK_C1`):**
   ```bash
   ./venv/bin/python -m src.reconcile_and_batch --book {BOOK} --chapter {N} --existing-db scratch/existing_db.json
   ```
   This matches `manifest.json` dates/crops for `(book, chapter)` -> `data/vocabulary.json`, sorts JSON stores, auto-exports `data/anki.tsv` (`4 columns: hanzi, pinyin, english, tags` with `Book_{book}::Chapter_{NN}` hierarchical tags), and emits `scratch/upload_payload_mcp_create_tier3.json`, `..._tier2.json`, `..._tier1.json`, `..._mcp_update_existing.json`, and `..._handwriting_batches.json` (10 items/batch).
   *(Standalone Anki/vocab re-sort without Notion batching: `./venv/bin/python -m src.sync_vocabulary_and_anki`, `TASK_C2`.)*

---

## Step 2: Bottom-Up Notion Page Seeding (`TASK_D1`)

Execute `notion-create-pages` synchronously (`"allow_async": false`) strictly bottom-up so `Components` relation UUIDs resolve before dependents are built:
1. **Tier 3 (`Radicals` / `Components`):** Create from `scratch/upload_payload_mcp_create_tier3.json`; save returned `{"Hanzi": "<uuid>"}` map (or raw `{"pages": [...]}` response) to `scratch/created_t3.json`.
2. **Tier 2 (`Characters`):** If Tier 3 added pages, rebuild payloads passing `--created-pages scratch/created_t3.json` so Tier 2 `Components` resolve; create Tier 2 pages -> `scratch/created_t2.json`.
3. **Tier 1 (`Syllabus`) & Existing Updates:** Rebuild passing `--created-pages scratch/created_t3.json scratch/created_t2.json`, create Tier 1 pages -> `scratch/created_t1.json`, and execute any `update_properties` calls in `scratch/upload_payload_mcp_update_existing.json` with `"allow_async": false`.

---

## Step 3: Safe 10-Item Batch Handwriting Upload (`TASK_D1`)

Iterate sequentially over each batch slice (`BATCH_SIZE = 10`) in `scratch/upload_payload_handwriting_batches.json`:
1. Call `notion-create-attachment` (or upload-ticket creation) for each batch item and write a ticket array to `scratch/batch{K}_tickets.json`:
   ```json
   [{"char": "字", "pinyin": "zì", "page_id": "<dashed-uuid>", "file_path": "class-notes/my-writing/chapter-10/字.jpg", "file_upload_id": "<upload-uuid>", "upload_url": "https://...", "upload_headers": {}}]
   ```
   *(Omit `page_id` only if passing `--created-pages` below; `upload_batch.py` sets `"already_uploaded": true` per ticket as it uploads.)*
2. Stream local JPEGs to Notion CDN:
   ```bash
   ./venv/bin/python -m src.upload_batch scratch/batch{K}_tickets.json
   ```
3. Build synchronous attach calls (Sets `Handwriting` file_upload + Option A body `# {Char} - {Pinyin}\n\n![{Char}](file-upload://{id})`, `"allow_async": false`):
   ```bash
   ./venv/bin/python -m src.reconcile_and_batch \
     --build-attach-payloads scratch/batch{K}_tickets.json \
     --existing-db scratch/existing_db.json \
     --created-pages scratch/created_t3.json scratch/created_t2.json scratch/created_t1.json
   ```
4. Execute every generated call in `scratch/batch{K}_tickets_mcp_attach.json` via `notion-update-page` (verify `"allow_async": false` on all calls).

---

## Step 4: Database Integrity Audit (`TASK_D2`)

Re-fetch **both** Notion views into `scratch/full_db_audit.json` (unfiltered view) and `scratch/by_chapter.json` (filtered "By chapter" view) from `references/notion_schema.md`, then run:
```bash
./venv/bin/python -m src.audit_database scratch/full_db_audit.json \
  --strict-handwriting \
  --filtered-view-json scratch/by_chapter.json \
  --book {BOOK} \
  --chapter {N}
```
Required pass criteria: `0` duplicate titles, `0` broken S3 URLs, `0` unattached crops on disk, `0` non-legacy cards missing `Book`, and verified filtered-view sync. Fix any anomaly and re-audit until exit code `0`.

---

## Step 5: Status Dashboard & Pipeline Status DB Sync (`TASK_D3`)

1. Query the Notion `Pipeline Status` DB (`view://418ce150-ad87-809b-b485-000ce3123ce1`, `mode: "view"`) into `scratch/existing_status_db.json`, then generate the dashboard & DB sync payloads:
   ```bash
   ./venv/bin/python -m src.update_notion_status_page --existing-status-db scratch/existing_status_db.json
   ```
2. Apply row updates/creates in `scratch/notion_status_db_payload.json` (`notion-update-page` / `notion-create-pages`, `"allow_async": false`, matched by `(Book, Ch)`) and apply `scratch/notion_status_payload.json` with `notion-update-page` (`"allow_async": false`, preserving the inline `<database>` tag).
3. Record completion in `ingestion_status.json` (`summary.notion_synced_chapters`) and auto-sync root `README.md`:
   ```bash
   ./venv/bin/python -m src.check_status --mark-notion-synced {BOOK}:{N}
   ```
4. Verify zero regressions with `./venv/bin/pytest tests/test_vocabulary_sync.py tests/test_doc_parity.py`.
