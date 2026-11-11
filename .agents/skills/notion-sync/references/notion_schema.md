# Notion Database Schema & Identifiers

## 1. Database & View Identifiers
* **Database ID:** `3e9ce150-ad87-8021-be16-dc92f07b5d20`
* **Data Source URL (Parent for `notion-create-pages`):** `collection://3e9ce150-ad87-80a9-830f-000b635afc70` (`data_source_id: "3e9ce150-ad87-80a9-830f-000b635afc70"`)
* **Unfiltered Audit View URL:** `view://3e9ce150-ad87-805a-b212-000c1af8df13`
* **Filtered "By chapter" View URL:** `view://3e9ce150-ad87-8002-92f9-000c2755be66` (`Chapter is not empty`)
* **Filtered "Complete list" View URL:** `view://3f8ce150-ad87-8040-ab02-000c733b05a9` (`Category in [Vocabulary, Phrases, Proper Noun]`)
* **Chapter Gallery View URLs (`mode: "view"`, zero plan quota):**
  * **Ch 1:** `view://3eace150-ad87-803f-8c0a-000c8b29f500`
  * **Ch 2:** `view://3f8ce150-ad87-809d-bd45-000cee307938`
  * **Ch 3:** `view://3f8ce150-ad87-8039-aa05-000c31a25eb2`
  * **Ch 4:** `view://3f8ce150-ad87-805f-91a5-000c9c5246c5`
  * **Ch 5:** `view://402ce150-ad87-8018-9567-000ca8cf7032`
  * **Ch 6:** `view://403ce150-ad87-80b6-a5e2-000ccc726c75`
  * **Ch 7:** `view://40cce150-ad87-80a4-a3c5-000c62cb5fef`
* **Status Dashboard Page URL:** `https://app.notion.com/p/402ce150ad8780a1bd15f371ad9a974a` (`page_id: "402ce150-ad87-80a1-bd15-f371ad9a974a"`)

---

## 2. Property & Content Schema

*(All MCP payloads are generated automatically by `scripts/reconcile_and_batch.py` following this schema).*

| Field / Property | Notion Type | Value Format | Invariants |
| :--- | :--- | :--- | :--- |
| `Character` | Title | `string` | Unique Hanzi primary key. Never create duplicates. |
| `Pinyin` | Text | `string` | Tone-accented Pinyin (e.g. `nǐ hǎo`). |
| `English` | Text | `string` | Textbook gloss or radical/component meaning. |
| `Chapter` | Select | `string` (`"1"`, `"2"`, ...) or `null` | **MUST be `null` for unlearned derivatives** (`Radical`, `Component`, `Character`). |
| `Category` | Select | `string` | Syllabus: `Vocabulary`, `Proper Noun`, `Phrases`. Derivatives: `Radical`, `Component`, `Character`. |
| `Part of Speech` | Multi-select | `array of strings` | e.g. `["N"]`, `["Vs", "Ptc"]`. Empty `[]` for derivatives and phrases when not applicable. |
| `date:Timestamp:start` | Date | `"YYYY-MM-DD"` or `null` | **MUST be `null` for derivatives**. Populated strictly from class handwriting note dates. |
| `Stroke Order` | URL | `string` | `https://stroke-order.learningweb.moe.edu.tw/searchW.jsp?ID2=1&WORD={Character}` |
| `Handwriting` | Files | `[{"type": "file_upload", "file_upload": {"id": "<uuid>"}}]` | Attached via `notion-update-page` (`allow_async: false`) after `notion-create-attachment`. **Never store raw S3 URLs.** |
| `Components` | Relation | `array of page UUIDs` | 1-level constituent building blocks. Append when updating; never clobber existing relations. |
| `Used In` | Relation | `array of page URLs` | Auto-maintained back-reference. |
| **Page Body (`content`)** | Markdown | `# {Character} - {Pinyin}` (+ image) | **Option A:** Every card has `# {Character} - {Pinyin}`. Cards with handwriting also append `\n\n![{Character}](file-upload://{file_upload_id})`. |
