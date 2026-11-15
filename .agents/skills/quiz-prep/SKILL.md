---
name: quiz-prep
description: Generates 100% vector Mandarin handwriting quiz practice sheets (book-aware paths such as quizes/chapter {N} quiz {M}.pdf for legacy Books 1-1/1-2 and quizes/book-{BOOK}/chapter {N} quiz {M}.pdf for newer volumes) optimized for Notability progressive-disclosure swipe-left practice on iPad. Strictly filters to marked characters on whiteboard photos, looks up Pinyin/English/crops and stroke/etymology metadata, delegates semantic grouping and 1–3 word hook drafting to quiz-hook-drafter (Track F: TASK_F2), presents an inline HTML editor widget, and renders a multi-page Type 42 vector PDF.
---

# Mandarin Quiz Practice Sheet Generator (`quiz-prep`, Track F)

**Inputs:** Classroom whiteboard photo or explicit word list, `data/vocabulary.json`, `data/static/dictionary.jsonl`, `class-notes/my-writing/` (or `class-notes/book-{BOOK}/my-writing/`)
**Outputs:** `--out "quizes/chapter {N} quiz {M}.pdf"` (legacy `1-1`/`1-2`) or `--out "quizes/book-{BOOK}/chapter {N} quiz {M}.pdf"` (newer volumes), plus temporary `scratch/quiz_spec.json`
**Scripts:** `src/lookup_quiz_words.py`, `src/generate_quiz_pdf.py` | **Subagent (`TASK_F2`):** `.agents/agents/quiz-hook-drafter.md`

---

## Environment Requirements

Always use `./venv/bin/python`. When rendering PDFs or launching matplotlib in sandboxed environments, set `MPLCONFIGDIR=/tmp/matplotlib` to avoid font-cache permission issues. PDF output uses native macOS CJK TTF (`Type 42` embedded TrueType — zero `text-to-path` curves).

---

## Step 1: Extract Target Words & Build Spec (`TASK_F1`)

1. **MANDATORY Selection-Mark Inspection:** If given a whiteboard photo containing checkmarks, stars, circles, underlines, or teacher highlights, extract **ONLY** marked/checked items and exclude all unmarked characters on the same board. Confirm ambiguous marks briefly with the user first.
2. Run deterministic lookup to inspect verified Pinyin/English, handwriting crop paths, and offline `dictionary.jsonl` stroke counts (and optionally dump known `(book, chapter) <= cutoff` vocab for `TASK_F2`):
   ```bash
   ./venv/bin/python -m src.lookup_quiz_words --book {BOOK} --chapter {N} --words "語詞1,語詞2,..." --out-spec scratch/quiz_spec.json
   ./venv/bin/python -m src.lookup_quiz_words --book {BOOK} --chapter {N} --list-known --known-up-to {BOOK}:{N} > scratch/known_vocab.txt
   ```
   *(You may also pass `<book>:<ch>` such as `1-2:10` or `2-1:1` directly to `--chapter` or `--known-up-to`; when `--book` is omitted on an ambiguous chapter number, lookup fails fast rather than guessing. If a character is absent from `data/vocabulary.json`—e.g., an uningested chapter—supply `pinyin`/`english` from the photo and confirm with the user; lookup still fills stroke counts from `data/static/dictionary.jsonl`.)*

---

## Step 2: Delegate Mental Hook Drafting & Grouping (`TASK_F2`)

Delegate **`TASK_F2`** to **`quiz-hook-drafter`** (`Model: "flash"`, or `"pro"` for complex semantic nuance). Pass the target `(book, chapter)` (`{BOOK}:{N}`), verified target list, `scratch/quiz_spec.json` + `scratch/known_vocab.txt` paths, and any user grouping requests. All known-vocab anchoring (`(book, chapter) <= ({BOOK}, {N})`), semantic clustering, ascending `total_strokes` ordering, and strict 6-rule ASCII hook constraints are owned by `.agents/agents/quiz-hook-drafter.md`. If `quiz-hook-drafter` runs read-only and returns the updated JSON payload instead of writing disk, save its JSON into `scratch/quiz_spec.json` before Step 3.

---

## Step 3: User Review via Inline Hook Widget (`TASK_F3`)

1. Emit the interactive hook editor into `<Artifact Directory Path>/quiz_widget.html` (and optionally `scratch/` only if inspected locally, cleaning temporary widget files after Step 4):
   ```bash
   ./venv/bin/python -m src.generate_quiz_pdf \
     --spec scratch/quiz_spec.json \
     --emit-widget-html "<Artifact Directory Path>/quiz_widget.html" \
     --widget-title "Book {BOOK} Chapter {N} Quiz {M} Mental Hooks"
   ```
2. Render it inline in chat using `<agent-embed>` so the user can adjust any hook and reply with `Char | New Hook` edits (or approve as-is).
3. Pass confirmed edits via `--hooks-file scratch/hooks.txt` (`Char | New Hook` lines) or `--hooks-text "..."` in Step 4.

---

## Step 4: Render Vector Notability Quiz PDF (`TASK_F4`)

```bash
MPLCONFIGDIR=/tmp/matplotlib ./venv/bin/python -m src.generate_quiz_pdf \
  --spec scratch/quiz_spec.json \
  --out "quizes/chapter {N} quiz {M}.pdf" \
  [--hooks-file scratch/hooks.txt]
```
*(For non-legacy volumes `book-{BOOK}`, pass `--out "quizes/book-{BOOK}/chapter {N} quiz {M}.pdf"` — `_resolve_quiz_output_path` automatically resolves under `MANDARIN_MEDIA_DIR/quizes/book-{BOOK}/`.)*
* **Optional PNG QA Preview:** Pass `--png scratch/quiz_preview_page1.png` to visually verify layout (`Pinyin`, `Hook`, `Eng`, `3-col Handwriting Grids`, dashed swipe divider at ~56% width, and embedded crop strip on the right) before delivering the PDF link to the user.
* Remove temporary `scratch/` JSON/widget intermediates once the user confirms the generated quiz PDF.
