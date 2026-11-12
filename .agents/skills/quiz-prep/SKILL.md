---
name: quiz-prep
description: >-
  Generates 100% vector Mandarin handwriting quiz practice sheets (quizes/chapter {N} quiz {M}.pdf)
  optimized for Notability progressive-disclosure swipe-left practice on iPad. Extracts target quiz
  words from classroom whiteboard photos or lists (strictly filtering to only marked/checked characters if visual indicators are present), looks up verified Pinyin/English/handwriting crops
  from data/vocabulary.json and stroke counts/etymologies from data/static/dictionary.jsonl, delegates
  to specialist subagent quiz-hook-drafter to anchor to previously learned vocabulary and craft super-short
  (1–3 word) mental hooks with ascending stroke ordering, presents an inline HTML widget (<agent-embed>)
  for user review and editing, and renders a multi-page Type 42 vector PDF. Use when preparing for a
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
│   ├── components.json                        # Building block taxonomy (Radical, Component, Character)
│   └── static/
│       └── dictionary.jsonl                   # MakeMeAHanzi stroke counts, decompositions & etymologies
├── class-notes/my-writing/
│   └── chapter-{N}/{Character}.jpg            # Cropped 380px student handwriting boxes (Track B)
├── .agents/agents/
│   └── quiz-hook-drafter.md                   # Dedicated subagent for hook drafting & known-vocab anchoring
└── .agents/skills/quiz-prep/
    ├── SKILL.md
    └── scripts/
        ├── lookup_quiz_words.py               # Vocab, crop, etymology & known-vocab lookup
        └── generate_quiz_pdf.py               # Inline HTML widget builder & Type 42 vector PDF renderer
