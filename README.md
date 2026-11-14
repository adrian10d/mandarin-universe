# Mandarin Universe 🌌

[![CI Status](https://github.com/adrian10d/mandarin-universe/actions/workflows/ci.yml/badge.svg)](https://github.com/adrian10d/mandarin-universe/actions/workflows/ci.yml)
[![Notion Status Dashboard](https://img.shields.io/badge/Notion-Status_Dashboard-000000?style=flat-square&logo=notion&logoColor=white)](https://www.notion.so/402ce150ad8780a1bd15f371ad9a974a)
[![Ingested Chapters](https://img.shields.io/badge/Chapters-9%20%2F%2010%20Ingested-brightgreen?style=flat-square)]()
[![Active Flashcards](https://img.shields.io/badge/Anki_Deck-338%20Cards-blue?style=flat-square)]()
[![Syllabus Vocabulary](https://img.shields.io/badge/Vocabulary-343%20Words-informational?style=flat-square)]()

Automated curriculum ingestion engine, multi-tier knowledge graph, and spaced-repetition flashcard generator for the **NTNU Course in Contemporary Chinese** (當代中文課程).

---

## 📖 Curriculum Status

* **Book 1-1 (Lessons 1–5):** Fully Ingested & Synced ✅
* **Book 1-2 (Lessons 6–9):** Fully Ingested & Synced ✅
* **Book 1-2 (Lesson 10):** Active / Inputs Ready 🔄
* **Live Notion Knowledge Graph:** [Mandarin NTNU Status Page](https://www.notion.so/402ce150ad8780a1bd15f371ad9a974a)

| Chapter | State | Textbook Vocab | Notes PDF | Handwriting Crops | Reconciled | Notion Synced | Anki Export |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Chapter 1** | `FULLY_INGESTED` | ✅ 42 | ✅ 4 | ✅ 40 | ✅ 42/42 | ✅ | ✅ 42 |
| **Chapter 2** | `FULLY_INGESTED` | ✅ 46 | ✅ 3 | ✅ 46 | ✅ 46/46 | ✅ | ✅ 46 |
| **Chapter 3** | `FULLY_INGESTED` | ✅ 41 | ✅ 4 | ✅ 39 | ✅ 41/41 | ✅ | ✅ 41 |
| **Chapter 4** | `FULLY_INGESTED` | ✅ 35 | ✅ 4 | ✅ 35 | ✅ 35/35 | ✅ | ✅ 35 |
| **Chapter 5** | `FULLY_INGESTED` | ✅ 37 | ✅ 4 | ✅ 36 | ✅ 37/37 | ✅ | ✅ 37 |
| **Chapter 6** | `FULLY_INGESTED` | ✅ 39 | ✅ 2 | ✅ 35 | ✅ 39/39 | ✅ | ✅ 39 |
| **Chapter 7** | `FULLY_INGESTED` | ✅ 39 | ✅ 3 | ✅ 36 | ✅ 39/39 | ✅ | ✅ 39 |
| **Chapter 8** | `FULLY_INGESTED` | ✅ 34 | ✅ 5 | ✅ 35 | ✅ 34/34 | ✅ | ✅ 34 |
| **Chapter 9** | `FULLY_INGESTED` | ✅ 30 | ✅ 4 | ✅ 32 | ✅ 30/30 | ✅ | ✅ 30 |
| **Chapter 10** | `INPUTS_READY` | ⏳ Ready | ❌ | ❌ | ⏸️ | ⏸️ | ⏸️ |

---

## 🏗️ Architecture & Data Layout

```text
mandarin-universe/
├── data/
│   ├── vocabulary.json        # 343 syllabus items (Chapter, date, crop, POS)
│   ├── components.json        # 412 unlearned building blocks (Radical, Component)
│   ├── anki.tsv               # Auto-synchronized 4-column Anki import TSV
│   └── static/
│       └── dictionary.jsonl   # Immutable MakeMeAHanzi 9.5k character dictionary
├── class-notes/
│   └── my-writing/            # Standardized 380px student handwriting crops
├── status/
│   ├── ledger.json            # Permanent Notion sync ledger
│   └── ingestion_status.json  # Live pipeline state machine report
├── src/                       # Flat Python package (models, Pinyin, CLI scripts)
├── workflows/                 # Antigravity Builder/Breaker verification workflow
├── .agents/                   # Declarative agent skills, subagents, and rules
├── tests/                     # Automated unit, property, and golden test suites
└── .github/                   # CI/CD workflows and PR templates
```

---

## ⚡ Quick CLI Commands

```bash
# Check pipeline status and next unblocked actions
python3 -m src.check_status

# Sort vocabulary and auto-regenerate Anki flashcard deck (data/anki.tsv)
python3 -m src.sync_vocabulary_and_anki

# Run all unit and integration tests
pytest

# Extract student handwriting crops from a class note PDF
python3 -m src.extract_handwriting \
  --pdf "class-notes/chapter-8/Note.pdf" \
  --layout 16_ROW \
  --words-json scratch/words.json \
  --out-dir "class-notes/my-writing/chapter-8"

# Render per-chapter visual QA contact sheet (PNG)
python3 -m src.render_contact_sheet --chapter 8

# Run pre-Notion visual QA & golden differential verification gate
python3 -m src.verify_harness --chapter 8

# Run database integrity audit on Notion snapshot
python3 -m src.audit_database scratch/existing_db.json --chapter 8
```

---

## 🌿 Git & Ingestion Workflow

To ensure clean history and parallel chapter progression across textbook volumes:

* **Branches:**
  * `ingest/{book_id}-ch{chapter_number}` — e.g. `ingest/1-2-ch9`, `ingest/1-2-ch10`
  * `data/{topic}` — Content & vocabulary corrections (e.g. `data/canguan-pinyin`)
  * `engine/{topic}` — Tooling, scripts, subagents, CI/CD (e.g. `engine/ci-check`)
* **Commits:**
  * `ingest({book_id}-ch{chapter_number}): <summary>`
  * `data: <summary>` or `data({book_id}-ch{chapter_number}): <summary>`
  * `engine: <summary>` or `fix(engine): <summary>`
  * `docs: <summary>`
* **Issues & Pull Requests (3-Gate Change Workflow):**
  * **Gate 1 (Issue & Metadata):** High-level tracker linking to live branch URL with native GitHub Issue `Type` (`Task`/`Bug`/`Feature`), `Labels`, and `Assignee` (`@adrian10d`) set upfront before acceptance.
  * **Gate 2 (Branch & Draft PR):** Opened immediately upon branch creation (`git commit --allow-empty` + `gh pr create --draft`). The main `### Task Checklist` (`- [ ]` / `- [x]`) strictly mirrors the linked Issue scope; any extra changes (engine, CI, skills, rules) are documented separately below `---` under `### Additional Changes (Engine, Tooling, Skills & Documentation)`.
  * **Gate 3 (PR Continuity & Post-Merge Sync):** All tasks, features, and fixes are continuously tracked and pushed to the open GitHub PR (`Closes #{issue_id}`). Immediately after merging into `main`, the local workspace is synchronized (`git checkout main && git pull --ff-only origin main && git fetch --prune`).

---

## 🤖 AI Agent Guidelines

For AI coding assistants (Antigravity, Claude Code, Cursor), see [`CLAUDE.md`](./CLAUDE.md) and [`.agents/rules/AGENTS.md`](./.agents/rules/AGENTS.md) for context isolation, subagent routing, and strict zero-binary commit invariants.
