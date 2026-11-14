---
name: handwriting-crop
description: >-
  Extracts, crops, and standardizes handwritten Mandarin practice character boxes from class notes PDFs
  at 600 DPI. Calibrates grid parameters (15-row vs 16-row), applies the strict 70px padding rule, resamples
  height to 380px (via macOS sips or cross-platform Pillow), extracts session dates from filenames, and generates
  co-located manifests. Use when processing scanned student handwriting worksheets or class notes PDFs.
---

# Mandarin Handwriting Practice Crop Pipeline (Track B)

This skill processes student handwriting practice sheets from class note PDFs, rasterizes them at high resolution, extracts character boxes with protective padding, and standardizes images for Notion gallery cards.

---

## 1. Directory Structure

```
Mandarin NTNU/
├── class-notes/
│   ├── chapter-{N}/                           # Scanned student worksheet PDFs
│   │   └── Note <Month> <Day>, <Year> *.pdf
│   └── my-writing/
│       └── chapter-{N}/
│           ├── {Character}.jpg                # Cropped & standardized images (380px height)
│           ├── contact_sheet.png              # 1-shot visual QA montage (auto-generated)
│           └── manifest.json                  # Date & source mapping
├── scratch/                                   # Temporary 600 DPI page scans (purged after use)
├── src/
│   ├── extract_handwriting.py                 # Automated grid crop & resize script
│   └── render_contact_sheet.py                # Per-chapter PNG montage with boundary guides
└── .agents/skills/handwriting-crop/
    ├── SKILL.md
    └── references/
        └── layout_specs.md                    # 15-row vs 16-row grid coordinates & math
```

---

## 2. Core Extraction Workflow

### Step 1: Note Session Date Extraction
Extract the learning date deterministically from the note PDF filename:
* Input: `Note Oct 13, 2026 15_07_34.pdf`
* Extracted Date: `2026-10-13`

### Step 2: High-Resolution 600 DPI Rasterization
Convert worksheet PDFs to 600 DPI JPEGs in `scratch/`:
```bash
pdftoppm -jpeg -r 600 "class-notes/chapter-{N}/Note.pdf" "scratch/tmp_page"
```

### Step 3: Grid Calibration & Padded Box Cropping
Consult [`references/layout_specs.md`](./references/layout_specs.md) for the canonical `15_ROW` and `16_ROW` coordinate parameters, multi-character box width math (`w = box_width_base + (char_count - 1) * box_stride`), and the mandatory **+70px four-edge padding rule** before resizing to **380px** height.

> [!IMPORTANT]
> **Scanner Margins & Skew Compensation:**
> Scanner apps often add digital margins or keystone perspective skew, causing grid coordinates to drift on lower rows. Check the top and bottom character boxes before bulk cropping and pass `--y-offset` / `--x-offset` / `--row-step` overrides if needed.

### Step 4: Automated Script Execution
Prepare `words.json` as an ordered list of `[character, char_count]` pairs matching the rows on the page (use `null` or `""` for blank rows):
```json
[
  ["學", 1],
  ["甜點", 2],
  ["小籠包", 3]
]
```

Execute the bundled cross-platform automation script:
```bash
python3 -m src.extract_handwriting \
  --pdf "class-notes/chapter-{N}/Note.pdf" \
  --layout 16_ROW \
  --words-json scratch/words.json \
  --out-dir "class-notes/my-writing/chapter-{N}"
```

### Step 5: Manifest Generation
`src/extract_handwriting.py` writes or updates `class-notes/my-writing/chapter-{N}/manifest.json` recording bare filenames, session dates, source PDF basenames, and character box counts:
```json
{
  "學": {
    "file": "學.jpg",
    "date": "2026-10-13",
    "source_pdf": "Note Oct 13, 2026 15_07_34.pdf",
    "char_count": 1
  }
}
```

### Step 6: Visual QA Contact-Sheet Montage
`src/extract_handwriting.py` automatically renders `class-notes/my-writing/chapter-{N}/contact_sheet.png` via `src/render_contact_sheet.py` (disable with `--no-contact-sheet`). You can also regenerate or inspect a chapter montage anytime:
```bash
python3 -m src.render_contact_sheet --chapter {N} --cols 5
```
Each tile draws a **2px red outer border**, a **dashed blue inner padding guide** at the scaled `~46px` worksheet border inset, and a CJK `[#idx] Char (Pinyin) WxH` header. Always inspect `contact_sheet.png` as a single image before proceeding to Notion upload—and never save a contact sheet as `.jpg` inside `my-writing/`.

### Step 7: Workspace Cleanup
Immediately remove all 600 DPI full-page intermediate images and temporary word lists from `scratch/` to maintain workspace hygiene:
```bash
rm -f scratch/tmp_page-*.jpg scratch/words.json
```
