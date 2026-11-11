#!/usr/bin/env python3
"""
check_status.py
Mandarin NTNU Ingestion Pipeline Inspector & Orchestrator.

Scans the local Mandarin NTNU workspace to evaluate ingestion status across all
chapters, updates status/ingestion_status.json, and identifies concrete unblocked next steps.
"""

import os
import re
import sys
import json
import argparse
from datetime import datetime
from typing import Dict, Any, List, Tuple

# Workspace Paths & Shared Primitives
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(SCRIPT_DIR, "..", "..", "..", "scripts")))

from shared import (  # noqa: E402
    WORKSPACE_ROOT as WORKSPACE_DIR,
    STATUS_DIR,
    STATUS_JSON_PATH,
    BOOK_SCANS_DIR,
    CLASS_NOTES_DIR,
    MY_WRITING_DIR,
    VOCABULARY_JSON as MASTER_LIST_JSON,
    COMPONENTS_JSON,
    ANKI_TSV as ANKI_IMPORT_FILE,
    SYLLABUS_CATEGORIES,
    clean_character_name,
)


def discover_chapters() -> List[int]:
    chapters = set()

    # 1. Book scans
    if os.path.exists(BOOK_SCANS_DIR):
        for f in os.listdir(BOOK_SCANS_DIR):
            m = re.search(r"chapter[-_](\d+)", f, re.IGNORECASE)
            if m:
                chapters.add(int(m.group(1)))

    # 2. Class notes dirs
    if os.path.exists(CLASS_NOTES_DIR):
        for d in os.listdir(CLASS_NOTES_DIR):
            m = re.match(r"chapter[-_](\d+)$", d, re.IGNORECASE)
            if m:
                chapters.add(int(m.group(1)))

    # 3. My writing dirs
    if os.path.exists(MY_WRITING_DIR):
        for d in os.listdir(MY_WRITING_DIR):
            m = re.match(r"chapter[-_](\d+)$", d, re.IGNORECASE)
            if m:
                chapters.add(int(m.group(1)))

    # 4. Master list entries
    if os.path.exists(MASTER_LIST_JSON):
        try:
            with open(MASTER_LIST_JSON, encoding="utf-8") as f:
                items = json.load(f)
                for it in items:
                    ch = it.get("chapter")
                    if isinstance(ch, int):
                        chapters.add(ch)
        except Exception:
            pass

    return sorted(list(chapters))


def load_master_list() -> List[Dict[str, Any]]:
    vocab = []
    if os.path.exists(MASTER_LIST_JSON):
        with open(MASTER_LIST_JSON, encoding="utf-8") as f:
            vocab = json.load(f)
    comps = []
    if os.path.exists(COMPONENTS_JSON):
        with open(COMPONENTS_JSON, encoding="utf-8") as f:
            comps = json.load(f)
    return vocab + comps


LEDGER_PATH = os.path.join(STATUS_DIR, "ledger.json")


def load_ledger() -> Dict[str, Any]:
    if os.path.exists(LEDGER_PATH):
        try:
            with open(LEDGER_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"notion_synced_chapters": [1, 2, 3, 4, 5, 6, 7]}


def save_ledger(ledger: Dict[str, Any]) -> None:
    os.makedirs(STATUS_DIR, exist_ok=True)
    with open(LEDGER_PATH, "w", encoding="utf-8") as f:
        json.dump(ledger, f, ensure_ascii=False, indent=2)


