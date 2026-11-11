# Ingest vocabulary - textbook {book_id} chapter: {chapter_number}

Closes #{issue_number}

### 📊 Ingestion Progress

| Stage | Process | Target Goal | Current Progress | Status | Notes |
| :--- | :--- | :---: | :---: | :---: | :--- |
| **1. Textbook Vocab** | `textbook-vocab` (Track A) | **{N} words (Goal)** | {N} extracted | ✅ Done | {N} syllabus words, {M} components |
| **2. Handwriting Crops** | `handwriting-crop` (Track B) | {N} character crops | 0 / {N} | ⏳ Pending Notes | Awaiting class note PDFs |
| **3. Date Reconciliation** | `notion-sync` (Track C) | {N} learning dates | 0 / {N} | ⏸️ Blocked | Matches handwriting dates to vocab |
| **4. Notion Cloud Sync** | `notion-sync` (Track D) | {N} cards seeded | 0 / {N} | ⏸️ Blocked | 10-item batch image upload |
| **5. Database Integrity Audit** | `notion-sync` (Track D) | 0 broken relations | Unaudited | ⏸️ Blocked | `audit_database.py` verification |
| **6. Anki Flashcard Export** | `anki-export` (Track E) | {N} study cards | 0 / {N} | ⏸️ Blocked | Auto-synced `data/anki.tsv` |
| **7. Status Dashboard** | `notion-sync` (Track D) | Live status synced | Unsynced | ⏸️ Blocked | Notion status page updated |

### ✅ Pre-Merge Verification Checklist
- [ ] **1. Textbook Vocabulary:** Extracted and verified in `data/vocabulary.json`
- [ ] **2. Student Handwriting:** Worksheets 600 DPI rasterized & cropped in `class-notes/my-writing/chapter-{N}/`
- [ ] **3. Date Reconciliation:** Learning dates matched from class notes to `data/vocabulary.json`
- [ ] **4. Notion Cloud Sync:** Knowledge graph pages seeded & handwriting images uploaded
- [ ] **5. Database Integrity Audit:** Verified with zero broken links & recorded in `status/ledger.json`
- [ ] **6. Anki Flashcards:** Exported and verified in `data/anki.tsv`
- [ ] **7. Status Dashboard:** Notion status dashboard updated
