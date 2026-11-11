---
name: Ingest vocabulary
about: Ingest a textbook chapter through vocabulary extraction, handwriting crops, Notion sync, and Anki export
title: "Ingest vocabulary - textbook {book_id} chapter: {chapter_number}"
labels: ''
assignees: ''
---

# Ingest vocabulary - textbook {book_id} chapter: {chapter_number}

- [ ] **1. Textbook Vocabulary:** Extracted and verified in `data/vocabulary.json`
- [ ] **2. Student Handwriting:** Worksheets 600 DPI rasterized & cropped in `class-notes/my-writing/chapter-{N}/`
- [ ] **3. Date Reconciliation:** Learning dates matched from class notes to `data/vocabulary.json`
- [ ] **4. Notion Cloud Sync:** Knowledge graph pages seeded & handwriting images uploaded
- [ ] **5. Database Integrity Audit:** Verified with zero broken links & recorded in `status/ledger.json`
- [ ] **6. Anki Flashcards:** Exported and verified in `data/anki.tsv`
- [ ] **7. Status Dashboard:** Notion status dashboard updated