def load_previous_status() -> Dict[str, Any]:
    if not os.path.exists(STATUS_JSON_PATH):
        return {}
    try:
        with open(STATUS_JSON_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def load_anki_info() -> Tuple[set, set]:
    tags = set()
    chars = set()
    if os.path.exists(ANKI_IMPORT_FILE):
        with open(ANKI_IMPORT_FILE, encoding="utf-8") as f:
            for line in f:
                parts = line.strip().split("\t")
                if len(parts) >= 4:
                    chars.add(parts[0].strip())
                    tags.add(parts[3].strip())
    return tags, chars


def inspect_chapter(
    ch: int,
    master_list: list,
    anki_tags: set,
    anki_chars: set,
    prev_chapters: Dict[str, Any] = None,
    synced_chapters: set = None,
    mark_notion_synced: int = None,
) -> Dict[str, Any]:
    prev_chapters = prev_chapters or {}
    synced_chapters = synced_chapters or set()
    prev_d1 = prev_chapters.get(f"chapter_{ch}", {}).get("tasks", {}).get("D1_notion_sync", {})

    # Book scan
    book_scan_path = os.path.join(BOOK_SCANS_DIR, f"vocabulary-chapter-{ch}.pdf")
    has_book_scan = os.path.exists(book_scan_path)

    # Class notes
    ch_notes_dir = os.path.join(CLASS_NOTES_DIR, f"chapter-{ch}")
    note_files = []
    if os.path.exists(ch_notes_dir):
        note_files = sorted([f for f in os.listdir(ch_notes_dir) if f.endswith(".pdf")])
    has_class_notes = len(note_files) > 0

    # Writing crops & manifest
    ch_writing_dir = os.path.join(MY_WRITING_DIR, f"chapter-{ch}")
    writing_files = []
    has_manifest = False
    manifest_data: Dict[str, Any] = {}
    if os.path.exists(ch_writing_dir):
        writing_files = sorted([
            f for f in os.listdir(ch_writing_dir)
            if f.endswith(".jpg") and not f.startswith("page_") and not f.startswith("test_")
        ])
        manifest_path = os.path.join(ch_writing_dir, "manifest.json")
        has_manifest = os.path.exists(manifest_path)
        if has_manifest:
            try:
                with open(manifest_path, "r", encoding="utf-8") as mf:
                    manifest_data = json.load(mf)
            except Exception:
                manifest_data = {}
    has_writing_crops = len(writing_files) > 0

    # Check if any deposited PDFs in class-notes/chapter-{ch}/ are not yet in manifest.json
    unprocessed_pdfs = []
    if has_class_notes:
        if not has_writing_crops:
            unprocessed_pdfs = list(note_files)
        elif has_manifest and manifest_data:
            manifest_sources = [
                str(v.get("source_pdf", ""))
                for v in manifest_data.values()
                if isinstance(v, dict) and v.get("source_pdf")
            ]
            for nf in note_files:
                if not any(nf in src for src in manifest_sources):
                    unprocessed_pdfs.append(nf)

    all_deposited_pdfs_cropped = has_writing_crops and len(unprocessed_pdfs) == 0

    # Master list
    ch_vocab = [it for it in master_list if it.get("chapter") == ch]
    vocab_count = len(ch_vocab)
    has_vocab_extracted = vocab_count > 0

    # Timestamps & crop reconciliation
    crop_chars = {f[:-4] for f in writing_files}
    unreconciled_crops = []
    for it in ch_vocab:
        lchar = clean_character_name(it.get("character", ""))
        if lchar in crop_chars and (not it.get("timestamp") or not it.get("jpg_path")):
            unreconciled_crops.append(it["character"])

    syllabus_words = [it for it in ch_vocab if it.get("category") in SYLLABUS_CATEGORIES]
    ch_vocab_with_ts = [it for it in syllabus_words if it.get("timestamp")]
    ts_count = len(ch_vocab_with_ts)
    core_words = [it for it in syllabus_words if it.get("category") != "Phrases"]
    core_count = len(core_words)
    core_with_ts = len([it for it in core_words if it.get("timestamp")])
    has_timestamps = core_count > 0 and core_with_ts >= core_count and len(unreconciled_crops) == 0

    # Anki export check (both chapter tag presence and all timestamped syllabus items exported)
    ch_anki_tag = f"Chapter_{ch}"
    missing_from_anki = [
        it["character"]
        for it in ch_vocab_with_ts
        if it.get("character") not in anki_chars and clean_character_name(it.get("character", "")) not in anki_chars
    ]
    has_anki = (ch_anki_tag in anki_tags) and has_timestamps and len(missing_from_anki) == 0

    # Task B2 status
    if all_deposited_pdfs_cropped:
        b2_status = "COMPLETED"
        b2_details = f"{len(writing_files)} cropped images in class-notes/my-writing/chapter-{ch}/"
    elif has_class_notes:
        b2_status = "READY"
        if has_writing_crops and unprocessed_pdfs:
            b2_details = f"{len(writing_files)} cropped images; {len(unprocessed_pdfs)} new PDF(s) pending extraction: {', '.join(unprocessed_pdfs)}"
        else:
            b2_details = f"Ready for extraction from {len(unprocessed_pdfs)} class note PDF(s)"
    else:
        b2_status = "BLOCKED_BY_NOTES"
        b2_details = "Ready for extraction from class notes"

    # Task C1 status
    if has_timestamps and len(unprocessed_pdfs) == 0:
        c1_status = "COMPLETED"
        c1_details = f"{ts_count}/{vocab_count} items have timestamps populated"
    elif has_vocab_extracted and len(unreconciled_crops) > 0:
        c1_status = "READY"
        c1_details = f"{ts_count}/{vocab_count} items have timestamps; {len(unreconciled_crops)} new crop(s) ready to reconcile"
    elif has_vocab_extracted and ts_count > 0 and len(unreconciled_crops) == 0:
        c1_status = "PARTIAL" if len(unprocessed_pdfs) == 0 else "PENDING_PREREQUISITES"
        c1_details = f"{ts_count}/{vocab_count} items reconciled from current PDFs; awaiting remaining class notes"
    elif has_vocab_extracted and has_writing_crops:
        c1_status = "READY"
        c1_details = f"{ts_count}/{vocab_count} items have timestamps populated"
    else:
        c1_status = "PENDING_PREREQUISITES"
        c1_details = f"{ts_count}/{vocab_count} items have timestamps populated" if has_vocab_extracted else "Requires vocabulary extraction"

    # Task D1 status (only COMPLETED once Notion sync/audit is recorded or verified)
    notion_synced_previously = (ch in synced_chapters) or (prev_d1.get("status") == "COMPLETED")
    if (
        has_vocab_extracted
        and has_timestamps
        and len(unprocessed_pdfs) == 0
        and len(unreconciled_crops) == 0
        and (mark_notion_synced == ch or notion_synced_previously)
    ):
        d1_status = "COMPLETED"
        d1_details = "Cards seeded, images attached & verified"
    elif c1_status == "COMPLETED":
        d1_status = "READY"
        d1_details = "Local reconciliation complete; ready for Notion batch sync & audit"
    elif has_vocab_extracted and has_writing_crops and len(unreconciled_crops) > 0:
        d1_status = "READY"
        d1_details = f"Awaiting reconciliation & Notion upload for {len(unreconciled_crops)} new crop(s)"
    elif has_vocab_extracted and ts_count > 0 and len(unreconciled_crops) == 0:
        d1_status = "PARTIAL"
        d1_details = f"{ts_count}/{vocab_count} cards reconciled ({len(writing_files)} crops); awaiting remaining class notes"
    elif has_vocab_extracted and has_writing_crops:
        d1_status = "READY"
        d1_details = "Awaiting reconciliation"
    else:
        d1_status = "PENDING_PREREQUISITES"
        d1_details = "Awaiting reconciliation"

    # Task E1 status
    if has_anki and len(unprocessed_pdfs) == 0:
        e1_status = "COMPLETED"
        e1_details = f"Found in data/anki.tsv with tag {ch_anki_tag}"
    elif has_vocab_extracted and len(missing_from_anki) > 0:
        e1_status = "READY"
        e1_details = f"{len(missing_from_anki)} newly timestamped item(s) ready to export to Anki"
    elif has_vocab_extracted and ts_count > 0 and len(missing_from_anki) == 0:
        e1_status = "PARTIAL"
        e1_details = f"{ts_count}/{vocab_count} current timestamped items exported to Anki; awaiting remaining class notes"
    else:
        e1_status = "PENDING_TIMESTAMPS"
        e1_details = "Pending export script execution"

    # Task Status evaluation
    tasks = {
        "A1_book_scan_deposit": {
            "status": "COMPLETED" if has_book_scan else "PENDING_INPUT",
            "artifact": f"vocabulary/book-scans/vocabulary-chapter-{ch}.pdf" if has_book_scan else None,
            "details": f"Found PDF ({os.path.getsize(book_scan_path):,} bytes)" if has_book_scan else "No textbook scan uploaded yet"
        },
        "A2_book_vocab_extraction": {
            "status": "COMPLETED" if has_vocab_extracted else ("READY" if has_book_scan else "BLOCKED_BY_SCAN"),
            "count": vocab_count,
            "details": f"{vocab_count} words in master list" if has_vocab_extracted else "Awaiting extraction from textbook scan"
        },
        "B1_class_notes_deposit": {
            "status": "COMPLETED" if has_class_notes else "PENDING_INPUT",
            "count": len(note_files),
            "files": sorted(note_files),
            "details": f"{len(note_files)} note PDF(s) deposited" if has_class_notes else "No handwriting note PDFs uploaded"
        },
        "B2_handwriting_grid_extraction": {
            "status": b2_status,
            "crop_count": len(writing_files),
            "has_manifest": has_manifest,
            "unprocessed_pdfs": unprocessed_pdfs,
            "details": b2_details
        },
        "C1_reconciliation_and_timestamps": {
            "status": c1_status,
            "timestamps_populated": ts_count,
            "total_vocab": vocab_count,
            "unreconciled_crops": unreconciled_crops,
            "details": c1_details
        },
        "D1_notion_sync": {
            "status": d1_status,
            "details": d1_details
        },
        "E1_anki_export": {
            "status": e1_status,
            "missing_from_anki": missing_from_anki,
            "details": e1_details
        }
    }

    # Overall chapter state (7 canonical lifecycle states)
    if all(t["status"] == "COMPLETED" for t in tasks.values()):
        overall = "FULLY_INGESTED"
    elif c1_status == "COMPLETED" and (d1_status != "COMPLETED" or e1_status != "COMPLETED"):
        overall = "READY_FOR_SYNC"
    elif has_vocab_extracted and has_writing_crops and c1_status == "READY":
        overall = "READY_FOR_RECONCILIATION"
    elif c1_status == "PARTIAL" or (has_vocab_extracted and ts_count > 0 and not has_timestamps):
        overall = "PARTIALLY_INGESTED_AWAITING_MORE_NOTES"
    elif has_vocab_extracted and not has_class_notes:
        overall = "BOOK_SCAN_FIRST_PENDING_HANDWRITING"
    elif all_deposited_pdfs_cropped and not has_book_scan:
        overall = "HANDWRITING_FIRST_PENDING_BOOK_SCAN"
    else:
        overall = "INPUTS_READY_PENDING_EXTRACTION"

    return {
        "chapter": ch,
        "overall_status": overall,
        "tasks": tasks
    }


def generate_status_report(mark_notion_synced: int = None) -> Dict[str, Any]:
    ledger = load_ledger()
    synced_chapters = set(ledger.get("notion_synced_chapters", []))
    if mark_notion_synced is not None:
        synced_chapters.add(mark_notion_synced)
        save_ledger({"notion_synced_chapters": sorted(list(synced_chapters))})

    prev_status = load_previous_status()
    prev_chapters = prev_status.get("chapters", {})
    chapters = discover_chapters()
    master_list = load_master_list()
    anki_tags, anki_chars = load_anki_info()

    derivatives = [it for it in master_list if it.get("chapter") is None]

    chapter_reports = {}
    for ch in chapters:
        chapter_reports[f"chapter_{ch}"] = inspect_chapter(
            ch,
            master_list,
            anki_tags,
            anki_chars,
            prev_chapters=prev_chapters,
            synced_chapters=synced_chapters,
            mark_notion_synced=mark_notion_synced,
        )

    report = {
        "version": "1.0.0",
        "last_updated": datetime.now().isoformat(),
        "summary": {
            "total_chapters_tracked": len(chapters),
            "chapters": chapters,
            "total_vocabulary_items": len(master_list),
            "syllabus_vocabulary_items": len([it for it in master_list if it.get("chapter") is not None]),
            "unlearned_derivatives_items": len(derivatives),
            "anki_export_present": os.path.exists(ANKI_IMPORT_FILE)
        },
        "chapters": chapter_reports
    }
    return report


def get_next_actions_for_chapter(ch: int, ch_data: Dict[str, Any]) -> List[Dict[str, Any]]:
    tasks = ch_data.get("tasks", {})
    state = ch_data.get("overall_status", "UNKNOWN")
    actions = []

    a1 = tasks.get("A1_book_scan_deposit", {})
    a2 = tasks.get("A2_book_vocab_extraction", {})
    b1 = tasks.get("B1_class_notes_deposit", {})
    b2 = tasks.get("B2_handwriting_grid_extraction", {})
    c1 = tasks.get("C1_reconciliation_and_timestamps", {})
    d1 = tasks.get("D1_notion_sync", {})
    e1 = tasks.get("E1_anki_export", {})

    if state == "FULLY_INGESTED":
        return [{"status": "COMPLETE", "action": f"Chapter {ch} is fully ingested into Notion and Anki. No action required."}]

    # Track A Actions
    if a1.get("status") != "COMPLETED":
        actions.append({
            "track": "Track A (Textbook)",
            "task_id": "TASK_A1_BOOK_SCAN_DEPOSIT",
            "action": f"Deposit textbook scan PDF to 'vocabulary/book-scans/vocabulary-chapter-{ch}.pdf'.",
            "blocked": False
        })
    elif a2.get("status") != "COMPLETED":
        actions.append({
            "track": "Track A (Textbook)",
            "task_id": "TASK_A2_BOOK_VOCAB_EXTRACTION",
            "action": f"Extract vocabulary from 'vocabulary/book-scans/vocabulary-chapter-{ch}.pdf' into 'data/vocabulary.json' (using extract_book_vocab.py to format/verify entries).",
            "blocked": False,
            "skill": "textbook-vocab",
            "tool": ".agents/skills/textbook-vocab/scripts/extract_book_vocab.py"
        })

    # Track B Actions
    if b1.get("status") != "COMPLETED":
        actions.append({
            "track": "Track B (Handwriting)",
            "task_id": "TASK_B1_CLASS_NOTES_DEPOSIT",
            "action": f"Deposit class handwriting PDFs into 'class-notes/chapter-{ch}/'.",
            "blocked": False
        })
    elif b2.get("status") != "COMPLETED":
        unproc = b2.get("unprocessed_pdfs") or []
        pdf_desc = f" ({', '.join(unproc)})" if unproc else ""
        actions.append({
            "track": "Track B (Handwriting)",
            "task_id": "TASK_B2_HANDWRITING_GRID_EXTRACTION",
            "action": f"Rasterize note PDFs{pdf_desc} at 600 DPI and crop character boxes to 380px standardized height.",
            "blocked": False,
            "tool": ".agents/skills/handwriting-crop/scripts/extract_handwriting.py"
        })
    elif c1.get("status") == "PARTIAL":
        remaining = c1.get("total_vocab", 0) - c1.get("timestamps_populated", 0)
        actions.append({
            "track": "Track B (Handwriting)",
            "task_id": "TASK_B1_CLASS_NOTES_DEPOSIT",
            "action": f"Deposit next class handwriting PDF(s) into 'class-notes/chapter-{ch}/' for the remaining {remaining} unwritten vocabulary item(s).",
            "blocked": False
        })

    # Track C Actions (Reconciliation)
    if c1.get("status") not in ("COMPLETED", "PARTIAL"):
        vocab_ready = (a2.get("status") == "COMPLETED")
        writing_ready = (b2.get("status") == "COMPLETED") or (b2.get("crop_count", 0) > 0 and len(c1.get("unreconciled_crops") or []) > 0)
        if vocab_ready and writing_ready:
            actions.append({
                "track": "Track C (Reconciliation)",
                "task_id": "TASK_C1_VOCAB_HANDWRITING_RECONCILIATION",
                "action": f"Reconcile master list with crops in 'class-notes/my-writing/chapter-{ch}/' and sync learning dates.",
                "blocked": False,
                "tool": ".agents/skills/notion-sync/scripts/reconcile_and_batch.py"
            })
        else:
            missing = []
            if not vocab_ready:
                missing.append("Textbook Vocab (Track A)")
            if not writing_ready:
                missing.append("Handwriting Crops (Track B)")
            actions.append({
                "track": "Track C (Reconciliation)",
                "task_id": "TASK_C1_VOCAB_HANDWRITING_RECONCILIATION",
                "action": f"Reconciliation blocked until both inputs are present. Missing: {', '.join(missing)}.",
                "blocked": True
            })

    # Track D Actions (Notion Sync)
    if d1.get("status") not in ("COMPLETED", "PARTIAL"):
        reconciled_or_ready = c1.get("status") in ("COMPLETED", "PARTIAL", "READY") and b2.get("crop_count", 0) > 0 and a2.get("status") == "COMPLETED"
        actions.append({
            "track": "Track D (Notion)",
            "task_id": "TASK_D4_NOTION_HANDWRITING_BATCH_UPLOAD",
            "action": "Upload flashcard pages and attach handwriting images to Notion collection via safe 10-item batches.",
            "blocked": not reconciled_or_ready,
            "skill": "notion-sync"
        })

    # Track E Actions (Anki Export)
    if e1.get("status") not in ("COMPLETED", "PARTIAL"):
        reconciled = c1.get("status") in ("COMPLETED", "PARTIAL") or len(e1.get("missing_from_anki") or []) > 0
        actions.append({
            "track": "Track E (Anki)",
            "task_id": "TASK_E3_ANKI_TSV_GENERATION",
            "action": "Generate 'data/anki.tsv' using syllable-based numbered Pinyin conversion.",
            "blocked": not reconciled,
            "tool": "python3 .agents/skills/anki-export/scripts/generate_anki_import.py"
        })

    return actions


def sync_readme_matrix(report: Dict[str, Any]) -> None:
    readme_path = os.path.join(STATUS_DIR, "README.md")
    if not os.path.exists(readme_path):
        return
    try:
        with open(readme_path, "r", encoding="utf-8") as f:
            content = f.read()

        matrix_lines = [
            "| Chapter | Overall State | Track A: Book Scan | Track A: Vocab OCR | Track B: Notes PDF | Track B: Writing Crops | Track C: Reconciled | Track D: Notion Sync | Track E: Anki Export |",
            "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |"
        ]
        completed_chapters = []
        for ch_key, ch_data in report.get("chapters", {}).items():
            ch_num = ch_data["chapter"]
            tasks = ch_data["tasks"]
            state = ch_data["overall_status"]
            if state == "FULLY_INGESTED":
                completed_chapters.append(ch_num)
                v_cnt = tasks.get("A2_book_vocab_extraction", {}).get("count", "✅")
                n_cnt = tasks.get("B1_class_notes_deposit", {}).get("count", "✅")
                c_cnt = tasks.get("B2_handwriting_grid_extraction", {}).get("crop_count", "✅")
                r_cnt = tasks.get("C1_reconciliation_and_timestamps", {}).get("timestamps_populated", "✅")
                matrix_lines.append(
                    f"| **Chapter {ch_num}** | `FULLY_INGESTED` | ✅ | ✅ ({v_cnt} words) | ✅ ({n_cnt} notes) | ✅ ({c_cnt} crops) | ✅ ({r_cnt}/{v_cnt} dates) | ✅ | ✅ ({v_cnt} exported) |"
                )
            elif state == "READY_FOR_SYNC":
                v_cnt = tasks.get("A2_book_vocab_extraction", {}).get("count", "✅")
                n_cnt = tasks.get("B1_class_notes_deposit", {}).get("count", "✅")
                c_cnt = tasks.get("B2_handwriting_grid_extraction", {}).get("crop_count", "✅")
                r_cnt = tasks.get("C1_reconciliation_and_timestamps", {}).get("timestamps_populated", "✅")
                matrix_lines.append(
                    f"| **Chapter {ch_num}** | `READY_FOR_SYNC` | ✅ | ✅ ({v_cnt} words) | ✅ ({n_cnt} notes) | ✅ ({c_cnt} crops) | ✅ ({r_cnt}/{v_cnt} dates) | ⏳ (ready for sync) | ✅ ({v_cnt} exported) |"
                )
            else:
                matrix_lines.append(
                    f"| **Chapter {ch_num}** | `INPUTS_READY_PENDING_EXTRACTION` | ✅ | ⏳ | ❌ | ❌ | ⏸️ | ⏸️ | ⏸️ |"
                )
        matrix_table = "\n".join(matrix_lines)

        pattern = r"(## 2\. Current Chapter Ingestion Matrix\n\n).*?(\n\n> \[!NOTE\])"
        if re.search(pattern, content, re.DOTALL):
            new_content = re.sub(pattern, f"\\1{matrix_table}\\2", content, flags=re.DOTALL)
            if new_content != content:
                with open(readme_path, "w", encoding="utf-8") as f:
                    f.write(new_content)
    except Exception as e:
        print(f"[Warning] Failed to sync status/README.md: {e}", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description="Mandarin NTNU Pipeline Status & Next-Step Orchestrator")
    parser.add_argument("--chapter", "-c", type=int, help="Target specific chapter (e.g. 5)")
    parser.add_argument("--mark-notion-synced", type=int, help="Record that Notion sync & audit completed for this chapter")
    parser.add_argument("--json", action="store_true", help="Output raw JSON")
    args = parser.parse_args()

    report = generate_status_report(mark_notion_synced=args.mark_notion_synced)

    # Save fresh report, preserving last_updated if task contents are unchanged
    prev_report = load_previous_status()
    if prev_report:
        r_copy = dict(report)
        p_copy = dict(prev_report)
        r_copy.pop("last_updated", None)
        p_copy.pop("last_updated", None)
        if r_copy == p_copy and "last_updated" in prev_report:
            report["last_updated"] = prev_report["last_updated"]

    os.makedirs(STATUS_DIR, exist_ok=True)
    with open(STATUS_JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    # Keep status/README.md in sync automatically
    sync_readme_matrix(report)

    if args.chapter:
        ch_key = f"chapter_{args.chapter}"
        if ch_key not in report.get("chapters", {}):
            print(f"Error: Chapter {args.chapter} not found in tracked pipeline.", file=sys.stderr)
            sys.exit(1)

        ch_data = report["chapters"][ch_key]
        actions = get_next_actions_for_chapter(args.chapter, ch_data)

        if args.json:
            print(json.dumps({
                "chapter": args.chapter,
                "state": ch_data["overall_status"],
                "tasks": ch_data["tasks"],
                "next_actions": actions
            }, indent=2, ensure_ascii=False))
            return

        print("\n" + "=" * 70)
        print(f"PIPELINE ORCHESTRATION: CHAPTER {args.chapter}")
        print("=" * 70)
        print(f"Overall State: {ch_data['overall_status']}\n")
        print("Current Task Statuses:")
        for tid, tinfo in ch_data.get("tasks", {}).items():
            status_symbol = "✅" if tinfo.get("status") == "COMPLETED" else ("⏳" if tinfo.get("status") == "READY" else "⏸️")
            print(f"  [{status_symbol}] {tid:<35}: {tinfo.get('status')} - {tinfo.get('details', '')}")

        print("\nImmediate Next Actions:")
        for idx, act in enumerate(actions, 1):
            block_indicator = "🚫 [BLOCKED]" if act.get("blocked") else "👉 [READY]"
            print(f"  {idx}. {block_indicator} {act.get('track')}: {act.get('action')}")
            if act.get("tool"):
                print(f"     Command/Script: {act.get('tool')}")
            if act.get("skill"):
                print(f"     Refer to Skill: {act.get('skill')}")
        print("=" * 70 + "\n")
    else:
        if args.json:
            all_actions = {}
            for ch_key, ch_data in report.get("chapters", {}).items():
                ch_num = ch_data["chapter"]
                all_actions[ch_key] = {
                    "overall_status": ch_data["overall_status"],
                    "next_actions": get_next_actions_for_chapter(ch_num, ch_data)
                }
            print(json.dumps({"summary": report["summary"], "chapters": all_actions}, indent=2, ensure_ascii=False))
            return

        # Overall summary
        print(f"Status file generated at: {STATUS_JSON_PATH}")
        print("\n" + "=" * 70)
        print("MANDARIN NTNU INGESTION STATUS & ORCHESTRATION")
        print("=" * 70)
        print(f"Tracked Chapters: {report['summary']['chapters']}")
        print(f"Master List Total: {report['summary']['total_vocabulary_items']} items (Syllabus: {report['summary']['syllabus_vocabulary_items']}, Derivatives: {report['summary']['unlearned_derivatives_items']})")
        print("-" * 70)
        print(f"{'Chapter':<10} | {'Overall State':<32} | {'Book':<6} | {'Notes':<6} | {'Writing':<7} | {'Anki':<6}")
        print("-" * 70)
        for ch_key, ch_data in report.get("chapters", {}).items():
            ch_num = ch_data["chapter"]
            tasks = ch_data["tasks"]
            b_scan = "✅" if tasks["A1_book_scan_deposit"]["status"] == "COMPLETED" else "❌"
            notes = "✅" if tasks["B1_class_notes_deposit"]["status"] == "COMPLETED" else "❌"
            crops = "✅" if tasks["B2_handwriting_grid_extraction"]["status"] == "COMPLETED" else "❌"
            anki = "✅" if tasks["E1_anki_export"]["status"] == "COMPLETED" else "❌"
            print(f"Chapter {ch_num:<2} | {ch_data['overall_status']:<32} | {b_scan:<6} | {notes:<6} | {crops:<7} | {anki:<6}")

        print("\nChapters Requiring Action:")
        has_pending = False
        for ch_key, ch_data in report.get("chapters", {}).items():
            if ch_data["overall_status"] != "FULLY_INGESTED":
                has_pending = True
                ch_num = ch_data["chapter"]
                actions = get_next_actions_for_chapter(ch_num, ch_data)
                print(f"\n  ▶ Chapter {ch_num} ({ch_data['overall_status']}):")
                for act in actions:
                    if not act.get("blocked"):
                        print(f"    - [READY] {act.get('track')}: {act.get('action')}")
                    else:
                        print(f"    - [BLOCKED] {act.get('track')}: {act.get('action')}")
        if not has_pending:
            print("  All chapters are fully ingested!")
        print("=" * 70 + "\n")


if __name__ == "__main__":
    main()
