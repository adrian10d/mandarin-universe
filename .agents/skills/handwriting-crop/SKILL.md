---
name: handwriting-crop
description: >
  Extracts, crops, and standardizes handwritten Mandarin practice character boxes from class notes PDFs.
  Automatically detects the 16x9 template square grid on any PDF export (regardless of margins or DPI),
  applies symmetric proportional padding (+70px at 600 DPI), resamples height to 380px, extracts session
  dates from filenames, renders contact_sheet.png QA montages, and updates chapter manifest.json.
  Use when processing scanned student handwriting worksheets or class notes PDFs.
---

# Handwriting Practice PDF Extraction & Box Cropping (`Track B`)

Transcribes practiced worksheet rows into a small `words.json` spec and delegates PDF rasterization, automatic `16x9` template square detection, symmetric padding, and `380px` standardization to `src/extract_handwriting.py`.

## Repository Context
```text
Mandarin NTNU/
├── class-notes/chapter-{N}/Note ...pdf              # Raw Notability PDF exports (1 or more pages)
├── class-notes/my-writing/chapter-{N}/              # Cropped 380px JPGs, manifest.json & contact_sheet.png
└── src/
    ├── extract_handwriting.py                       # Auto 16x9 grid detector, cropper & manifest writer
    ├── render_contact_sheet.py                      # Contact-sheet QA montage renderer
    └── verify_harness.py                            # Pre-Notion visual & golden verification suite
```

## Worksheet Edge Cases Supported in `words.json`

| Case | Entry Syntax | Behavior |
| :--- | :--- | :--- |
| Standard word row | `["決定", 2]` | Uses next sequential row on active page, `col=0`. |
| Blank / skipped row | `null` | Advances the row counter by `1` without cropping. |
| Alias variant | `["台南", 2]` or `["姐姐 (=姊姊)", 2]` | Normalized via `clean_character_name()` -> `臺南.jpg`, `姐姐.jpg`. |
| Sub-character slicing | `{"name": "比", "char_count": 1, "row": 0, "col": 0}` | Crops individual character square from explicit `(row, col)`. |
| Horizontal sequence | `{"name": "十", "char_count": 1, "row": 1, "col": 9}` | Extracts multi-column row items (safely clamped at page edges). |
| Multi-page worksheet | `{"name": "上課", "char_count": 2, "page": 2}` | Targets PDF page `2` with its own independent auto row counter. |

> **Rule for explicit `row` entries:** Explicit `row` items do not skip ahead or break sequential numbering unless they advance `max(next_row, row + 1)`, and you can pair multiple sub-character crops (`col=0`, `col=1`) on the same row as their compound word.

## Workflow Instructions

1. **Transcribe Practice Rows (`words.json`):** Visually inspect each page of the chapter's class note PDF and record practiced entries row-by-row (top to bottom, `0`-indexed) into `scratch/words.json`.
   - Use `["word", char_count]` for normal consecutive rows and `null` for blank or crossed-out rows.
   - Use object entries `{"name": ..., "char_count": ..., "row": ..., "col": ..., "page": ...}` whenever slicing individual characters from a compound word, extracting a horizontal series (like `一`–`十`), or spanning multiple pages in one PDF.

2. **Run Automated Grid Detection & Extraction:**
   ```bash
   python3 -m src.extract_handwriting \
     --pdf "class-notes/chapter-{N}/Note <Date> <Time>.pdf" \
     --words-json scratch/words.json \
     --out-dir "class-notes/my-writing/chapter-{N}"
   ```
   `src/extract_handwriting.py` automatically:
   - Extracts session date `YYYY-MM-DD` from the filename (override with `--date YYYY-MM-DD`).
   - Rasterizes each referenced page at `600 DPI` in memory and auto-detects exact `(x0, y0, col_stride, row_step, box_width, box_height)` across the `16x9` template squares (insensitive to Notability marginless vs. 1-inch margins or erased lines).
   - Crops with symmetric `+70px` (600 DPI equivalent) padding and resamples height to `380px`.
   - Updates `class-notes/my-writing/chapter-{N}/manifest.json` and renders `contact_sheet.png` (disable with `--no-contact-sheet` or inspect standalone via `python3 -m src.render_contact_sheet --input-dir "class-notes/my-writing/chapter-{N}"`).

3. **One-Shot Contact-Sheet Visual QA:** Inspect `class-notes/my-writing/chapter-{N}/contact_sheet.png` once (or run `python3 -m src.verify_harness --chapter {N}`).
   - Each tile shows a **2px red outer border**, a **dashed blue inner square guide** at the `~55px` scaled border inset, and `[#idx] Char (Pinyin) WxH`.
   - Never save `contact_sheet.png` as `.jpg` inside `my-writing/`.
