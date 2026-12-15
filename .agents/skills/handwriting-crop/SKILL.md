---
name: handwriting-crop
description: Extracts, crops, and standardizes handwritten Mandarin practice boxes from class notes PDFs using automatic 600 DPI 16x9 template grid detection, proportional 70px padding, 380px height resizing, data/crops.json updates, and contact_sheet.png QA montages (Track B: TASK_B1–B3).
---

# Handwriting Practice Box Cropping & QA (`handwriting-crop`, Track B)

**Inputs:** `class-notes/{BOOK}/ch-{N}/*.pdf` (16 rows x 9 columns grid worksheets)
**Outputs:** `crops/{BOOK}/ch-{N}/*.jpg` (`380px` height), `data/crops.json`, `contact_sheet.png`
**Scripts:** `src/extract_handwriting.py`, `src/render_contact_sheet.py`

Use `./venv/bin/python` for all commands.

---

## Step 1: Inspect PDFs & Build Sequential Per-PDF `words.json`

Process each deposited PDF in the chapter notes folder **sequentially** (never overwrite prior `data/crops.json` entries for `{BOOK}:{N}` from earlier notes):
1. Inspect every page of a target PDF visually (`page` is **strictly 1-based**, e.g. `1`, `2`, `3`).
2. Identify handwritten words and their grid positions using **0-based** `row` (`0..15`) and **0-based** `col` (`0..8`, inclusive of columns 0 through 8 on the 9-column template).
   * **Hard-Error Rule — Missing or Incomplete Characters:** Cross-check every handwritten row against both the worksheet's left-column Pinyin/English prompt and (when available) the chapter's vocabulary in `data/vocabulary.json`. If **any** character of a word is blank or unwritten on the PDF (e.g., prompt `shíjiān` / `時間` with only `時` written and `col: 1` blank), **NEVER** truncate, downgrade, or skip the word (do **NOT** emit `{"name": "時", "char_count": 1}`). Immediately **ABORT** with `STATUS: ERROR — INCOMPLETE HANDWRITING` reporting the exact PDF, page, row, column, expected word, and missing character(s) so the user can fix the source PDF.
   * *10-Column Edge Clamping (`col: 9`):* When writing overflows slightly into a 10th horizontal box on a row (e.g., numbers `一`–`十`), specify `"col": 9`; `src/extract_handwriting.py` clamps the boundary cleanly to the worksheet edge.
   * For multi-character words, set `"char_count"` to the number of consecutive horizontal boxes spanned (`row, col .. col + char_count - 1`), which must strictly equal `len(name)`. Pass `null` entries when using flat row-sequential arrays without explicit coordinates.
3. Write a per-PDF coordinate file `scratch/ch{N}_note{K}_words.json`:
   ```json
   [
     {"name": "方便", "char_count": 2, "row": 0, "col": 0, "page": 1},
     {"name": "時間", "char_count": 2, "row": 1, "col": 0, "page": 2},
     {"name": "十", "char_count": 1, "row": 15, "col": 9, "page": 2}
   ]
   ```

---

## Step 2: Run Auto Grid Detection & Cropping (`TASK_B2`)

Run `src/extract_handwriting.py` for each PDF in sequence. By default it detects the outer template frame at 600 DPI, applies **atomic pre-write hard-error validation** before writing any files, applies symmetric proportional padding, resizes to `380px` height, parses dates from the PDF filename (`--date YYYY-MM-DD` optional), **merges** cleanly into `data/crops.json` (keyed by `<book>:<chapter>`), and regenerates `contact_sheet.png`:

* **Built-in Hard-Error Validation Gate (`src/extract_handwriting.py`):** Exits non-zero without writing any JPGs, updating `data/crops.json`, or rendering `contact_sheet.png` if any entry fails:
  1. **Per-cell ink presence:** Every individual character square `col .. col + char_count - 1` must contain ink (`min(R, G, B) < 110` ratio >= `0.30%`); any blank/unwritten character slot aborts extraction with the exact missing character and grid coordinate.
  2. **Character-count parity:** `len(name)` must equal `char_count`.
  3. **Partial chapter-vocabulary substring guard:** When the chapter exists in `data/vocabulary.json`, rejects any unlisted proper substring of a chapter vocabulary word (e.g., `時` for `時間`) unless the full word is extracted on the same `(page, row)` as an intentional sub-crop.

```bash
./venv/bin/python -m src.extract_handwriting \
  --pdf "class-notes/{BOOK}/ch-{N}/Mandarin 261015 Note.pdf" \
  --words-json scratch/ch{N}_note1_words.json \
  --out-dir "crops/{BOOK}/ch-{N}"
```
*(Pass `--no-contact-sheet` on intermediate PDFs if processing multiple PDFs back-to-back, then run `./venv/bin/python -m src.render_contact_sheet --book {BOOK} --chapter {N}` after the final PDF so `contact_sheet.png` renders all chapter crops together.)*

---

## Step 3: Contact-Sheet Visual QA & Escalation (`TASK_B3`)

1. Inspect `crops/{BOOK}/ch-{N}/contact_sheet.png` visually to verify:
   * Zero truncated radical edges or adjacent character bleed into boxes.
   * Every crop label matches the handwritten strokes in its thumbnail.
   * Any character mismatch (e.g. off-by-one `row`/`col`) is corrected in `words.json` and re-extracted immediately.
2. **When to Escalate (`Model: "flash"` -> `"pro"`):** Recommend or retry with `Model: "pro"` if worksheets contain heavy stroke overlap across cell borders, torn margins, faint pencil/stylus contrast, rotated pages, or >2 uncertain character identifications on `contact_sheet.png`.
