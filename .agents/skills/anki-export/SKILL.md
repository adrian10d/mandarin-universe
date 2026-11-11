---
name: anki-export
description: >-
  Exports Mandarin vocabulary from data/vocabulary.json to an Anki-compatible
  import file (data/anki.tsv). Filters out unlearned building blocks, applies robust syllable-based Pinyin
  numbered conversion (via pinyin_helper.py) to prevent tone sandhi errors, and outputs a strict
  4-column layout (Hanzi, Pinyin, English, Tags).
---

# Mandarin Anki Export Protocol

This skill dictates the process of exporting vocabulary from `data/vocabulary.json` into a clean, Anki-ready import file (`data/anki.tsv`).

## The Export Script

The authoritative script for generating the Anki file is located at `scripts/generate_anki_import.py` within this skill. It natively handles filtering, Pinyin formatting, and output structuring.

When a user requests to update their Anki import files, simply execute this script:
```bash
python3 .agents/skills/anki-export/scripts/generate_anki_import.py
```
*(Alternatively, calling `shared.py` `save_vocabulary()` automatically regenerates `data/anki.tsv` in lockstep).*

---

## 1. Pinyin Numbered Conversion (The `pinyin_helper.py` Mandate)

> [!CRITICAL]
> **Never Guess Pinyin from Hanzi (No `pypinyin(hanzi)`)**
> Libraries like `pypinyin` attempt to guess pronunciation from characters, resulting in catastrophic tone sandhi errors (e.g. guessing `bu4 ke4 qi4` instead of `bu2 ke4 qi4`), lost alternative pronunciations, and polyphone mistakes.

ALWAYS parse the manual, accented Pinyin straight from `data/vocabulary.json` using the `scripts/pinyin_helper.py` script. It safely tokenizes contiguous accented syllables and converts them to numbered pinyin while respecting standard rules (e.g., Erhua `nǎr` -> `nar3`).

## 2. Filtering Unlearned & Junk Items

Anki queues must be protected from unlearned building blocks. The export script MUST filter the dataset to ONLY include items where:
1. `Timestamp` is populated (proving it was officially learned).
2. `Category` is in `['Vocabulary', 'Proper Noun', 'Phrases']` (`SYLLABUS_CATEGORIES` from `.agents/scripts/shared.py`).

Unlearned radicals and components are kept in `data/components.json` and are never exported to Anki flashcards.

## 3. Strict 4-Column Output Format

Anki only needs core fields. Do NOT output bulky `Notes` or `Context` fields that the user does not use in their templates.
The output `data/anki.tsv` file contains exactly 4 tab-separated columns:
1. `Hanzi`
2. `Pinyin` (Numbered format via `pinyin_helper.py`)
3. `English`
4. `Tags` (Formatted strictly as `Chapter_{X}`)

## 4. Anki Import Mapping Guidelines for the User

When providing instructions to the user on how to import the generated file into Anki, you MUST instruct them to map the columns precisely:
- **Field 1** ➔ mapped to `Hanzi`
- **Field 2** ➔ mapped to `Pinyin`
- **Field 3** ➔ mapped to `English`
- **Field 4** ➔ mapped to `Tags`

> [!CAUTION]
> **Warn the user to NEVER map the `English` field to `Tags`.**
> Because Anki separates tags by spaces, mapping English definitions to Tags will permanently pollute their Anki database with a separate tag for every single English word (e.g. `to`, `play`, `water`, `radical`).
