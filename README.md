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
├── .agents/                   # Autonomous agent skills, scripts, and prompts
├── tests/                     # Automated unit and integration test suites
└── .github/                   # CI/CD workflows and PR templates
```

---

## ⚡ Quick CLI Commands

```bash
# Check pipeline status and next unblocked actions
python3 .agents/skills/pipeline-status/scripts/check_status.py

# Sort vocabulary and auto-regenerate Anki flashcard deck (data/anki.tsv)
python3 .agents/scripts/sync_vocabulary_and_anki.py

# Run all unit and integration tests
python3 -m unittest discover tests

# Extract student handwriting crops from a class note PDF
python3 .agents/skills/handwriting-crop/scripts/extract_handwriting.py \
  --pdf "class-notes/chapter-8/Note.pdf" \
  --layout 16_ROW \
  --words-json scratch/words.json \
  --out-dir "class-notes/my-writing/chapter-8"

# Run database integrity audit on Notion snapshot
python3 .agents/skills/notion-sync/scripts/audit_database.py scratch/existing_db.json --chapter 8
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
* **Issues & Pull Requests:**
  * **Issues:** High-level tracker linking to live branch URL (title: `Ingest vocabulary - textbook {book_id} chapter: {chapter_number}`).
  * **Draft PR:** Opened immediately upon branch creation (`gh pr create --draft`).
  * **Aligned Ingestion Checklist & Non-Ingestion Changes:** The PR body contains an aligned native GitHub task list (`- [ ]` / `- [x]`): Step 1 sets the bold goal number (`**{N}** extracted`), Steps 2–5 track intermediate ` ` k/{N} ` ` states, followed by local Anki export (Step 4), Notion sync (Step 5), Notion audit (Step 6), and dashboard update (Step 7). Any non-ingestion changes (engine, CI, skills, rules) must always be documented in `### Additional Changes (Engine, Tooling, Skills & Documentation)`. Automatically triggers GitHub's native task progress bar and `Closes #{issue_id}`.
  * **Mandatory PR Continuity Invariant (Everything in a PR):** All tasks, features, and fixes must be continuously tracked in an open GitHub PR; zero work is left in uncommitted local state. Commit, push, and synchronize the PR description immediately upon completing tasks.

---

## 🤖 AI Agent Guidelines

For AI coding assistants (Antigravity, Claude Code, Cursor), see [`CLAUDE.md`](./CLAUDE.md) and [`.agents/rules/AGENTS.md`](./.agents/rules/AGENTS.md) for context isolation, subagent routing, and strict zero-binary commit invariants.
