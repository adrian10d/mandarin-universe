# Mandarin NTNU Study Pipeline

<!-- STATUS_BADGES_START -->
[![Chapters Ingested](https://img.shields.io/badge/Chapters-12%20%2F%2015%20Ingested-blue?style=flat-square)](#curriculum-status)
[![Active Flashcards](https://img.shields.io/badge/Anki_Deck-454%20Cards-green?style=flat-square)](data/anki.tsv)
[![Vocabulary Master](https://img.shields.io/badge/Vocabulary-492%20Words-orange?style=flat-square)](data/vocabulary.json)
[![Building Blocks](https://img.shields.io/badge/Building_Blocks-534%20Items-purple?style=flat-square)](data/components.json)
[![Notion Status Dashboard](https://img.shields.io/badge/Notion-Status_Dashboard-000000?style=flat-square&logo=notion&logoColor=white)](https://www.notion.so/402ce150ad8780a1bd15f371ad9a974a)
<!-- STATUS_BADGES_END -->

A structured learning data pipeline that transforms NTNU *Practical Audio-Visual Chinese* textbook scans and iPad handwritten worksheet PDFs into:
1. A verified local vocabulary and character-decomposition store ([`data/vocabulary.json`](data/vocabulary.json) + [`data/components.json`](data/components.json)).
2. A deduplicated Anki flashcard deck ([`data/anki.tsv`](data/anki.tsv)) with syllable-spaced tone numbers and chapter/date tags.
3. A bottom-up **Notion Knowledge Graph** linking syllabus words to constituent **Characters**, **Components**, and **Radicals** with attached handwriting crops.
4. **100% vector Notability practice quiz PDFs** optimized for iPad progressive-disclosure handwriting drills.

---

## Curriculum Status

<!-- STATUS_DASHBOARD_START -->
* **Active Textbook:** Practical Audio-Visual Chinese `1-2` (Chapters 6–10; Book `1-1` Ch 1–5 complete).
* **Verified Totals:** **12 / 15** chapters fully ingested, **492** syllabus vocabulary items (`data/vocabulary.json`), **534** building-block derivatives (`data/components.json`), and **454** unique Anki flashcards (`data/anki.tsv`).
* **Live Notion Knowledge Graph:** [Mandarin NTNU Status Page](https://www.notion.so/402ce150ad8780a1bd15f371ad9a974a)

| Book | Chapter | Overall State | textbook-vocab (Track A): Book Scan | textbook-vocab (Track A): Vocab OCR | handwriting-crop (Track B): Notes PDF | handwriting-crop (Track B): Crops | notion-sync (Track C): Reconciled | notion-sync (Track C): Anki Export | notion-sync (Track D): Notion Sync |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| 1-1 | **Chapter 1** | `FULLY_INGESTED` | ✅ | ✅ (42 words) | ✅ (4 notes) | ✅ (40 crops) | ✅ (42/42 dates) | ✅ (42 exported) | ✅ |
| 1-1 | **Chapter 2** | `FULLY_INGESTED` | ✅ | ✅ (46 words) | ✅ (3 notes) | ✅ (46 crops) | ✅ (46/46 dates) | ✅ (46 exported) | ✅ |
| 1-1 | **Chapter 3** | `FULLY_INGESTED` | ✅ | ✅ (41 words) | ✅ (4 notes) | ✅ (39 crops) | ✅ (41/41 dates) | ✅ (41 exported) | ✅ |
| 1-1 | **Chapter 4** | `FULLY_INGESTED` | ✅ | ✅ (35 words) | ✅ (4 notes) | ✅ (35 crops) | ✅ (35/35 dates) | ✅ (35 exported) | ✅ |
| 1-1 | **Chapter 5** | `FULLY_INGESTED` | ✅ | ✅ (37 words) | ✅ (4 notes) | ✅ (36 crops) | ✅ (37/37 dates) | ✅ (37 exported) | ✅ |
| 1-2 | **Chapter 6** | `FULLY_INGESTED` | ✅ | ✅ (39 words) | ✅ (2 notes) | ✅ (35 crops) | ✅ (39/39 dates) | ✅ (39 exported) | ✅ |
| 1-2 | **Chapter 7** | `FULLY_INGESTED` | ✅ | ✅ (39 words) | ✅ (3 notes) | ✅ (36 crops) | ✅ (39/39 dates) | ✅ (39 exported) | ✅ |
| 1-2 | **Chapter 8** | `FULLY_INGESTED` | ✅ | ✅ (34 words) | ✅ (5 notes) | ✅ (35 crops) | ✅ (34/34 dates) | ✅ (34 exported) | ✅ |
| 1-2 | **Chapter 9** | `FULLY_INGESTED` | ✅ | ✅ (30 words) | ✅ (4 notes) | ✅ (32 crops) | ✅ (30/30 dates) | ✅ (30 exported) | ✅ |
| 1-2 | **Chapter 10** | `FULLY_INGESTED` | ✅ | ✅ (34 words) | ✅ (4 notes) | ✅ (33 crops) | ✅ (34/34 dates) | ✅ (34 exported) | ✅ |
| 1-3 | **Chapter 11** | `FULLY_INGESTED` | ✅ | ✅ (40 words) | ✅ (3 notes) | ✅ (40 crops) | ✅ (40/40 dates) | ✅ (40 exported) | ✅ |
| 1-3 | **Chapter 12** | `FULLY_INGESTED` | ✅ | ✅ (35 words) | ✅ (2 notes) | ✅ (35 crops) | ✅ (35/35 dates) | ✅ (35 exported) | ✅ |
| 1-3 | **Chapter 13** | `PARTIALLY_INGESTED_AWAITING_MORE_NOTES` | ✅ | ✅ (40 words) | ✅ (1 notes) | ✅ (23 crops) | ⏳ (23/40 dates) | ⏳ (23 exported) | ⏸️ |
| 1-3 | **Chapter 14** | `INPUTS_READY_PENDING_EXTRACTION` | ✅ | ⏳ | ❌ | ❌ | ⏸️ | ⏸️ | ⏸️ |
| 1-3 | **Chapter 15** | `INPUTS_READY_PENDING_EXTRACTION` | ✅ | ⏳ | ❌ | ❌ | ⏸️ | ⏸️ | ⏸️ |

> [!NOTE]
> **Data Integrity Notes:** `data/anki.tsv` exports **454** unique Hanzi cards from **492** syllabus items because cross-chapter duplicate words are deduplicated into merged flashcards. Handwriting crop counts on disk can exceed syllabus word counts when extra practice characters/phrases from class worksheets are cropped.
<!-- STATUS_DASHBOARD_END -->

---

## Architecture & Data Layout

```text
Mandarin NTNU/
├── data/
│   ├── vocabulary.json        # Sorted syllabus vocabulary & phrases
│   ├── components.json        # Unlearned building blocks (Radicals, Components, Characters)
│   ├── crops.json             # Unified handwriting crop manifest keyed by <book>:<chapter>
│   ├── anki.tsv               # Auto-generated 4-column Anki flashcard export
│   └── static/dictionary.jsonl# Offline MakeMeAHanzi stroke-count & etymology lookup
├── ingestion_status.json      # Machine-readable pipeline state & synced-chapters snapshot
├── src/                       # Core Mandarin domain pipeline modules (packaged via pyproject.toml)
├── tooling/                   # Meta dev-QA Breaker harness & Antigravity Builder/Breaker workflow (non-packaged)
├── tests/                     # Pytest suite, AST gatekeeper, and doc parity checks
├── .agents/
│   ├── rules/AGENTS.md        # Single authoritative agent orchestration & Git handbook
│   ├── agents/                # Specialist subagent definitions
│   └── skills/                # Modular workflow skills (pipeline-status, tracks A–D, F)
└── .github/                   # CI workflow, PR template, and Issue templates
```

*(Media directories `book-scans/`, `class-notes/`, `crops/`, and `quizes/` organize volumes uniformly as `<book>/ch-<N>` locally/under `MANDARIN_MEDIA_DIR` and are 100% `.gitignore`d.)*

---

## Quick CLI Reference

Use the project virtual environment (`./venv/bin/`); install or update dev dependencies with `./venv/bin/pip install -e ".[dev]"` (`--book` / `<book>:<ch>` targets any volume, e.g., `--book 1-2 --chapter 10` or `--chapter 2-1:1`):

```bash
# Refresh machine status & sync this README dashboard (or --check for CI read-only verification)
./venv/bin/python -m src.check_status
./venv/bin/python -m src.check_status --check --book 1-2 --chapter 10

# Re-sort JSON stores and regenerate data/anki.tsv
./venv/bin/python -m src.sync_vocabulary_and_anki

# Crop a class handwriting worksheet PDF at 600 DPI -> 380px JPGs + contact_sheet.png
./venv/bin/python -m src.extract_handwriting --pdf "<pdf>" --words-json scratch/words.json --out-dir "crops/1-2/ch-10"

# Run pre-Notion crop, manifest, contact-sheet & golden regression QA audit
./venv/bin/python -m src.pre_notion_audit --book 1-2 --chapter 10

# Reconcile chapter timestamps & build deterministic Notion batch payloads
./venv/bin/python -m src.reconcile_and_batch --book 1-2 --chapter 10

# Audit live Notion database dump against local stores & strict handwriting coverage
./venv/bin/python -m src.audit_database scratch/existing_db.json --strict-handwriting --filtered-view-json scratch/by_chapter.json --book 1-2 --chapter 10

# Render a 100% vector Notability handwriting quiz PDF
./venv/bin/python -m src.generate_quiz_pdf --spec scratch/quiz_spec.json --out "quizes/chapter 10 quiz 1.pdf"

# Run full test suite & code quality checks (src, tests & tooling)
./venv/bin/pytest
./venv/bin/pre-commit run --all-files

# Validate a developer Breaker verdict JSON with allowlisted reproducers (or run via Antigravity run_workflow on tooling/builder_breaker.py)
./venv/bin/python -m tooling.breaker_harness --validate-verdict scratch/breaker_verdict.json --run-reproducers --json
```

---

## Agent & Git Workflow

* **Authoritative Handbook:** See [`.agents/rules/AGENTS.md`](.agents/rules/AGENTS.md) for context isolation, subagent routing/model selection, and the full Issue -> Branch -> Draft PR -> Squash Merge lifecycle.
* **Agent Entrypoints:** [`CLAUDE.md`](CLAUDE.md) imports `.agents/rules/AGENTS.md` directly and surfaces critical hard stops.
* **Automation:** Headless CI (`.github/workflows/ci.yml`) runs Ruff formatting/linting, strict `mypy`, `vulture`, branch-coverage `pytest` (>=85%), doc parity checks, and `python -m src.check_status --check` with `MANDARIN_MEDIA_DIR` unmounted.
