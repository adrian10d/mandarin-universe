---
name: quiz-prep
description: >-
  Generates 100% vector Mandarin handwriting quiz practice sheets (quizes/chapter {N} quiz {M}.pdf)
  optimized for Notability progressive-disclosure swipe-left practice on iPad. Extracts target quiz
  words from classroom whiteboard photos or lists, looks up verified Pinyin/English/handwriting crops
  from data/vocabulary.json and stroke counts/etymologies from data/static/dictionary.jsonl, orders words by semantic or
  radical groups and ascending stroke count, presents an inline HTML widget (<agent-embed>) for editing
  Hanzi-free mental hooks, and renders a multi-page Type 42 vector PDF. Use when preparing for a
  chapter handwriting or vocabulary quiz.
---

# Mandarin Handwriting Quiz Practice Sheet Pipeline (`quiz-prep` — Track F)

This skill automates the creation of Notability-optimized handwriting quiz practice sheets (`quizes/chapter {N} quiz {M}.pdf`).

---

## 1. Directory & Script Layout

```
Mandarin NTNU/
├── quizes/
│   └── chapter {N} quiz {M}.pdf               # Final 100% vector Notability practice sheet
├── data/
│   ├── vocabulary.json                        # Verified Hanzi, Pinyin, English & my-writing crop paths
│   └── static/
│       └── dictionary.jsonl                   # MakeMeAHanzi stroke counts, decompositions & etymologies
├── class-notes/my-writing/
│   └── chapter-{N}/{Character}.jpg            # Cropped 380px student handwriting boxes (Track B)
└── .agents/skills/quiz-prep/
    ├── SKILL.md
    └── scripts/
        ├── lookup_quiz_words.py               # Deterministic vocab, crop & etymology lookup
        └── generate_quiz_pdf.py               # Inline HTML widget builder & Type 42 vector PDF renderer
```

> [!IMPORTANT]
> **Python Dependencies:**
> `generate_quiz_pdf.py` requires `Pillow`, `numpy`, `fontTools`, and `matplotlib`. Run with a Python 3 environment where those packages are installed (optionally setting `MPLCONFIGDIR` to a writable temp folder if running inside a restricted sandbox).

---

## 2. End-to-End 4-Step Workflow

### Step 1: Identify Target Quiz Words (Whiteboard Photo OCR or List)

1. **Pre-load Chapter Syllabus Candidates:**
   Before reading a classroom whiteboard photo or marked textbook screenshot, list the chapter's syllabus vocabulary from `data/vocabulary.json` so you match against the exact verified character set:
   ```bash
   python3 .agents/skills/quiz-prep/scripts/lookup_quiz_words.py \
     --chapter {N} --list-chapter
   ```
2. **Extract Target Words & Run Deterministic Lookup:**
   Once you identify the 12–20 target words from the user's photo or prompt, run `lookup_quiz_words.py` to pull their Pinyin syllables, English glosses, handwriting crop paths (`class-notes/my-writing/chapter-{N}/{Word}.jpg`), exact stroke counts, and `dictionary.txt` etymologies:
   ```bash
   python3 .agents/skills/quiz-prep/scripts/lookup_quiz_words.py \
     --chapter {N} \
     --words "word1,word2,word3,..." \
     --out-spec scratch/quiz_spec.json
   ```

---

### Step 2: Smart Grouping, Stroke-Count Sorting & Mental Hook Drafting

Update `scratch/quiz_spec.json` by ordering the `rows` array and populating `"group"` and `"hook"` according to these strict rules:

1. **Grouping & Ascending Stroke Order:**
   * Cluster the quiz words into small groups (2–5 words per group) based on **shared meaning / opposites** (e.g., *start, finish & competition*, *inside & outside*, *front & back*, *time & frequency*) or **writing similarity** (shared characters like `有事` / `有意思`, or shared radicals like `辶`, `言`, `糸`).
   * Sort items within each group—and order the groups from top to bottom—by **ascending `total_strokes`** (fewest strokes at the top $\rightarrow$ most strokes at the bottom).
   * Set `"group": "<lowercase subtle label>"` on the **first row only** of each group, and `"group": null` on the remaining rows in that group.

2. **Mental Hook Drafting Rules (`"hook"` field):**
   * **Strictly Zero Chinese Characters (No Hanzi):** NEVER include any Chinese characters (`東`, `日`, `木`, `貝`) in the `"hook"` text. The mental hook is the hint layer *before* the user swipes left to see the character; putting Hanzi in the hook spoils the test.
   * **Never Explain Stroke Order or Use `"1st: ..., 2nd: ..."`:** Do not write mechanical drawing instructions.
   * **Write a Rich 1–2 Sentence Associative Hook for User Trimming:** Combine literal compound meaning, component/radical stories from `etymology_breakdown`, or phonetic cues (e.g., *"net + mountain ridge on left (for sound gāng) + vertical knife carving the immediate past"*, or *"two spoons side-by-side comparing + cowrie shell/money at bottom as prize"*). The user will trim this down in the interactive widget to keep only the phrase they want.

