---
name: textbook-vocab
description: Parses and extracts Mandarin vocabulary tables from textbook scan PDFs, cross-checks Zhuyin tones, generates official MOE stroke order URLs, decomposes characters into 1-level-deep building blocks (Radicals, Components, Characters), and updates sorted data/vocabulary.json, data/components.json, and data/anki.tsv via save_vocabulary()/save_components(). Use when ingesting textbook vocabulary scans or updating the master repository.
---

# Textbook Vocabulary Extraction & 1-Level Decomposition (`textbook-vocab`, Track A)

**Inputs:** `vocabulary/book-scans/vocabulary-chapter-{N}.pdf` (legacy `1-1`/`1-2`) or `vocabulary/book-scans/book-{BOOK}/vocabulary-chapter-{N}.pdf` (future volumes), `data/static/dictionary.jsonl`
**Outputs:** Sorted `data/vocabulary.json`, `data/components.json`, and auto-synced `data/anki.tsv`
**Scripts & Helpers:** `src/extract_book_vocab.py`, `src/shared.py` (`save_vocabulary`, `save_components`)

Read the deposited chapter PDF in vision mode and follow this procedure using `./venv/bin/python`.

---

## Step 1: Parse Textbook Vocabulary & Cross-Check Tones

Extract every row from `Vocabulary`, `Proper Noun`, and `Phrases` tables cleanly:
* Format and verify Zhuyin-against-Pinyin tones + official MOE Stroke Order URL via:
  ```bash
  ./venv/bin/python -m src.extract_book_vocab \
    --char "字詞" --pinyin "pīnyīn" --zhuyin "ㄓㄨˋ ㄧㄣ" \
    --english "gloss" --book {BOOK} --chapter {N} --pos "N" --category "Vocabulary" \
    --components "c1,c2"
  ```
* Keep textbook glosses complete, preserve Taiwan traditional orthography, use comma/slash-free clean strings where appropriate, and keep `timestamp: ""` / `jpg_path: ""` empty until class note crops arrive (never guess dates).

---

## Step 2: 1-Level Building-Block Decomposition & Tier 2 Promotion

Decompose syllabus vocabulary strictly **1 level deep** into Notion Knowledge Graph building blocks (`data/components.json`):
1. **Multi-character syllabus words (`Vocabulary` / `Proper Noun` / `Phrases`, length >= 2):** `components` = list of unique **individual Hanzi characters** inside the word (excluding non-Hanzi punctuation).
2. **Every constituent single Hanzi character (length == 1):**
   * If a sub-component appears as an already-known syllabus word, link directly to it.
   * Otherwise inspect `data/static/dictionary.jsonl` (`tests/test_data_integrity.py`) to obtain verified constituent radicals/components:
     * **Radicals (`category: "Radical"`) & `ATOMIC_BASE_CHARS`:** Irreducible leaves (`components: []`). Never over-split base atomic glyphs defined in `ATOMIC_BASE_CHARS` (`tests/test_data_integrity.py`).
     * **Tier 2 Compound Character Promotion (`category: "Character"`):** Any unlearned non-radical single character not in `ATOMIC_BASE_CHARS` that has `>= 2` subparts in `data/static/dictionary.jsonl` **MUST** have a Tier 2 entry in `data/components.json` with its own 1-level `components` list (`Radicals` / `Components`).
     * Do NOT mix multi-level grandchildren directly onto a Tier 1 word; attach Tier 2 `Character` cards to Tier 1 words and attach Tier 3 `Radical`/`Component` leaves to Tier 2 cards.

---

## Step 3: Canonical Save, Auto-Export & Validation

Always persist edits through **`save_vocabulary()`** and **`save_components()`** in `src/shared.py` (never dump raw unsorted JSON manually):
* `save_vocabulary(vocab_items)` validates Pydantic models (`VocabEntry`), enforces canonical 11-field key ordering (including `book`), sorts deterministically by `(ChapterRef(book, chapter), character)`, writes `data/vocabulary.json`, and auto-exports `data/anki.tsv` with hierarchical `Book_{book}::Chapter_{NN}` tags.
* `save_components(comp_items)` validates `ComponentEntry`, normalizes 6-field key ordering, sorts cleanly, and writes `data/components.json`.
* Verify schema, Tier 2 promotion, and decomposition integrity immediately after saving:
  ```bash
  ./venv/bin/pytest tests/test_data_integrity.py tests/test_vocabulary_sync.py
  ```

---

## Step 4: Canonical JSON Formats

**`data/vocabulary.json` entry (exact 11-key canonical order):**
```json
{
  "character": "方便",
  "pinyin": "fāngbiàn",
  "english": "convenient",
  "book": "1-2",
  "chapter": 8,
  "category": "Vocabulary",
  "part_of_speech": "Vs",
  "stroke_url": "https://stroke-order.learningweb.moe.edu.tw/searchW.jsp?ID2=1&WORD=%E6%96%B9%E4%BE%BF",
  "timestamp": "",
  "jpg_path": "",
  "components": ["方", "便"]
}
```

**`data/components.json` entry (exact 6-key canonical order):**
```json
{
  "character": "口",
  "pinyin": "kǒu",
  "english": "mouth",
  "category": "Radical",
  "stroke_url": "https://stroke-order.learningweb.moe.edu.tw/searchW.jsp?ID2=1&WORD=%E5%8F%A3",
  "components": []
}
```
