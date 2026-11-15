---
name: handwriting-crop
description: Extracts, crops, and standardizes handwritten Mandarin practice boxes from class notes PDFs using automatic 600 DPI 16x9 template grid detection, proportional 70px padding, 380px height resizing, manifest.json updates, and contact_sheet.png QA montages (Track B: TASK_B1–B3).
---

# Handwriting Practice Box Cropping & QA (`handwriting-crop`, Track B)

**Inputs:** `class-notes/chapter-{N}/*.pdf` (legacy `1-1`/`1-2`) or `class-notes/book-{BOOK}/chapter-{N}/*.pdf` (future volumes; 16 rows x 9 columns grid worksheets)
**Outputs:** `class-notes/my-writing/chapter-{N}/*.jpg` or `class-notes/my-writing/book-{BOOK}/chapter-{N}/*.jpg` (`380px` height), `manifest.json`, `contact_sheet.png`
**Scripts:** `src/extract_handwriting.py`, `src/render_contact_sheet.py`

Use `./venv/bin/python` for all commands.

---

## Step 1: Inspect PDFs & Build Sequential Per-PDF `words.json`

Process each deposited PDF in the chapter notes folder **sequentially** (never overwrite prior `manifest.json` entries from earlier notes):
1. Inspect every page of a target PDF visually (`page` is **strictly 1-based**, e.g. `1`, `2`, `3`).
2. Identify handwritten words and their grid positions using **0-based** `row` (`0..15`) and **0-based** `col` (`0..8`, inclusive of columns 0 through 8 on the 9-column template).
   * *10-Column Edge Clamping (`col: 9`):* When writing overflows slightly into a 10th horizontal box on a row (e.g., numbers `一`–`十`), specify `"col": 9`; `src/extract_handwriting.py` clamps the boundary cleanly to the worksheet edge.
   * For multi-character words, set `"char_count"` to the number of consecutive horizontal boxes spanned (`row, col .. col + char_count - 1`). Pass `null` entries when using flat row-sequential arrays without explicit coordinates.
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

Run `src/extract_handwriting.py` for each PDF in sequence. By default it detects the outer template frame at 600 DPI, applies symmetric proportional padding, resizes to `380px` height, parses dates from the PDF filename (`--date YYYY-MM-DD` optional), **merges** cleanly into `manifest.json`, and regenerates `contact_sheet.png`:

```bash
./venv/bin/python -m src.extract_handwriting \
  --pdf "class-notes/chapter-{N}/Mandarin 261015 Note.pdf" \
  --words-json scratch/ch{N}_note1_words.json \
  --out-dir "class-notes/my-writing/chapter-{N}"
```
*(For volumes after `1-2`, pass `class-notes/book-{BOOK}/chapter-{N}/...` and `class-notes/my-writing/book-{BOOK}/chapter-{N}`. Pass `--no-contact-sheet` on intermediate PDFs if processing multiple PDFs back-to-back, then run `./venv/bin/python -m src.render_contact_sheet --book {BOOK} --chapter {N}` after the final PDF so `contact_sheet.png` renders all chapter crops together.)*

---

## Step 3: Contact-Sheet Visual QA & Escalation (`TASK_B3`)

1. Inspect `class-notes/my-writing/chapter-{N}/contact_sheet.png` visually to verify:
   * Zero truncated radical edges or adjacent character bleed into boxes.
   * Every crop label matches the handwritten strokes in its thumbnail.
   * Any character mismatch (e.g. off-by-one `row`/`col`) is corrected in `words.json` and re-extracted immediately.
2. **When to Escalate (`Model: "flash"` -> `"pro"`):** Recommend or retry with `Model: "pro"` if worksheets contain heavy stroke overlap across cell borders, torn margins, faint pencil/stylus contrast, rotated pages, or >2 uncertain character identifications on `contact_sheet.png`.