3. **Spoken Tone Sandhi Check (`"pinyin"` field):**
   * Verify that `"pinyin"` (`[["syl", tone_num], ...]`) reflects spoken tone sandhi where appropriate (e.g., `yí` in `děng yí xià` as Tone `2` `[ "yí", 2 ]`; `bú` before a 4th tone as Tone `2` `[ "bú", 2 ]`; neutral tones as Tone `5`).

---

### Step 3: Present Interactive HTML Hook Editor

Do **not** generate the final PDF before the user confirms the word list and edits the mental hooks.

1. **Generate the Widget HTML Deterministically:**
   Run `generate_quiz_pdf.py --emit-widget-html` to build the HTML editor from `scratch/quiz_spec.json`:
   ```bash
   python3 .agents/skills/quiz-prep/scripts/generate_quiz_pdf.py \
     --spec scratch/quiz_spec.json \
     --emit-widget-html scratch/quiz_hooks_editor.html \
     --widget-title "Chapter {N} Quiz {M} — Edit Mental Hooks"
   ```
2. **Present the Widget to the User:**
   * If running in an IDE with inline HTML embedding (`<agent-embed>`), write `scratch/quiz_hooks_editor.html` to `<artifact_dir>/quiz_hooks_editor.html` (`UserFacing: true`, `RequestFeedback: false`) and embed it in your response:
     ```html
     <agent-embed src="file:///<artifact_dir>/quiz_hooks_editor.html"></agent-embed>
     ```
   * Otherwise (e.g. CLI or standard chat interface), link `scratch/quiz_hooks_editor.html` so the user can open it in their browser, or display the drafted hooks table directly in Markdown.
   * Ask the user to trim/edit any hooks, click **Copy for Chat**, and paste the result (or reply *"go"* if no edits are needed).

---

### Step 4: Apply User's Edited Hooks & Render 100% Vector PDF

When the user replies with their pasted `Character | Hook` lines (or confirms the defaults):

1. **Save User's Pasted Lines (if any) to `scratch/user_hooks.txt`** and run `generate_quiz_pdf.py`:
   ```bash
   python3 .agents/skills/quiz-prep/scripts/generate_quiz_pdf.py \
     --spec scratch/quiz_spec.json \
     --hooks-file scratch/user_hooks.txt \
     --out "quizes/chapter {N} quiz {M}.pdf"
   ```
2. **Clean Up Temporary Scratch Files:**
   ```bash
   rm -f scratch/quiz_spec.json scratch/quiz_hooks_editor.html scratch/user_hooks.txt
   ```
3. **Report Output:** Provide a clickable link to `quizes/chapter {N} quiz {M}.pdf`.

---

## 3. Layout & Vector Rendering Specifications (Enforced by `generate_quiz_pdf.py`)

* **100% True Vector Text & Lines:**
  * Uses `matplotlib.rcParams["pdf.fonttype"] = 42` (`CID TrueType` outlines) with cross-platform Traditional Chinese font resolution (`Songti TC Bold` on macOS, `Microsoft JhengHei` / `MingLiU` on Windows, `Noto Serif/Sans CJK` on Linux, or `MANDARIN_CJK_FONT` override) and `Arial` / `Liberation Sans` / `DejaVu Sans` for Latin/Pinyin.
  * Sets `matplotlib.rcParams["image.composite_image"] = False` and `interpolation="none"` so each handwriting `.jpg` crop is embedded at native resolution without rasterizing the page.
* **Page Geometry & Columns (`2400` width x dynamic continuous height fitted to $N$ rows):**
  * **`NO.` (`x = 45..115`):** Row enumeration (`1.`, `2.`, …, `N.`) on the far left.
  * **Left Info Box (`x = 120..1445`):**
    * **Zone 1 (`PRINTED + MY WRITING`, `x = 120..618`):** Printed Traditional font on the left + auto-trimmed student handwriting crop (`class-notes/my-writing/chapter-{N}/{Word}.jpg`) on the right. Automatically stacks 4+ character words into 2 lines (`46pt`) so the 4-box handwriting crop stays large.
    * **Zone 2 (`MENTAL HOOK`, `x = 618..972`):** Italic English hook (zero Hanzi), wrapped to 320px.
    * **Zone 3 (`PINYIN`, `x = 972..1215`):** Bold syllable-colored Pinyin:
      * Tone 1 (`ā`): Blue `(25, 110, 230)`
      * Tone 2 (`á`): Red `(225, 55, 65)`
      * Tone 3 (`ǎ`): Orange/Gold `(225, 145, 0)`
      * Tone 4 (`à`): Green `(40, 155, 70)`
      * Tone 5 (Neutral): Teal `(30, 150, 160)`
      * Automatically scales or wraps 4+ syllable words into 2 balanced lines.
    * **Zone 4 (`ENGLISH`, `x = 1215..1445`):** Right-aligned against the right edge of the info box (`x = 1431`) so the user can anchor their iPad viewport at the gap before the practice area.
  * **Right Practice Area (`x = 1475..2345`):**
    * **`PINYIN` Box (`x = 1475..1695`):** Blank practice box with a faint baseline.
    * **`CHARACTERS` Grid (`x = 1695..2345`):** **5 `2x2` quadrant squares (`田字格`)** (`130 x 136` units each) for writing up to 5 characters per row.
