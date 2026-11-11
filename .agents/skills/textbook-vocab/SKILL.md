---
name: textbook-vocab
description: >-
  Parses and extracts Mandarin vocabulary tables from textbook scan PDFs, generates official MOE
  stroke order URLs, decomposes characters into 1-level-deep building blocks (Radicals, Components,
  Characters), and maintains data/vocabulary.json and data/components.json. Use when ingesting textbook vocabulary pages
  or updating the master vocabulary repository.
---

# Mandarin Textbook Vocabulary Pipeline (Track A)

This skill extracts vocabulary from scanned textbook pages, enriches items with MOE Stroke Order guides, decomposes them into 1-level-deep building blocks, and maintains the project's single source of truth (SSOT) data files.

---

## 1. Pipeline Directory Structure

```
Mandarin NTNU/
├── data/
│   ├── static/
│   │   └── dictionary.jsonl                   # MakeMeAHanzi decomposition dictionary
│   ├── vocabulary.json                        # Syllabus Curriculum (SSOT)
│   ├── components.json                        # Building Blocks (Radicals/Components)
│   └── anki.tsv                               # Auto-synchronized Anki flashcard deck
├── vocabulary/
│   └── book-scans/                            # Scanned textbook PDFs
│       └── vocabulary-chapter-{N}.pdf
└── .agents/skills/textbook-vocab/
    ├── SKILL.md
    └── scripts/
        └── extract_book_vocab.py              # CLI helper to format vocab records & MOE URLs
```

---

## 2. Extraction & Enrichment Steps

### Step 1: Parse Vocabulary Table from PDF Scan
1. Open and parse vocabulary pages in `vocabulary/book-scans/vocabulary-chapter-{N}.pdf`.
2. Extract the canonical fields:
   * `character`: Traditional Hanzi characters (e.g. `咖啡`, `先生`, `喜歡`).
   * `pinyin`: Tone-accented Pinyin (e.g. `kāfēi`, `xiānsheng`, `xǐhuān`).
   * `zhuyin`: Scanned Zhuyin (Bopomofo) column (e.g. `ㄎㄚ ㄈㄟ`, `ㄉㄢˋ ㄕˋ`).
   * `english`: English gloss definition from the textbook.
   * `part_of_speech`: Grammatical classification (`N`, `V`, `Vs`, `V-sep`, `M`, `Adv`, etc.).
   * `chapter`: Current chapter number (integer).
   * `category`: Primary category (`Vocabulary`, `Proper Noun`, or `Phrases`).

### Step 2: Dual-Column Zhuyin Tone Cross-Check (Mandatory Verification)

Vision OCR models frequently drop diacritics over `i` (mistaking `ì` for a regular dotted `i`, e.g. reading `dànshì` as `dànshi`). To prevent silent tone errors from poisoning downstream Anki and Quiz generation, **cross-check Pinyin tones against the scanned Zhuyin column per syllable**:

1. **Check Against Zhuyin Rather Than Deducing Phonetics:**
   Do not deduce full Pinyin spelling from Zhuyin. Instead, simply extract each syllable's tone from Pinyin and verify it against the tone mark on the corresponding Zhuyin block:
   * **Tone 1:** No mark (or space)
   * **Tone 2:** `ˊ` (rising tone)
   * **Tone 3:** `ˇ` (caron / dipping tone)
   * **Tone 4:** `ˋ` (falling tone)
   * **Tone 5:** `˙` (neutral tone dot)

2. **Tone Reconciliation Rules:**
   * **Match:** If Pinyin Tone == Zhuyin Tone, the syllable tone is verified.
   * **OCR Dropped Accent (Pinyin Tone 5 vs Zhuyin Tone 1–4):**
     If the Pinyin syllable is unaccented (read as Tone 5) but the Zhuyin block has an active tone mark (e.g., Pinyin `shi` vs Zhuyin `ㄕˋ` with `ˋ`), Zhuyin proves the OCR dropped the vowel accent. **Auto-correct the Pinyin vowel accent to match Zhuyin** (`shi` $\rightarrow$ `shì`).
   * **Conflicting Active Tones (e.g., Tone 2 vs Tone 3):**
     Flag the character for review; do not silently write ambiguous tones.

