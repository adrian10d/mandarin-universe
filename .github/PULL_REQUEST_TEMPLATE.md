# Ingest vocabulary - textbook {book_id} chapter: {chapter_number}

Closes #{issue_number}

### Ingestion Checklist
<!-- STRICT INVARIANT: Keep each stage unchecked (- [ ]) until 100% complete ({N}/{N}). Track partial progress exclusively via the count tag ` k/{N} `. Never mark [x] on incomplete stages. -->
- [ ] **1. Textbook Vocab:** **{N}** extracted `({N} syllabus words, {M} building blocks)`
- [ ] **2. Handwriting Crops:** ` 0/{N} ` cropped — awaiting class notes in `class-notes/chapter-{N}/`
- [ ] **3. Date Reconciliation:** ` 0/{N} ` dated — matches handwriting dates to `data/vocabulary.json` (`reconcile_and_batch.py`)
- [ ] **4. Anki Flashcard Export:** ` 0/{N} ` synced — auto-exported to `data/anki.tsv` (`reconcile_and_batch.py` / `sync_vocabulary_and_anki.py`)
- [ ] **5. Notion Cloud Sync:** ` 0/{N} ` uploaded — safe 10-item batch sync
- [ ] **6. Database Integrity Audit:** `0 errors` — verified via `audit_database.py`
- [ ] **7. Status Dashboard:** live Notion status page updated

---

### Additional Changes (Engine, Tooling, Skills & Documentation)
<!-- MANDATORY: If this branch contains changes beyond chapter vocabulary ingestion (e.g. engine scripts, specialist subagents, CI tests, skills, rules), summarize them here. If purely chapter ingestion, write 'None'. -->
