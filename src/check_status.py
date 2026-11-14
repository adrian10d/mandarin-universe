"""Mandarin NTNU Ingestion Pipeline Inspector & Orchestrator."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.models import IngestionStatusReport, Ledger
from src.shared import (
    ANKI_TSV,
    BOOK_SCANS_DIR,
    CLASS_NOTES_DIR,
    COMPONENTS_JSON,
    LEDGER_JSON,
    MY_WRITING_DIR,
    STATUS_DIR,
    STATUS_JSON_PATH,
    SYLLABUS_CATEGORIES,
    VOCABULARY_JSON,
    clean_character_name,
)


def _extract_chapter_numbers_from_dir(directory: str, pattern: str) -> set[int]:
    """Scans a directory for filenames/subdirectories matching a chapter regex pattern."""
    found: set[int] = set()
    if not Path(directory).exists():
        return found
    for entry in os.listdir(directory):
        match = re.search(pattern, entry, re.IGNORECASE)
        if match:
            found.add(int(match.group(1)))
    return found


def discover_chapters() -> list[int]:
    """Discovers all chapter numbers present in book scans, class notes, crops, or vocabulary.json."""
    chapters: set[int] = set()
    chapters.update(_extract_chapter_numbers_from_dir(BOOK_SCANS_DIR, r"chapter[-_](\d+)"))
    chapters.update(_extract_chapter_numbers_from_dir(CLASS_NOTES_DIR, r"^chapter[-_](\d+)$"))
    chapters.update(_extract_chapter_numbers_from_dir(MY_WRITING_DIR, r"^chapter[-_](\d+)$"))

    vocab_path = Path(VOCABULARY_JSON)
    if vocab_path.exists():
        try:
            items = json.loads(vocab_path.read_text(encoding="utf-8"))
            for item in items:
                ch = item.get("chapter")
                if isinstance(ch, int):
                    chapters.add(ch)
        except (OSError, json.JSONDecodeError):
            pass

    return sorted(chapters)


def load_master_list() -> list[dict[str, Any]]:
    """Loads combined syllabus vocabulary and unlearned building blocks."""
    vocab: list[dict[str, Any]] = []
    vocab_path = Path(VOCABULARY_JSON)
    if vocab_path.exists():
        vocab = json.loads(vocab_path.read_text(encoding="utf-8"))
    comps: list[dict[str, Any]] = []
    comp_path = Path(COMPONENTS_JSON)
    if comp_path.exists():
        comps = json.loads(comp_path.read_text(encoding="utf-8"))
    return vocab + comps


def load_ledger() -> dict[str, Any]:
    """Loads status/ledger.json or returns the default synced chapter list."""
    ledger_path = Path(LEDGER_JSON)
    if ledger_path.exists():
        try:
            data = json.loads(ledger_path.read_text(encoding="utf-8"))
            return Ledger.model_validate(data).model_dump()
        except (OSError, ValueError):
            pass
    return {"notion_synced_chapters": [1, 2, 3, 4, 5, 6, 7]}


def save_ledger(ledger: dict[str, Any]) -> None:
    """Validates and writes status/ledger.json."""
    validated = Ledger.model_validate(ledger).model_dump()
    Path(STATUS_DIR).mkdir(parents=True, exist_ok=True)
    Path(LEDGER_JSON).write_text(json.dumps(validated, ensure_ascii=False, indent=2), encoding="utf-8")


def load_previous_status() -> dict[str, Any]:
    """Loads existing status/ingestion_status.json if present."""
    status_path = Path(STATUS_JSON_PATH)
    if not status_path.exists():
        return {}
    try:
        data = json.loads(status_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def load_anki_info() -> tuple[set[str], set[str]]:
    """Returns (all_tag_strings, exported_hanzi_set) from data/anki.tsv."""
    tags: set[str] = set()
    chars: set[str] = set()
    anki_path = Path(ANKI_TSV)
    if anki_path.exists():
        for line in anki_path.read_text(encoding="utf-8").splitlines():
            parts = line.strip().split("\t")
            if len(parts) >= 4:
                chars.add(parts[0].strip())
                for tok in parts[3].strip().split():
                    tags.add(tok)
                tags.add(parts[3].strip())
    return tags, chars


def _inspect_writing_dir(ch: int, note_files: list[str]) -> tuple[list[str], bool, list[str]]:
    """Inspects class-notes/my-writing/chapter-{ch} for crops, manifest, and unprocessed PDFs."""
    ch_writing_dir = Path(MY_WRITING_DIR) / f"chapter-{ch}"
    writing_files: list[str] = []
    has_manifest = False
    manifest_data: dict[str, Any] = {}
    if ch_writing_dir.exists():
        writing_files = sorted(
            f for f in os.listdir(ch_writing_dir) if f.endswith(".jpg") and not f.startswith(("page_", "test_"))
        )
        manifest_path = ch_writing_dir / "manifest.json"
        has_manifest = manifest_path.exists()
        if has_manifest:
            try:
                manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                manifest_data = {}

    unprocessed_pdfs: list[str] = []
    if note_files:
        if not writing_files:
            unprocessed_pdfs = list(note_files)
        elif has_manifest and manifest_data:
            manifest_sources = [
                str(v.get("source_pdf", ""))
                for v in manifest_data.values()
                if isinstance(v, dict) and v.get("source_pdf")
            ]
            unprocessed_pdfs = [nf for nf in note_files if not any(nf in src for src in manifest_sources)]
    return writing_files, has_manifest, unprocessed_pdfs


def has_chapter_contact_sheet(ch: int) -> bool:
    """Returns True if contact_sheet.png exists in class-notes/my-writing/chapter-{ch}/."""
    return (Path(MY_WRITING_DIR) / f"chapter-{ch}" / "contact_sheet.png").is_file()


def _evaluate_b2_status(
    ch: int,
    writing_files: list[str],
    note_files: list[str],
    unprocessed_pdfs: list[str],
) -> tuple[str, str]:
    """Determines status and details string for task B2_handwriting_grid_extraction."""
    if writing_files and not unprocessed_pdfs:
        return "COMPLETED", f"{len(writing_files)} cropped images in class-notes/my-writing/chapter-{ch}/"
    if note_files:
        if writing_files and unprocessed_pdfs:
            msg = (
                f"{len(writing_files)} cropped images; {len(unprocessed_pdfs)} new PDF(s) pending extraction: "
                f"{', '.join(unprocessed_pdfs)}"
            )
            return "READY", msg
        return "READY", f"Ready for extraction from {len(unprocessed_pdfs)} class note PDF(s)"
    return "BLOCKED_BY_NOTES", "Ready for extraction from class notes"


def _evaluate_c1_status(
    *,
    has_timestamps: bool,
    has_vocab_extracted: bool,
    has_writing_crops: bool,
    unprocessed_pdfs: list[str],
    unreconciled_crops: list[str],
    ts_count: int,
    vocab_count: int,
) -> tuple[str, str]:
    """Determines status and details string for task C1_reconciliation_and_timestamps."""
    if has_timestamps and not unprocessed_pdfs:
        return "COMPLETED", f"{ts_count}/{vocab_count} items have timestamps populated"
    if has_vocab_extracted and unreconciled_crops:
        msg = (
            f"{ts_count}/{vocab_count} items have timestamps; {len(unreconciled_crops)} new crop(s) ready to reconcile"
        )
        return "READY", msg
    if has_vocab_extracted and ts_count > 0 and not unreconciled_crops:
        status = "PARTIAL" if not unprocessed_pdfs else "PENDING_PREREQUISITES"
        return status, f"{ts_count}/{vocab_count} items reconciled from current PDFs; awaiting remaining class notes"
    if has_vocab_extracted and has_writing_crops:
        return "READY", f"{ts_count}/{vocab_count} items have timestamps populated"
    details = (
        f"{ts_count}/{vocab_count} items have timestamps populated"
        if has_vocab_extracted
        else "Requires vocabulary extraction"
    )
    return "PENDING_PREREQUISITES", details


def _evaluate_d1_status(
    *,
    c1_status: str,
    has_vocab_extracted: bool,
    has_timestamps: bool,
    has_writing_crops: bool,
    unprocessed_pdfs: list[str],
    unreconciled_crops: list[str],
    notion_synced: bool,
    ts_count: int,
    vocab_count: int,
    crop_count: int,
) -> tuple[str, str]:
    """Determines status and details string for task D1_notion_sync."""
    if has_vocab_extracted and has_timestamps and not unprocessed_pdfs and not unreconciled_crops and notion_synced:
        return "COMPLETED", "Cards seeded, images attached & verified"
    if c1_status == "COMPLETED":
        return "READY", "Local reconciliation complete; ready for Notion batch sync & audit"
    if has_vocab_extracted and has_writing_crops and unreconciled_crops:
        return "READY", f"Awaiting reconciliation & Notion upload for {len(unreconciled_crops)} new crop(s)"
    if has_vocab_extracted and ts_count > 0 and not unreconciled_crops:
        return (
            "PARTIAL",
            f"{ts_count}/{vocab_count} cards reconciled ({crop_count} crops); awaiting remaining class notes",
        )
    if has_vocab_extracted and has_writing_crops:
        return "READY", "Awaiting reconciliation"
    return "PENDING_PREREQUISITES", "Awaiting reconciliation"


def _evaluate_e1_status(
    *,
    ch_anki_tag: str,
    has_anki: bool,
    has_vocab_extracted: bool,
    unprocessed_pdfs: list[str],
    missing_from_anki: list[str],
    ts_count: int,
    vocab_count: int,
) -> tuple[str, str]:
    """Determines status and details string for task E1_anki_export."""
    if has_anki and not unprocessed_pdfs:
        return "COMPLETED", f"Found in data/anki.tsv with tag {ch_anki_tag}"
    if has_vocab_extracted and missing_from_anki:
        return "READY", f"{len(missing_from_anki)} newly timestamped item(s) ready to export to Anki"
    if has_vocab_extracted and ts_count > 0 and not missing_from_anki:
        return (
            "PARTIAL",
            f"{ts_count}/{vocab_count} current timestamped items exported to Anki; awaiting remaining class notes",
        )
    return "PENDING_TIMESTAMPS", "Pending export script execution"


def _determine_overall_status(
    tasks: dict[str, dict[str, Any]],
    *,
    has_vocab_extracted: bool,
    has_writing_crops: bool,
    has_class_notes: bool,
    has_book_scan: bool,
    all_deposited_pdfs_cropped: bool,
    has_timestamps: bool,
    ts_count: int,
) -> str:
    """Computes the 7-state chapter lifecycle status from individual task statuses."""
    if all(t["status"] == "COMPLETED" for t in tasks.values()):
        return "FULLY_INGESTED"
    c1_status = tasks["C1_reconciliation_and_timestamps"]["status"]
    d1_status = tasks["D1_notion_sync"]["status"]
    e1_status = tasks["E1_anki_export"]["status"]
    if c1_status == "COMPLETED" and (d1_status != "COMPLETED" or e1_status != "COMPLETED"):
        return "READY_FOR_SYNC"
    if has_vocab_extracted and has_writing_crops and c1_status == "READY":
        return "READY_FOR_RECONCILIATION"
    if c1_status == "PARTIAL" or (has_vocab_extracted and ts_count > 0 and not has_timestamps):
        return "PARTIALLY_INGESTED_AWAITING_MORE_NOTES"
    if has_vocab_extracted and not has_class_notes:
        return "BOOK_SCAN_FIRST_PENDING_HANDWRITING"
    return (
        "HANDWRITING_FIRST_PENDING_BOOK_SCAN"
        if all_deposited_pdfs_cropped and not has_book_scan
        else "INPUTS_READY_PENDING_EXTRACTION"
    )


def inspect_chapter(
    ch: int,
    master_list: list[dict[str, Any]],
    anki_tags: set[str],
    anki_chars: set[str],
    prev_chapters: dict[str, Any] | None = None,
    synced_chapters: set[int] | None = None,
    mark_notion_synced: int | None = None,
) -> dict[str, Any]:
    """Evaluates all 7 pipeline tasks and overall lifecycle state for chapter ch."""
    prev_chapters = prev_chapters or {}
    synced_chapters = synced_chapters or set()
    prev_d1 = prev_chapters.get(f"chapter_{ch}", {}).get("tasks", {}).get("D1_notion_sync", {})

    book_scan_path = Path(BOOK_SCANS_DIR) / f"vocabulary-chapter-{ch}.pdf"
    has_book_scan = book_scan_path.exists()

    ch_notes_dir = Path(CLASS_NOTES_DIR) / f"chapter-{ch}"
    note_files = sorted(f for f in os.listdir(ch_notes_dir) if f.endswith(".pdf")) if ch_notes_dir.exists() else []
    has_class_notes = len(note_files) > 0

    writing_files, has_manifest, unprocessed_pdfs = _inspect_writing_dir(ch, note_files)
    has_contact_sheet = has_chapter_contact_sheet(ch)
    has_writing_crops = len(writing_files) > 0
    all_deposited_pdfs_cropped = has_writing_crops and not unprocessed_pdfs

    ch_vocab = [it for it in master_list if it.get("chapter") == ch]
    vocab_count = len(ch_vocab)
    has_vocab_extracted = vocab_count > 0

    crop_chars = {f[:-4] for f in writing_files}
    unreconciled_crops = [
        str(it["character"])
        for it in ch_vocab
        if clean_character_name(str(it.get("character", ""))) in crop_chars
        and (not it.get("timestamp") or not it.get("jpg_path"))
    ]

    syllabus_words = [it for it in ch_vocab if it.get("category") in SYLLABUS_CATEGORIES]
    ch_vocab_with_ts = [it for it in syllabus_words if it.get("timestamp")]
    ts_count = len(ch_vocab_with_ts)
    core_words = [it for it in syllabus_words if it.get("category") != "Phrases"]
    core_with_ts = len([it for it in core_words if it.get("timestamp")])
    has_timestamps = len(core_words) > 0 and core_with_ts >= len(core_words) and not unreconciled_crops

    ch_anki_tag = f"Chapter_{ch}"
    missing_from_anki = [
        str(it["character"])
        for it in ch_vocab_with_ts
        if it.get("character") not in anki_chars
        and clean_character_name(str(it.get("character", ""))) not in anki_chars
    ]
    has_anki = (ch_anki_tag in anki_tags) and has_timestamps and not missing_from_anki

    b2_status, b2_details = _evaluate_b2_status(ch, writing_files, note_files, unprocessed_pdfs)
    c1_status, c1_details = _evaluate_c1_status(
        has_timestamps=has_timestamps,
        has_vocab_extracted=has_vocab_extracted,
        has_writing_crops=has_writing_crops,
        unprocessed_pdfs=unprocessed_pdfs,
        unreconciled_crops=unreconciled_crops,
        ts_count=ts_count,
        vocab_count=vocab_count,
    )
    notion_synced = (mark_notion_synced == ch) or (ch in synced_chapters) or (prev_d1.get("status") == "COMPLETED")
    d1_status, d1_details = _evaluate_d1_status(
        c1_status=c1_status,
        has_vocab_extracted=has_vocab_extracted,
        has_timestamps=has_timestamps,
        has_writing_crops=has_writing_crops,
        unprocessed_pdfs=unprocessed_pdfs,
        unreconciled_crops=unreconciled_crops,
        notion_synced=notion_synced,
        ts_count=ts_count,
        vocab_count=vocab_count,
        crop_count=len(writing_files),
    )
    e1_status, e1_details = _evaluate_e1_status(
        ch_anki_tag=ch_anki_tag,
        has_anki=has_anki,
        has_vocab_extracted=has_vocab_extracted,
        unprocessed_pdfs=unprocessed_pdfs,
        missing_from_anki=missing_from_anki,
        ts_count=ts_count,
        vocab_count=vocab_count,
    )

    tasks: dict[str, dict[str, Any]] = {
        "A1_book_scan_deposit": {
            "status": "COMPLETED" if has_book_scan else "PENDING_INPUT",
            "artifact": f"vocabulary/book-scans/vocabulary-chapter-{ch}.pdf" if has_book_scan else None,
            "details": f"Found PDF ({book_scan_path.stat().st_size:,} bytes)"
            if has_book_scan
            else "No textbook scan uploaded yet",
        },
        "A2_book_vocab_extraction": {
            "status": "COMPLETED" if has_vocab_extracted else ("READY" if has_book_scan else "BLOCKED_BY_SCAN"),
            "count": vocab_count,
            "details": f"{vocab_count} words in master list"
            if has_vocab_extracted
            else "Awaiting extraction from textbook scan",
        },
        "B1_class_notes_deposit": {
            "status": "COMPLETED" if has_class_notes else "PENDING_INPUT",
            "count": len(note_files),
            "files": sorted(note_files),
            "details": f"{len(note_files)} note PDF(s) deposited"
            if has_class_notes
            else "No handwriting note PDFs uploaded",
        },
        "B2_handwriting_grid_extraction": {
            "status": b2_status,
            "crop_count": len(writing_files),
            "has_manifest": has_manifest,
            "has_contact_sheet": has_contact_sheet,
            "unprocessed_pdfs": unprocessed_pdfs,
            "details": b2_details,
        },
        "C1_reconciliation_and_timestamps": {
            "status": c1_status,
            "timestamps_populated": ts_count,
            "total_vocab": vocab_count,
            "unreconciled_crops": unreconciled_crops,
            "details": c1_details,
        },
        "D1_notion_sync": {
            "status": d1_status,
            "details": d1_details,
        },
        "E1_anki_export": {
            "status": e1_status,
            "missing_from_anki": missing_from_anki,
            "details": e1_details,
        },
    }

    overall = _determine_overall_status(
        tasks,
        has_vocab_extracted=has_vocab_extracted,
        has_writing_crops=has_writing_crops,
        has_class_notes=has_class_notes,
        has_book_scan=has_book_scan,
        all_deposited_pdfs_cropped=all_deposited_pdfs_cropped,
        has_timestamps=has_timestamps,
        ts_count=ts_count,
    )
    return {
        "chapter": ch,
        "overall_status": overall,
        "tasks": tasks,
    }


def generate_status_report(
    mark_notion_synced: int | None = None,
    *,
    read_only: bool = False,
) -> dict[str, Any]:
    """Generates the global ingestion status report across all discovered chapters."""
    ledger = load_ledger()
    synced_chapters = set(ledger.get("notion_synced_chapters", []))
    if mark_notion_synced is not None:
        synced_chapters.add(mark_notion_synced)
        if not read_only:
            save_ledger({"notion_synced_chapters": sorted(synced_chapters)})

    prev_status = load_previous_status()
    prev_chapters = prev_status.get("chapters", {})
    chapters = discover_chapters()
    master_list = load_master_list()
    anki_tags, anki_chars = load_anki_info()

    derivatives = [it for it in master_list if it.get("chapter") is None]
    chapter_reports: dict[str, Any] = {}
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

    return {
        "version": "1.0.0",
        "last_updated": datetime.now(UTC).isoformat(),
        "summary": {
            "total_chapters_tracked": len(chapters),
            "chapters": chapters,
            "total_vocabulary_items": len(master_list),
            "syllabus_vocabulary_items": len([it for it in master_list if it.get("chapter") is not None]),
            "unlearned_derivatives_items": len(derivatives),
            "anki_export_present": Path(ANKI_TSV).exists(),
        },
        "chapters": chapter_reports,
    }


def _track_a_and_b_actions(ch: int, tasks: dict[str, Any]) -> list[dict[str, Any]]:
    """Builds next actions for Track A (Textbook) and Track B (Handwriting)."""
    actions: list[dict[str, Any]] = []
    a1 = tasks.get("A1_book_scan_deposit", {})
    a2 = tasks.get("A2_book_vocab_extraction", {})
    b1 = tasks.get("B1_class_notes_deposit", {})
    b2 = tasks.get("B2_handwriting_grid_extraction", {})
    c1 = tasks.get("C1_reconciliation_and_timestamps", {})

    if a1.get("status") != "COMPLETED":
        actions.append(
            {
                "track": "Track A (Textbook)",
                "task_id": "TASK_A1_BOOK_SCAN_DEPOSIT",
                "action": f"Deposit textbook scan PDF to 'vocabulary/book-scans/vocabulary-chapter-{ch}.pdf'.",
                "blocked": False,
            }
        )
    elif a2.get("status") != "COMPLETED":
        actions.append(
            {
                "track": "Track A (Textbook)",
                "task_id": "TASK_A2_BOOK_VOCAB_EXTRACTION",
                "action": (
                    f"Extract vocabulary from 'vocabulary/book-scans/vocabulary-chapter-{ch}.pdf' "
                    "into 'data/vocabulary.json' (using extract_book_vocab.py to format/verify entries)."
                ),
                "blocked": False,
                "skill": "textbook-vocab",
                "tool": "src/extract_book_vocab.py",
            }
        )

    if b1.get("status") != "COMPLETED":
        actions.append(
            {
                "track": "Track B (Handwriting)",
                "task_id": "TASK_B1_CLASS_NOTES_DEPOSIT",
                "action": f"Deposit class handwriting PDFs into 'class-notes/chapter-{ch}/'.",
                "blocked": False,
            }
        )
    elif b2.get("status") != "COMPLETED":
        unproc = b2.get("unprocessed_pdfs") or []
        pdf_desc = f" ({', '.join(unproc)})" if unproc else ""
        actions.append(
            {
                "track": "Track B (Handwriting)",
                "task_id": "TASK_B2_HANDWRITING_GRID_EXTRACTION",
                "action": (
                    f"Rasterize note PDFs{pdf_desc} at 600 DPI and crop character boxes to 380px standardized height."
                ),
                "blocked": False,
                "tool": "src/extract_handwriting.py",
            }
        )
    elif c1.get("status") == "PARTIAL":
        remaining = int(c1.get("total_vocab", 0)) - int(c1.get("timestamps_populated", 0))
        actions.append(
            {
                "track": "Track B (Handwriting)",
                "task_id": "TASK_B1_CLASS_NOTES_DEPOSIT",
                "action": (
                    f"Deposit next class handwriting PDF(s) into 'class-notes/chapter-{ch}/' "
                    f"for the remaining {remaining} unwritten vocabulary item(s)."
                ),
                "blocked": False,
            }
        )
    return actions


def _track_c_and_d_actions(ch: int, tasks: dict[str, Any]) -> list[dict[str, Any]]:
    """Builds next actions for Track C (Reconciliation & Anki) and Track D (Notion Sync)."""
    actions: list[dict[str, Any]] = []
    a2 = tasks.get("A2_book_vocab_extraction", {})
    b2 = tasks.get("B2_handwriting_grid_extraction", {})
    c1 = tasks.get("C1_reconciliation_and_timestamps", {})
    d1 = tasks.get("D1_notion_sync", {})
    e1 = tasks.get("E1_anki_export", {})

    if c1.get("status") not in ("COMPLETED", "PARTIAL"):
        vocab_ready = a2.get("status") == "COMPLETED"
        writing_ready = (b2.get("status") == "COMPLETED") or (
            int(b2.get("crop_count", 0)) > 0 and len(c1.get("unreconciled_crops") or []) > 0
        )
        if vocab_ready and writing_ready:
            actions.append(
                {
                    "track": "Track C (Reconciliation & Anki Export)",
                    "task_id": "TASK_C1_VOCAB_HANDWRITING_RECONCILIATION",
                    "action": (
                        f"Reconcile master list with crops in 'class-notes/my-writing/chapter-{ch}/', "
                        "sync learning dates, and auto-export 'data/anki.tsv'."
                    ),
                    "blocked": False,
                    "tool": "src/reconcile_and_batch.py",
                }
            )
        else:
            missing: list[str] = []
            if not vocab_ready:
                missing.append("Textbook Vocab (Track A)")
            if not writing_ready:
                missing.append("Handwriting Crops (Track B)")
            actions.append(
                {
                    "track": "Track C (Reconciliation & Anki Export)",
                    "task_id": "TASK_C1_VOCAB_HANDWRITING_RECONCILIATION",
                    "action": (
                        "Reconciliation & Anki export blocked until both inputs are present. "
                        f"Missing: {', '.join(missing)}."
                    ),
                    "blocked": True,
                }
            )
    elif e1.get("status") not in ("COMPLETED", "PARTIAL"):
        actions.append(
            {
                "track": "Track C (Reconciliation & Anki Export)",
                "task_id": "TASK_C3_TIMESTAMP_AND_ANKI_SYNC",
                "action": (
                    "Regenerate 'data/anki.tsv' from timestamped syllabus vocabulary "
                    "using syllable-based numbered Pinyin conversion."
                ),
                "blocked": False,
                "tool": "src/sync_vocabulary_and_anki.py",
            }
        )

    if d1.get("status") not in ("COMPLETED", "PARTIAL"):
        reconciled_or_ready = (
            c1.get("status") in ("COMPLETED", "PARTIAL", "READY")
            and int(b2.get("crop_count", 0)) > 0
            and a2.get("status") == "COMPLETED"
        )
        actions.append(
            {
                "track": "Track D (Notion)",
                "task_id": "TASK_D4_NOTION_HANDWRITING_BATCH_UPLOAD",
                "action": (
                    "Upload flashcard pages and attach handwriting images to Notion collection "
                    "via safe 10-item batches."
                ),
                "blocked": not reconciled_or_ready,
                "skill": "notion-sync",
            }
        )
    return actions


def get_next_actions_for_chapter(ch: int, ch_data: dict[str, Any]) -> list[dict[str, Any]]:
    """Returns ordered list of immediate next actions for a given chapter."""
    if ch_data.get("overall_status") == "FULLY_INGESTED":
        return [
            {
                "status": "COMPLETE",
                "action": f"Chapter {ch} is fully ingested into Notion and Anki. No action required.",
            }
        ]
    tasks = ch_data.get("tasks", {})
    return _track_a_and_b_actions(ch, tasks) + _track_c_and_d_actions(ch, tasks)


def sync_readme_matrix(report: dict[str, Any]) -> None:
    """Synchronizes the markdown table in status/README.md with the latest report."""
    readme_path = Path(STATUS_DIR) / "README.md"
    if not readme_path.exists():
        return
    try:
        content = readme_path.read_text(encoding="utf-8")
        matrix_lines = [
            (
                "| Chapter | Overall State | Track A: Book Scan | Track A: Vocab OCR | Track B: Notes PDF "
                "| Track B: Writing Crops | Track C: Reconciled | Track D: Notion Sync | Track E: Anki Export |"
            ),
            "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
        ]
        for ch_data in report.get("chapters", {}).values():
            ch_num = ch_data["chapter"]
            tasks = ch_data["tasks"]
            state = ch_data["overall_status"]
            v_cnt = tasks.get("A2_book_vocab_extraction", {}).get("count", "✅")
            n_cnt = tasks.get("B1_class_notes_deposit", {}).get("count", "✅")
            c_cnt = tasks.get("B2_handwriting_grid_extraction", {}).get("crop_count", "✅")
            r_cnt = tasks.get("C1_reconciliation_and_timestamps", {}).get("timestamps_populated", "✅")
            if state == "FULLY_INGESTED":
                matrix_lines.append(
                    f"| **Chapter {ch_num}** | `FULLY_INGESTED` | ✅ | ✅ ({v_cnt} words) | ✅ ({n_cnt} notes) "
                    f"| ✅ ({c_cnt} crops) | ✅ ({r_cnt}/{v_cnt} dates) | ✅ | ✅ ({v_cnt} exported) |"
                )
            elif state == "READY_FOR_SYNC":
                matrix_lines.append(
                    f"| **Chapter {ch_num}** | `READY_FOR_SYNC` | ✅ | ✅ ({v_cnt} words) | ✅ ({n_cnt} notes) "
                    f"| ✅ ({c_cnt} crops) | ✅ ({r_cnt}/{v_cnt} dates) | ⏳ (ready for sync) | ✅ ({v_cnt} exported) |"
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
                readme_path.write_text(new_content, encoding="utf-8")
    except OSError as exc:
        print(f"[Warning] Failed to sync status/README.md: {exc}", file=sys.stderr)


def verify_check_mode(report: dict[str, Any]) -> bool:
    """Validates report schema and ledger consistency in read-only --check mode."""
    IngestionStatusReport.model_validate(report)
    ledger = Ledger.model_validate(load_ledger())
    chapters_map = report.get("chapters", {})
    errors: list[str] = []
    for ch in ledger.notion_synced_chapters:
        ch_data = chapters_map.get(f"chapter_{ch}")
        if not ch_data:
            errors.append(f"Synced chapter {ch} missing from status report.")
            continue
        tasks = ch_data.get("tasks", {})
        errors.extend(
            f"Chapter {ch} in ledger has {task_key} status={tasks.get(task_key, {}).get('status')}"
            for task_key in ("A2_book_vocab_extraction", "C1_reconciliation_and_timestamps", "E1_anki_export")
            if tasks.get(task_key, {}).get("status") != "COMPLETED"
        )
    if errors:
        for err in errors:
            print(f"[Check Error] {err}", file=sys.stderr)
        return False
    return True


def _persist_report(report: dict[str, Any]) -> None:
    """Saves status/ingestion_status.json and updates status/README.md."""
    prev_report = load_previous_status()
    if prev_report:
        r_copy = dict(report)
        p_copy = dict(prev_report)
        r_copy.pop("last_updated", None)
        p_copy.pop("last_updated", None)
        if r_copy == p_copy and "last_updated" in prev_report:
            report["last_updated"] = prev_report["last_updated"]

    Path(STATUS_DIR).mkdir(parents=True, exist_ok=True)
    Path(STATUS_JSON_PATH).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    sync_readme_matrix(report)


def _print_single_chapter(chapter: int, report: dict[str, Any], *, as_json: bool) -> None:
    """Prints status and next actions for a single target chapter."""
    ch_key = f"chapter_{chapter}"
    if ch_key not in report.get("chapters", {}):
        print(f"Error: Chapter {chapter} not found in tracked pipeline.", file=sys.stderr)
        sys.exit(1)

    ch_data = report["chapters"][ch_key]
    actions = get_next_actions_for_chapter(chapter, ch_data)
    if as_json:
        print(
            json.dumps(
                {
                    "chapter": chapter,
                    "state": ch_data["overall_status"],
                    "tasks": ch_data["tasks"],
                    "next_actions": actions,
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return

    print("\n" + "=" * 70)
    print(f"PIPELINE ORCHESTRATION: CHAPTER {chapter}")
    print("=" * 70)
    print(f"Overall State: {ch_data['overall_status']}\n")
    print("Current Task Statuses:")
    for tid, tinfo in ch_data.get("tasks", {}).items():
        status_val = tinfo.get("status")
        status_symbol = "✅" if status_val == "COMPLETED" else ("⏳" if status_val == "READY" else "⏸️")
        print(f"  [{status_symbol}] {tid:<35}: {status_val} - {tinfo.get('details', '')}")

    print("\nImmediate Next Actions:")
    for idx, act in enumerate(actions, 1):
        block_indicator = "🚫 [BLOCKED]" if act.get("blocked") else "👉 [READY]"
        print(f"  {idx}. {block_indicator} {act.get('track')}: {act.get('action')}")
        if act.get("tool"):
            print(f"     Command/Script: {act.get('tool')}")
        if act.get("skill"):
            print(f"     Refer to Skill: {act.get('skill')}")
    print("=" * 70 + "\n")


def _print_all_chapters(report: dict[str, Any], *, as_json: bool, read_only: bool = False) -> None:
    """Prints global summary table and pending actions across all chapters."""
    if as_json:
        all_actions: dict[str, Any] = {}
        for ch_key, ch_data in report.get("chapters", {}).items():
            ch_num = ch_data["chapter"]
            all_actions[ch_key] = {
                "overall_status": ch_data["overall_status"],
                "next_actions": get_next_actions_for_chapter(ch_num, ch_data),
            }
        print(json.dumps({"summary": report["summary"], "chapters": all_actions}, indent=2, ensure_ascii=False))
        return

    if not read_only:
        print(f"Status file generated at: {STATUS_JSON_PATH}")
    print("\n" + "=" * 70)
    print("MANDARIN NTNU INGESTION STATUS & ORCHESTRATION")
    print("=" * 70)
    summary = report["summary"]
    print(f"Tracked Chapters: {summary['chapters']}")
    print(
        f"Master List Total: {summary['total_vocabulary_items']} items "
        f"(Syllabus: {summary['syllabus_vocabulary_items']}, Derivatives: {summary['unlearned_derivatives_items']})"
    )
    print("-" * 70)
    print(f"{'Chapter':<10} | {'Overall State':<32} | {'Book':<6} | {'Notes':<6} | {'Writing':<7} | {'Anki':<6}")
    print("-" * 70)
    for ch_data in report.get("chapters", {}).values():
        ch_num = ch_data["chapter"]
        tasks = ch_data["tasks"]
        b_scan = "✅" if tasks["A1_book_scan_deposit"]["status"] == "COMPLETED" else "❌"
        notes = "✅" if tasks["B1_class_notes_deposit"]["status"] == "COMPLETED" else "❌"
        crops = "✅" if tasks["B2_handwriting_grid_extraction"]["status"] == "COMPLETED" else "❌"
        anki = "✅" if tasks["E1_anki_export"]["status"] == "COMPLETED" else "❌"
        state_str = ch_data["overall_status"]
        print(f"Chapter {ch_num:<2} | {state_str:<32} | {b_scan:<6} | {notes:<6} | {crops:<7} | {anki:<6}")

    print("\nChapters Requiring Action:")
    pending = [ch_d for ch_d in report.get("chapters", {}).values() if ch_d["overall_status"] != "FULLY_INGESTED"]
    if not pending:
        print("  All chapters are fully ingested!")
    for ch_data in pending:
        ch_num = ch_data["chapter"]
        print(f"\n  ▶ Chapter {ch_num} ({ch_data['overall_status']}):")
        for act in get_next_actions_for_chapter(ch_num, ch_data):
            prefix = "[BLOCKED]" if act.get("blocked") else "[READY]"
            print(f"    - {prefix} {act.get('track')}: {act.get('action')}")
    print("=" * 70 + "\n")


def main() -> None:
    """CLI entry point for pipeline status inspection and orchestration."""
    parser = argparse.ArgumentParser(description="Mandarin NTNU Pipeline Status & Next-Step Orchestrator")
    parser.add_argument("--chapter", "-c", type=int, help="Target specific chapter (e.g. 5)")
    parser.add_argument(
        "--mark-notion-synced", type=int, help="Record that Notion sync & audit completed for this chapter"
    )
    parser.add_argument("--json", action="store_true", help="Output raw JSON")
    parser.add_argument("--check", action="store_true", help="Read-only CI check mode (does not mutate status files)")
    args = parser.parse_args()

    report = generate_status_report(mark_notion_synced=args.mark_notion_synced, read_only=args.check)
    if args.check:
        if not verify_check_mode(report):
            sys.exit(1)
    else:
        _persist_report(report)

    if args.chapter:
        _print_single_chapter(args.chapter, report, as_json=args.json)
    else:
        _print_all_chapters(report, as_json=args.json, read_only=args.check)


if __name__ == "__main__":
    main()