### Step 3: Format MOE Stroke Order Search URLs & Validate (`extract_book_vocab.py`)
`scripts/extract_book_vocab.py` is a **record formatter and Zhuyin tone verifier** (callable from Python via `format_vocab_item()` / `cross_check_pinyin_with_zhuyin()` or via CLI for single entries). It does **not** perform PDF OCR or write directly to data files; the `vocab-extractor` agent performs multimodal OCR on the PDF scan, verifies each entry through `extract_book_vocab.py`, decomposes building blocks via `data/static/dictionary.jsonl`, and writes the records to `data/vocabulary.json` and `data/components.json`:
```bash
python3 .agents/skills/textbook-vocab/scripts/extract_book_vocab.py \
  --char "但是" \
  --pinyin "dànshi" \
  --zhuyin "ㄉㄢˋ ㄕˋ" \
  --english "but, however" \
  --chapter 8 \
  --pos "Conj" \
  --category "Vocabulary" \
  --id "ch8_014" \
  --components "但,是"
```
URL Format: `https://stroke-order.learningweb.moe.edu.tw/searchW.jsp?ID2=1&WORD={Character}` (with URL encoding).

---

## 3. Building Block Knowledge Graph Decomposition

To create focused, progressive learning without infinite recursion, decompose vocabulary words **exactly 1 level deep** across 3 tiers using `dictionary.txt`:

```
Tier 1: Compound Words (Category: Vocabulary / Proper Noun / Phrases)
        │
        ▼ (Components relation)
Tier 2: Constituent Single Characters (Category: Character)
        │
        ▼ (Components relation)
Tier 3: Leaves (Category: Radical or Component)
        [Components: [] - recursion stops here]
```

### Invariants & Rules:
1. **Tier 1 (Compounds):** `Components` links only to its constituent single characters (Tier 2).
2. **Tier 2 (Single Characters):** `Components` links only to its primary radical and structural component (Tier 3).
3. **Tier 3 (Leaves):** Kangxi roots (`Radical`) and sub-character structural pieces (`Component`). Their `Components` array is empty `[]`.

---

## 4. The Unlearned Derivative & Empty Timestamp Convention

> [!CRITICAL]
> **1. Building Blocks (`Radical`, `Component`, `Character`):**
> * Maintained in `data/components.json`.
> * These entries omit chapter and timestamp to ensure they remain recognized as unlearned structural components in Notion and are excluded from Anki study queues.
> 
> **2. Syllabus Items (`Vocabulary`, `Proper Noun`, `Phrases`):**
> * Maintained in `data/vocabulary.json`.
> * Receive `chapter: {N}` (integer), while `timestamp` **MUST be initialized to empty string `""`** during initial extraction.
> * The `timestamp` is populated strictly from class notes PDFs (`manifest.json`) when `.agents/skills/notion-sync/scripts/reconcile_and_batch.py` runs. **Never auto-fill today's date.**

---

## 5. Vocabulary & Components Storage

Data files in `data/` stay synchronized whenever new vocabulary is extracted or timestamps are reconciled:
1. `data/vocabulary.json` — canonical JSON array of syllabus objects (with `components` array and optional `jpg_path`).
2. `data/components.json` — canonical JSON array of unlearned building blocks.
3. `data/anki.tsv` — 4-column TSV consumed by Anki, automatically regenerated by `shared.py` `save_vocabulary()`.

### Record Format
```json
{
  "chapter": 1,
  "category": "Vocabulary",
  "character": "咖啡",
  "pinyin": "kāfēi",
  "english": "coffee",
  "part_of_speech": "N",
  "timestamp": "",
  "stroke_url": "https://stroke-order.learningweb.moe.edu.tw/searchW.jsp?ID2=1&WORD=%E5%92%96%E5%95%A1",
  "components": ["咖", "啡"]
}
```
