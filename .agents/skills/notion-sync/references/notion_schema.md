# Notion Database Schema & Identifiers (`notion_schema.md`)

**Single Source of Truth** for Notion Database UUIDs, Saved View URLs, Property Schemas, and Batch Constraints used by `.agents/skills/notion-sync/SKILL.md`, `.agents/agents/notion-syncer.md`, and `src/reconcile_and_batch.py`.

---

## 1. Database, Data Source & View Identifiers

* **Database URL & ID:** `https://www.notion.so/3e9ce150ad878021be16dc92f07b5d20` (`3e9ce150-ad87-8021-be16-dc92f07b5d20`)
* **Data Source (`notion-create-pages` parent):** `collection://3e9ce150-ad87-80a9-830f-000b635afc70` (`data_source_id: "3e9ce150-ad87-80a9-830f-000b635afc70"`)
* **Unfiltered Audit View (`mode: "view"`, zero plan quota — all cards):** `view://3e9ce150-ad87-805a-b212-000c1af8df13`
* **Filtered "By chapter" View (`Chapter is not empty` — syllabus only):** `view://3e9ce150-ad87-8002-92f9-000c2755be66`
* **Filtered "Complete list" View:** `view://3f8ce150-ad87-8040-ab02-000c733b05a9`
* **Radicals View:** `view://3ecce150-ad87-8003-b000-000cb899b8c0`
* **Per-Chapter Gallery Views (`mode: "view"`):**
  * **Ch 1:** `view://3eace150-ad87-803f-8c0a-000c8b29f500` | **Ch 2:** `view://3f8ce150-ad87-809d-bd45-000cee307938` | **Ch 3:** `view://3f8ce150-ad87-8039-aa05-000c31a25eb2`
  * **Ch 4:** `view://3f8ce150-ad87-805f-91a5-000c9c5246c5` | **Ch 5:** `view://402ce150-ad87-8018-9567-000ca8cf7032` | **Ch 6:** `view://403ce150-ad87-80b6-a5e2-000ccc726c75`
  * **Ch 7:** `view://40cce150-ad87-80a4-a3c5-000c62cb5fef` | **Ch 8:** `view://411ce150-ad87-80f3-9447-000c7a8ee658` | **Ch 9:** `view://416ce150-ad87-8049-b678-000ca045ca75`
* **Status Dashboard Page:** `https://www.notion.so/402ce150ad8780a1bd15f371ad9a974a` (`page_id: "402ce150-ad87-80a1-bd15-f371ad9a974a"`)
* **Pipeline Status Database:** `https://app.notion.com/p/418ce150ad8780f9a62ce13e31bed755` (`database_id: "418ce150-ad87-80f9-a62c-e13e31bed755"`, `data_source_id: "collection://418ce150-ad87-8062-9921-000bd14f1b6e"`)
  * **All Chapters View (`mode: "view"`):** `view://418ce150-ad87-809b-b485-000ce3123ce1`
  * **By Book View (`mode: "view"`):** `view://418ce150-ad87-81fd-824b-000c4b5017e3`
  * **Status Page Inline View (`inline="true"`):** `url="https://app.notion.com/p/418ce150ad8781d9906fe78d03161b75"` (`view://418ce150-ad87-8127-bd87-000cdf5d29a0`)

---

## 2. Property & Content Schema (MCP Guardrails)

* **Synchronization Mode:** Always pass `"allow_async": false` on `notion-update-page` and `notion-create-pages` calls so relations and uploads commit synchronously.
* **Upload Batch Limit:** Never exceed **10 items** per `notion-create-file-upload` / `upload_batch.py` / attachment cycle.
* **No Duplicate Cards & No Raw S3 URLs:** Match existing cards by `Character` title; always upload local JPGs via `notion-create-attachment` (`file_upload` ID).

| Field / Property | Notion Type | Value Format | Invariants |
| :--- | :--- | :--- | :--- |
| `Character` | Title | `string` | Unique Hanzi primary key. Never create duplicates. |
| `Pinyin` | Text | `string` | Tone-accented Pinyin (e.g. `nǐ hǎo`). |
| `English` | Text | `string` | Textbook gloss or radical/component meaning. |
| `Book` | Select | `"1-1"`, `"1-2"`, `"2-1"`, ... or `null` | **MUST be `null` for derivatives**. Set on all new/graduating syllabus cards (`1-2` Ch 10+, `2-1`, etc.); legacy Ch 1–10 cards retain blank `Book` under zero-backfill unless touched by graduation/dirty-row update. |
| `Chapter` | Select | `"1"`, `"2"`, ... or `null` | **MUST be `null` for unlearned derivatives** (`Radical`, `Component`, `Character`). |
| `Category` | Select | `string` | Syllabus: `Vocabulary`, `Proper Noun`, `Phrases`. Derivatives: `Radical`, `Component`, `Character`. |
| `Part of Speech` | Multi-select | `array of strings` | e.g. `["N"]`, `["Vs", "Ptc"]`; empty `[]` for derivatives/phrases when N/A. |
| `date:Timestamp:start` | Date | `"YYYY-MM-DD"` or `null` | **MUST be `null` for derivatives**. Set strictly from class note dates. |
| `Stroke Order` | URL | `string` | `https://stroke-order.learningweb.moe.edu.tw/searchW.jsp?ID2=1&WORD={Character}` |
| `Handwriting` | Files | `[{"type": "file_upload", "file_upload": {"id": "<uuid>"}}]` | Attached via `notion-update-page` (`allow_async: false`) after `upload_batch.py`. |
| `Components` | Relation | `array of page UUIDs` | 1-level constituent building blocks. Append updates; never clobber existing links. |
| `Used In` | Relation | `array of page URLs` | Notion auto-maintained reverse relation. |
| **Page Body (`content`)** | Markdown | `# {Character} - {Pinyin}` (+ image) | **Option A:** All cards have H1; cards with handwriting append `\n\n![{Character}](file-upload://{file_upload_id})`. |