```

> [!IMPORTANT]
> **Python Dependencies:**
> `generate_quiz_pdf.py` requires `Pillow`, `numpy`, `fontTools`, and `matplotlib`. Run with a Python 3 environment where those packages are installed (optionally setting `MPLCONFIGDIR` to a writable temp folder if running inside a restricted sandbox).

---

## 2. End-to-End 4-Step Workflow

### Step 1: Identify Target Quiz Words & Deterministic Lookup (Main Agent)

> [!IMPORTANT]
> **Visual Selection & Markings Invariant (Whiteboard / Slide Inspection):**
> When identifying target quiz words from a classroom whiteboard photo, projector slide, or marked textbook scan:
> - **Inspect for Selection Marks First:** Carefully check every cell, table box, or word for visual selection indicators (e.g., red or colored check marks `✔`, circles, stars, underlines, or handwritten notes).
> - **Strict Subset Enforcement:** If ANY items in the photo or table have selection marks, you **MUST ONLY** extract and process the marked characters/words down the line!
> - **Exclude Unmarked Items:** Unmarked cells, blank rows, and diagonally slashed/crossed-out boxes are strictly unselected candidates and **MUST BE EXCLUDED**. Never include all words shown in a table or slide when a marked subset is present.
> - **Unmarked Fallback:** Only if the photo or slide contains *zero* selection markings of any kind (e.g. a plain unmarked list or plain vocabulary sheet) should all visible candidate words be included.

1. **Pre-load Chapter Syllabus Candidates:**
   Before reading a classroom whiteboard photo or marked textbook screenshot, list the chapter's syllabus vocabulary from `data/vocabulary.json` so you match against the exact verified character set:
   ```bash
   python3 .agents/skills/quiz-prep/scripts/lookup_quiz_words.py \
     --chapter {N} --list-chapter
   ```

2. **Extract Target Words & Run Deterministic Lookup:**
   Once you identify the 12–20 target words from the user's photo or prompt, run `lookup_quiz_words.py` to pull Pinyin syllables, English glosses, handwriting crop paths (`class-notes/my-writing/chapter-{N}/{Word}.jpg`), exact stroke counts, and dictionary etymologies:
   ```bash
   python3 .agents/skills/quiz-prep/scripts/lookup_quiz_words.py \
     --chapter {N} \
     --words "word1,word2,word3,..." \
     --out-spec scratch/quiz_spec.json
   ```
   *This automatically embeds `known_vocab_context` and character-level `known` tags in `scratch/quiz_spec.json` so the drafter knows what characters the student has already mastered.*

---

### Step 2: Delegate to `quiz-hook-drafter` for Known-Vocab Anchoring, Semantic Grouping & Mental Hook Drafting (`TASK_F2`)

The Main Agent **must delegate** mental hook drafting, known-vocabulary cross-referencing, and semantic ordering to the dedicated subagent **`quiz-hook-drafter`** (`.agents/agents/quiz-hook-drafter.md`, Model: `"flash"` or `"pro"`).

#### A. Mandatory Subagent Prompt Payload
Invoke `quiz-hook-drafter` with a self-contained prompt specifying:
1. Target chapter number (e.g., `Chapter 8`).
2. Working spec path (`scratch/quiz_spec.json`).
3. Instruction to inspect known vocabulary via `known_vocab_context` in `scratch/quiz_spec.json` or by running `python3 .agents/skills/quiz-prep/scripts/lookup_quiz_words.py --chapter {N} --list-known`.
4. Strict hook length, zero-Hanzi, grouping, and ascending stroke ordering instructions (detailed below).
5. Request for a compact summary Markdown table upon saving the updated `scratch/quiz_spec.json`.

#### B. Mental Hook Drafting Instructions for the Subagent
The subagent updates `scratch/quiz_spec.json` following these strict invariants:

1. **Super-Short Hook Length (CRITICAL):**
   * The mental hook must be **super short**. Literally **1 word** or a concise **2–3 word phrase** is best!
   * **DO NOT** write long sentences, complex multi-clause stories, or narrative paragraphs (e.g., do NOT write *"net + mountain ridge on left for sound gang + vertical knife carving the immediate past"*).
   * Keep it punchy, memorable, and minimal:
     * `東西` (things, stuff) $\rightarrow$ `east-west`
     * `兄弟` (brothers) $\rightarrow$ `older-younger brother`
     * `有事` (busy / occupied) $\rightarrow$ `have business`
     * `有意思` (interesting) $\rightarrow$ `have meaning`
     * `書法` (calligraphy) $\rightarrow$ `writing method`
     * `等一下` (wait a moment) $\rightarrow$ `wait a bit`
     * `開始` (start) $\rightarrow$ `open-begin`
     * `結束` (end) $\rightarrow$ `bundle/tie up`
     * `比賽` (competition) $\rightarrow$ `compare prize`
     * `每` (every) $\rightarrow$ `hairpin mother` (or `mother`)
     * `剛` (just now) $\rightarrow$ `knife on right` (or `ridge-knife`)
     * `寫` (write) $\rightarrow$ `roof-bird`

2. **Strictly Zero Chinese Characters (No Hanzi):**
   * **NEVER** include any Chinese characters (`東`, `日`, `木`, `刀`, etc.) in the `"hook"` text.
   * The hook is the mental prompt visible *before* the user swipes left on their iPad to reveal the character; any Hanzi in the hook spoils the test.

3. **Never Explain Stroke Order:**
   * **NEVER** use mechanical drawing instructions or stroke order steps like `"1st: ..., 2nd: ..."`.

4. **Anchor to Known Vocabulary:**
   * Inspect `known_vocab_context` in `scratch/quiz_spec.json` or run `python3 .agents/skills/quiz-prep/scripts/lookup_quiz_words.py --chapter {N} --list-known`.
   * When a word contains characters or components the user **already knows** from earlier chapters (or earlier in the syllabus), **directly use those known meanings** rather than analyzing obscure radicals or ancient pictographs!
     * E.g., since `東` (east) and `西` (west) are known, `東西` is simply `east-west`.
     * E.g., since `有` (have) is known, `有事` is `have business` and `有意思` is `have meaning`.
     * E.g., since `書` (book/writing) is known, `書法` is `writing method`.

5. **Smart Grouping & Ascending Stroke Ordering:**
   * Cluster the quiz words into groups of 2–5 words based on **shared meaning / opposites** (e.g., *start, finish & competition*, *busy & meaning*, *directions*) or **shared characters/radicals** (e.g. shared `有`, `言`, `辶`).
   * Within each group, sort words in **ascending `total_strokes`** (fewest strokes at the top $\rightarrow$ most strokes at the bottom).
   * Order the groups themselves from fewest average strokes to most strokes.
   * Set `"group": "<lowercase subtle label>"` on the **first row only** of each group (e.g., `"group": "start & finish"`), and `"group": null` on the remaining rows in that group.

6. **Spoken Tone Sandhi Check (`"pinyin"` field):**
   * Verify that `"pinyin"` (`[["syl", tone_num], ...]`) reflects spoken tone sandhi where appropriate (e.g., `yí` in `děng yí xià` as Tone 2 `["yí", 2]`; `bú` before a 4th tone as Tone 2 `["bú", 2]`; neutral tones as Tone 5).

7. **Save Spec:**
   * The subagent writes the updated rows directly to `scratch/quiz_spec.json`.

---

### Step 3: Present Interactive HTML Hook Editor (Main Agent)

Do **not** generate the final PDF before the user confirms the word list and reviews the mental hooks.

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
   * Ask the user to review/edit any hooks, click **Copy for Chat**, and paste the result (or reply *"go"* if no edits are needed).

---

### Step 4: Apply User's Edited Hooks & Render 100% Vector PDF (Main Agent)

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
