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

from src.models import ChapterRef, IngestionStatusReport
from src.shared import (
    ANKI_TSV,
    BOOK_SCANS_DIR,
    CLASS_NOTES_DIR,
    COMPONENTS_JSON,
    CROPS_DIR,
    CROPS_JSON,
    STATUS_JSON_PATH,
    SYLLABUS_CATEGORIES,
    VOCABULARY_JSON,
    WORKSPACE_ROOT,
    PipelinePaths,
    clean_character_name,
    count_anki_cards,
    discover_chapter_refs,
    discover_crop_files,
    entry_chapter_ref,
    infer_known_book,
    load_components,
    load_crops_manifest,
    load_vocabulary,
    read_json,
    resolve_book_scan_path,
    resolve_chapter_ref,
    resolve_class_notes_dir,
    resolve_crops_dir,
    write_json,
)

README_PATH = os.path.join(WORKSPACE_ROOT, "README.md")
DEFAULT_NOTION_SYNCED_CHAPTERS: tuple[ChapterRef, ...] = tuple(
    ChapterRef(book=infer_known_book(ch) or "1-1", chapter=ch) for ch in range(1, 10)
)
_ANKI_HIERARCHICAL_TAG_RE = re.compile(r"^Book_([A-Za-z0-9]+(?:-[A-Za-z0-9]+)*)::Chapter_(\d+)$")


def _active_paths(paths: PipelinePaths | None = None) -> PipelinePaths:
    """Returns explicit PipelinePaths or resolves from module-level defaults (monkeypatch-compatible)."""
    if paths is not None:
        return paths
    base = PipelinePaths.default()
    return PipelinePaths(
        workspace_root=Path(WORKSPACE_ROOT),
        media_root=base.media_root,
        book_scans_dir=Path(BOOK_SCANS_DIR),
        class_notes_dir=Path(CLASS_NOTES_DIR),
        crops_dir=Path(CROPS_DIR),
        quizes_dir=base.quizes_dir,
        vocabulary_json=Path(VOCABULARY_JSON),
        components_json=Path(COMPONENTS_JSON),
        crops_json=Path(CROPS_JSON),
        anki_tsv=Path(ANKI_TSV),
        dictionary_jsonl=base.dictionary_jsonl,
        status_json=Path(STATUS_JSON_PATH),
        readme_md=Path(README_PATH),
    )


def discover_chapters(paths: PipelinePaths | None = None) -> list[ChapterRef]:
    """Discovers all composite (book, chapter) refs in scans, class notes, crops, or JSON stores."""
    active = _active_paths(paths)
    return discover_chapter_refs(
        scans_dir=str(active.book_scans_dir),
        notes_dir=str(active.class_notes_dir),
        crops_dir=str(active.crops_dir),
        vocab_path=str(active.vocabulary_json),
        crops_json_path=str(active.crops_json),
    )


def load_master_list(paths: PipelinePaths | None = None) -> list[dict[str, Any]]:
    """Loads combined syllabus vocabulary and unlearned building blocks."""
    active = _active_paths(paths)
    return load_vocabulary(active.vocabulary_json) + load_components(active.components_json)


def _parse_synced_ref(item: Any) -> ChapterRef | None:
    """Normalizes a serialized chapter reference (including legacy integer chapters) from ingestion_status.json."""
    if isinstance(item, int) and not isinstance(item, bool):
        inferred = infer_known_book(item)
        return ChapterRef(book=inferred, chapter=item) if inferred is not None else None
    if isinstance(item, str | dict | ChapterRef):
        return ChapterRef.parse(item)
    return None


def _resolve_synced_chapters(
    prev_status: dict[str, Any],
    mark_notion_synced: ChapterRef | None,
    *,
    status_path: Path | None = None,
) -> set[ChapterRef]:
    """Resolves Notion-synced ChapterRefs from previous ingestion_status.json plus optional new mark."""
    summary = prev_status.get("summary")
    synced: set[ChapterRef] = set()
    if isinstance(summary, dict) and "notion_synced_chapters" in summary:
        for item in summary.get("notion_synced_chapters", []):
            parsed = _parse_synced_ref(item)
            if parsed is not None:
                synced.add(parsed)
    else:
        prev_chapters = prev_status.get("chapters") or {}
        for ch_data in prev_chapters.values():
            if (
                isinstance(ch_data, dict)
                and ch_data.get("tasks", {}).get("D1_notion_sync", {}).get("status") == "COMPLETED"
            ):
                ref = entry_chapter_ref(ch_data)
                if ref is not None:
                    synced.add(ref)
        target_status = status_path if status_path is not None else Path(STATUS_JSON_PATH)
        if not synced and not target_status.exists():
            synced = set(DEFAULT_NOTION_SYNCED_CHAPTERS)
    if mark_notion_synced is not None:
        synced.add(mark_notion_synced)
    return synced


def load_previous_status(paths: PipelinePaths | None = None) -> dict[str, Any]:
    """Loads existing root ingestion_status.json if present."""
    data = read_json(_active_paths(paths).status_json)
    return data if isinstance(data, dict) else {}


def load_anki_info(paths: PipelinePaths | None = None) -> tuple[set[ChapterRef], set[str]]:
    """Returns (tagged_chapter_refs, exported_hanzi_set) parsed from hierarchical Anki tags in data/anki.tsv."""
    tagged_refs: set[ChapterRef] = set()
    chars: set[str] = set()
    anki_path = _active_paths(paths).anki_tsv
    if not anki_path.exists():
        return tagged_refs, chars
    for line in anki_path.read_text(encoding="utf-8").splitlines():
        parts = line.strip().split("\t")
        if len(parts) < 4:
            continue
        chars.add(parts[0].strip())
        for tok in parts[3].strip().split():
            match = _ANKI_HIERARCHICAL_TAG_RE.match(tok)
            if match:
                tagged_refs.add(ChapterRef(book=match.group(1), chapter=int(match.group(2))))
    return tagged_refs, chars


def _inspect_writing_dir(
    ref: ChapterRef,
    ch_writing_dir: Path,
    note_files: list[str],
    crops_manifest: dict[str, Any] | None = None,
) -> tuple[list[str], bool, list[str]]:
    """Inspects a chapter crops directory and data/crops.json slice for unprocessed note PDFs."""
    writing_files = [p.name for p in discover_crop_files(ch_writing_dir)]

    manifest_source = crops_manifest if crops_manifest is not None else load_crops_manifest(CROPS_JSON)
    manifest_data = manifest_source.get(ref.key, {})
    has_manifest = isinstance(manifest_data, dict) and bool(manifest_data)

    unprocessed_pdfs: list[str] = []
    if note_files:
        if not writing_files:
            unprocessed_pdfs = list(note_files)
        elif has_manifest:
            manifest_sources = [
                str(v.get("source_pdf", ""))
                for v in manifest_data.values()
                if isinstance(v, dict) and v.get("source_pdf")
            ]
            unprocessed_pdfs = [nf for nf in note_files if not any(nf in src for src in manifest_sources)]
    return writing_files, has_manifest, unprocessed_pdfs


def has_chapter_contact_sheet(
    ref: int | ChapterRef,
    *,
    book: str | None = None,
    paths: PipelinePaths | None = None,
) -> bool:
    """Returns True if contact_sheet.png exists in the resolved chapter crops directory."""
    target = resolve_chapter_ref(ref, book=book)
    return (resolve_crops_dir(target, base_dir=str(_active_paths(paths).crops_dir)) / "contact_sheet.png").is_file()


def _media_display_paths(ref: ChapterRef) -> tuple[str, str, str]:
    """Returns portable display strings (scan_pdf, notes_dir, crops_dir) for a ChapterRef."""
    return (
        f"book-scans/{ref.book}/ch-{ref.chapter}.pdf",
        f"class-notes/{ref.book}/ch-{ref.chapter}/",
        f"crops/{ref.book}/ch-{ref.chapter}/",
    )


def _evaluate_b2_status(
    writing_rel_dir: str,
    writing_files: list[str],
    note_files: list[str],
    unprocessed_pdfs: list[str],
) -> tuple[str, str]:
    """Determines status and details string for task B2_handwriting_grid_extraction."""
    if writing_files and not unprocessed_pdfs:
        return "COMPLETED", f"{len(writing_files)} cropped images in {writing_rel_dir}"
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


def _evaluate_c2_status(
    *,
    ch_anki_tag: str,
    has_anki: bool,
    has_vocab_extracted: bool,
    unprocessed_pdfs: list[str],
    missing_from_anki: list[str],
    ts_count: int,
    vocab_count: int,
) -> tuple[str, str]:
    """Determines status and details string for task C2_anki_export."""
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
    c2_status = tasks["C2_anki_export"]["status"]
    if c1_status == "COMPLETED" and (d1_status != "COMPLETED" or c2_status != "COMPLETED"):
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
    ref: ChapterRef,
    master_list: list[dict[str, Any]],
    anki_refs: set[ChapterRef],
    anki_chars: set[str],
    prev_chapters: dict[str, Any] | None = None,
    synced_chapters: set[ChapterRef] | None = None,
    mark_notion_synced: ChapterRef | None = None,
    crops_manifest: dict[str, Any] | None = None,
    *,
    paths: PipelinePaths | None = None,
) -> dict[str, Any]:
    """Evaluates all 7 pipeline tasks and overall lifecycle state for a (book, chapter) ref."""
    active = _active_paths(paths)
    prev_chapters = prev_chapters or {}
    synced_chapters = synced_chapters or set()
    prev_entry = prev_chapters.get(ref.status_key)
    prev_d1 = (prev_entry or {}).get("tasks", {}).get("D1_notion_sync", {})

    scan_rel, _notes_rel, writing_rel = _media_display_paths(ref)
    book_scan_path = resolve_book_scan_path(ref, base_dir=str(active.book_scans_dir))
    has_book_scan = book_scan_path.exists()

    ch_notes_dir = resolve_class_notes_dir(ref, base_dir=str(active.class_notes_dir))
    note_files = sorted(f for f in os.listdir(ch_notes_dir) if f.endswith(".pdf")) if ch_notes_dir.exists() else []
    has_class_notes = len(note_files) > 0

    ch_writing_dir = resolve_crops_dir(ref, base_dir=str(active.crops_dir))
    writing_files, has_manifest, unprocessed_pdfs = _inspect_writing_dir(
        ref, ch_writing_dir, note_files, crops_manifest
    )
    has_contact_sheet = has_chapter_contact_sheet(ref, paths=active)
    has_writing_crops = len(writing_files) > 0
    all_deposited_pdfs_cropped = has_writing_crops and not unprocessed_pdfs

    ch_vocab = [it for it in master_list if entry_chapter_ref(it) == ref]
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

    ch_anki_tag = ref.anki_tag
    missing_from_anki = [
        str(it["character"])
        for it in ch_vocab_with_ts
        if it.get("character") not in anki_chars
        and clean_character_name(str(it.get("character", ""))) not in anki_chars
    ]
    has_anki = (ref in anki_refs) and has_timestamps and not missing_from_anki

    b2_status, b2_details = _evaluate_b2_status(writing_rel, writing_files, note_files, unprocessed_pdfs)
    c1_status, c1_details = _evaluate_c1_status(
        has_timestamps=has_timestamps,
        has_vocab_extracted=has_vocab_extracted,
        has_writing_crops=has_writing_crops,
        unprocessed_pdfs=unprocessed_pdfs,
        unreconciled_crops=unreconciled_crops,
        ts_count=ts_count,
        vocab_count=vocab_count,
    )
    notion_synced = (mark_notion_synced == ref) or (ref in synced_chapters) or (prev_d1.get("status") == "COMPLETED")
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
    c2_status, c2_details = _evaluate_c2_status(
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
            "artifact": scan_rel if has_book_scan else None,
            "details": "Found textbook scan PDF" if has_book_scan else "No textbook scan uploaded yet",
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
        "C2_anki_export": {
            "status": c2_status,
            "missing_from_anki": missing_from_anki,
            "details": c2_details,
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
        "book": ref.book,
        "chapter": ref.chapter,
        "overall_status": overall,
        "tasks": tasks,
    }


def generate_status_report(
    mark_notion_synced: ChapterRef | int | str | None = None,
    *,
    book: str | None = None,
    paths: PipelinePaths | None = None,
) -> dict[str, Any]:
    """Generates the global ingestion status report across all discovered (book, chapter) refs."""
    active = _active_paths(paths)
    prev_status = load_previous_status(paths=active)
    chapters = discover_chapters(paths=active)
    mark_ref = (
        resolve_chapter_ref(mark_notion_synced, book=book, known_refs=chapters)
        if mark_notion_synced is not None
        else None
    )
    synced_chapters = _resolve_synced_chapters(prev_status, mark_ref, status_path=active.status_json)
    prev_chapters = prev_status.get("chapters", {})
    master_list = load_master_list(paths=active)
    crops_manifest = load_crops_manifest(active.crops_json)
    anki_refs, anki_chars = load_anki_info(paths=active)

    derivatives = [it for it in master_list if it.get("chapter") is None]
    chapter_reports: dict[str, Any] = {}
    for ref in chapters:
        chapter_reports[ref.status_key] = inspect_chapter(
            ref,
            master_list,
            anki_refs,
            anki_chars,
            prev_chapters=prev_chapters,
            synced_chapters=synced_chapters,
            mark_notion_synced=mark_ref,
            crops_manifest=crops_manifest,
            paths=active,
        )

    return {
        "version": "2.0.0",
        "last_updated": datetime.now(UTC).isoformat(),
        "summary": {
            "total_chapters_tracked": len(chapters),
            "chapters": [r.model_dump() for r in chapters],
            "notion_synced_chapters": [r.model_dump() for r in sorted(synced_chapters)],
            "total_vocabulary_items": len(master_list),
            "syllabus_vocabulary_items": len([it for it in master_list if it.get("chapter") is not None]),
            "unlearned_derivatives_items": len(derivatives),
            "anki_export_present": active.anki_tsv.exists(),
        },
        "chapters": chapter_reports,
    }


def _track_a_and_b_actions(ref: ChapterRef, tasks: dict[str, Any]) -> list[dict[str, Any]]:
    """Builds next actions for textbook-vocab (Track A) and handwriting-crop (Track B)."""
    actions: list[dict[str, Any]] = []
    scan_rel, notes_rel, _ = _media_display_paths(ref)
    a1 = tasks.get("A1_book_scan_deposit", {})
    a2 = tasks.get("A2_book_vocab_extraction", {})
    b1 = tasks.get("B1_class_notes_deposit", {})
    b2 = tasks.get("B2_handwriting_grid_extraction", {})
    c1 = tasks.get("C1_reconciliation_and_timestamps", {})

    if a1.get("status") != "COMPLETED":
        actions.append(
            {
                "track": "textbook-vocab (Track A)",
                "task_id": "TASK_A1_BOOK_SCAN_DEPOSIT",
                "action": f"Deposit textbook scan PDF to '{scan_rel}'.",
                "blocked": False,
            }
        )
    elif a2.get("status") != "COMPLETED":
        actions.append(
            {
                "track": "textbook-vocab (Track A)",
                "task_id": "TASK_A2_BOOK_VOCAB_EXTRACTION",
                "action": (
                    f"Extract vocabulary from '{scan_rel}' "
                    "into 'data/vocabulary.json' (using extract_book_vocab.py --book ... to format/verify entries)."
                ),
                "blocked": False,
                "skill": "textbook-vocab",
                "tool": "src/extract_book_vocab.py",
            }
        )

    if b1.get("status") != "COMPLETED":
        actions.append(
            {
                "track": "handwriting-crop (Track B)",
                "task_id": "TASK_B1_CLASS_NOTES_DEPOSIT",
                "action": f"Deposit class handwriting PDFs into '{notes_rel}'.",
                "blocked": False,
            }
        )
    elif b2.get("status") != "COMPLETED":
        unproc = b2.get("unprocessed_pdfs") or []
        pdf_desc = f" ({', '.join(unproc)})" if unproc else ""
        actions.append(
            {
                "track": "handwriting-crop (Track B)",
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
                "track": "handwriting-crop (Track B)",
                "task_id": "TASK_B1_CLASS_NOTES_DEPOSIT",
                "action": (
                    f"Deposit next class handwriting PDF(s) into '{notes_rel}' "
                    f"for the remaining {remaining} unwritten vocabulary item(s)."
                ),
                "blocked": False,
            }
        )
    return actions


def _track_c_and_d_actions(ref: ChapterRef, tasks: dict[str, Any]) -> list[dict[str, Any]]:
    """Builds next actions for notion-sync (Tracks C & D)."""
    actions: list[dict[str, Any]] = []
    _, _, writing_rel = _media_display_paths(ref)
    a2 = tasks.get("A2_book_vocab_extraction", {})
    b2 = tasks.get("B2_handwriting_grid_extraction", {})
    c1 = tasks.get("C1_reconciliation_and_timestamps", {})
    d1 = tasks.get("D1_notion_sync", {})
    c2 = tasks.get("C2_anki_export", {})

    if c1.get("status") not in ("COMPLETED", "PARTIAL"):
        vocab_ready = a2.get("status") == "COMPLETED"
        writing_ready = (b2.get("status") == "COMPLETED") or (
            int(b2.get("crop_count", 0)) > 0 and len(c1.get("unreconciled_crops") or []) > 0
        )
        if vocab_ready and writing_ready:
            actions.append(
                {
                    "track": "notion-sync (Track C: Reconciliation & Anki Export)",
                    "task_id": "TASK_C1_VOCAB_HANDWRITING_RECONCILIATION",
                    "action": (
                        f"Reconcile master list with crops in '{writing_rel}', "
                        "sync learning dates, and auto-export 'data/anki.tsv'."
                    ),
                    "blocked": False,
                    "tool": "src/reconcile_and_batch.py",
                }
            )
        else:
            missing: list[str] = []
            if not vocab_ready:
                missing.append("textbook-vocab (Track A)")
            if not writing_ready:
                missing.append("handwriting-crop (Track B)")
            actions.append(
                {
                    "track": "notion-sync (Track C: Reconciliation & Anki Export)",
                    "task_id": "TASK_C1_VOCAB_HANDWRITING_RECONCILIATION",
                    "action": (
                        "Reconciliation & Anki export blocked until both inputs are present. "
                        f"Missing: {', '.join(missing)}."
                    ),
                    "blocked": True,
                }
            )
    elif c2.get("status") not in ("COMPLETED", "PARTIAL"):
        actions.append(
            {
                "track": "notion-sync (Track C: Reconciliation & Anki Export)",
                "task_id": "TASK_C2_ANKI_TSV_EXPORT",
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
                "track": "notion-sync (Track D: Notion)",
                "task_id": "TASK_D1_NOTION_CLOUD_SYNC",
                "action": (
                    "Upload flashcard pages and attach handwriting images to Notion collection "
                    "via safe 10-item batches."
                ),
                "blocked": not reconciled_or_ready,
                "skill": "notion-sync",
            }
        )
    return actions


def get_next_actions_for_chapter(ch_or_ref: int | ChapterRef, ch_data: dict[str, Any]) -> list[dict[str, Any]]:
    """Returns ordered list of immediate next actions for a given (book, chapter)."""
    if isinstance(ch_or_ref, ChapterRef):
        ref = ch_or_ref
    else:
        book_val = str(ch_data.get("book") or infer_known_book(ch_or_ref) or "custom")
        ref = ChapterRef(book=book_val, chapter=ch_or_ref)
    if ch_data.get("overall_status") == "FULLY_INGESTED":
        return [
            {
                "status": "COMPLETE",
                "action": (
                    f"Book {ref.book} Chapter {ref.chapter} is fully ingested into Notion and Anki. No action required."
                ),
            }
        ]
    tasks = ch_data.get("tasks", {})
    return _track_a_and_b_actions(ref, tasks) + _track_c_and_d_actions(ref, tasks)


def _replace_marker_block(content: str, marker_name: str, body: str) -> str:
    """Replaces text between HTML comment markers if present."""
    start = f"<!-- {marker_name}_START -->"
    end = f"<!-- {marker_name}_END -->"
    pattern = re.compile(rf"({re.escape(start)}\n).*?(\n{re.escape(end)})", re.DOTALL)
    return pattern.sub(rf"\g<1>{body}\g<2>", content)


def _format_readme_matrix_row(ch_data: dict[str, Any]) -> str:
    """Formats a single (book, chapter) row for the root README.md ingestion matrix."""
    ch_num = int(ch_data["chapter"])
    book_id = str(ch_data.get("book") or infer_known_book(ch_num) or "?")
    tasks = ch_data["tasks"]
    state = ch_data["overall_status"]
    v_cnt = tasks.get("A2_book_vocab_extraction", {}).get("count", 0)
    n_cnt = tasks.get("B1_class_notes_deposit", {}).get("count", 0)
    c_cnt = tasks.get("B2_handwriting_grid_extraction", {}).get("crop_count", 0)
    r_cnt = tasks.get("C1_reconciliation_and_timestamps", {}).get("timestamps_populated", 0)

    if state in ("FULLY_INGESTED", "READY_FOR_SYNC"):
        cells = (
            "✅",
            f"✅ ({v_cnt} words)",
            f"✅ ({n_cnt} notes)",
            f"✅ ({c_cnt} crops)",
            f"✅ ({r_cnt}/{v_cnt} dates)",
            f"✅ ({v_cnt} exported)",
            "✅" if state == "FULLY_INGESTED" else "⏳ (ready)",
        )
    else:
        scan_ok = tasks.get("A1_book_scan_deposit", {}).get("status") == "COMPLETED"
        cells = (
            "✅" if scan_ok else "❌",
            f"✅ ({v_cnt} words)" if v_cnt else ("⏳" if scan_ok else "⏸️"),
            f"✅ ({n_cnt} notes)" if n_cnt else "❌",
            f"✅ ({c_cnt} crops)" if c_cnt else "❌",
            f"⏳ ({r_cnt}/{v_cnt} dates)" if r_cnt else "⏸️",
            f"⏳ ({r_cnt} exported)" if r_cnt else "⏸️",
            "⏸️",
        )
    return f"| {book_id} | **Chapter {ch_num}** | `{state}` | {' | '.join(cells)} |"


def sync_readme_matrix(report: dict[str, Any], *, paths: PipelinePaths | None = None) -> None:
    """Synchronizes root README.md badges, curriculum summary, and chapter matrix with the report."""
    active = _active_paths(paths)
    readme_path = active.readme_md
    if not readme_path.exists():
        return
    try:
        content = readme_path.read_text(encoding="utf-8")
        summary = report.get("summary", {})
        chapters = list(report.get("chapters", {}).values())
        ingested_cnt = sum(1 for ch_d in chapters if ch_d.get("overall_status") == "FULLY_INGESTED")
        total_chapters = int(summary.get("total_chapters_tracked", len(chapters)))
        vocab_cnt = int(summary.get("syllabus_vocabulary_items", 0))
        comp_cnt = int(summary.get("unlearned_derivatives_items", 0))
        anki_cnt = count_anki_cards(active.anki_tsv)

        badges_block = "\n".join(
            [
                (
                    "[![Chapters Ingested](https://img.shields.io/badge/Chapters-"
                    f"{ingested_cnt}%20%2F%20{total_chapters}%20Ingested-blue?style=flat-square)](#curriculum-status)"
                ),
                (
                    "[![Active Flashcards](https://img.shields.io/badge/Anki_Deck-"
                    f"{anki_cnt}%20Cards-green?style=flat-square)](data/anki.tsv)"
                ),
                (
                    "[![Vocabulary Master](https://img.shields.io/badge/Vocabulary-"
                    f"{vocab_cnt}%20Words-orange?style=flat-square)](data/vocabulary.json)"
                ),
                (
                    "[![Building Blocks](https://img.shields.io/badge/Building_Blocks-"
                    f"{comp_cnt}%20Items-purple?style=flat-square)](data/components.json)"
                ),
                (
                    "[![Notion Status Dashboard](https://img.shields.io/badge/Notion-Status_Dashboard-"
                    "000000?style=flat-square&logo=notion&logoColor=white)]"
                    "(https://www.notion.so/402ce150ad8780a1bd15f371ad9a974a)"
                ),
            ]
        )

        matrix_lines = [
            (
                "| Book | Chapter | Overall State | textbook-vocab (Track A): Book Scan "
                "| textbook-vocab (Track A): Vocab OCR | handwriting-crop (Track B): Notes PDF "
                "| handwriting-crop (Track B): Crops | notion-sync (Track C): Reconciled "
                "| notion-sync (Track C): Anki Export | notion-sync (Track D): Notion Sync |"
            ),
            "| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
            *[_format_readme_matrix_row(ch_data) for ch_data in chapters],
        ]
        dashboard_block = "\n".join(
            [
                (
                    "* **Active Textbook:** Practical Audio-Visual Chinese `1-2` "
                    "(Chapters 6–10; Book `1-1` Ch 1–5 complete)."
                ),
                (
                    f"* **Verified Totals:** **{ingested_cnt} / {total_chapters}** chapters fully ingested, "
                    f"**{vocab_cnt}** syllabus vocabulary items (`data/vocabulary.json`), "
                    f"**{comp_cnt}** building-block derivatives (`data/components.json`), and "
                    f"**{anki_cnt}** unique Anki flashcards (`data/anki.tsv`)."
                ),
                (
                    "* **Live Notion Knowledge Graph:** "
                    "[Mandarin NTNU Status Page](https://www.notion.so/402ce150ad8780a1bd15f371ad9a974a)"
                ),
                "",
                *matrix_lines,
                "",
                "> [!NOTE]",
                (
                    f"> **Data Integrity Notes:** `data/anki.tsv` exports **{anki_cnt}** unique Hanzi cards from "
                    f"**{vocab_cnt}** syllabus items because cross-chapter duplicate words are deduplicated into "
                    "merged flashcards. Handwriting crop counts on disk can exceed syllabus word counts when extra "
                    "practice characters/phrases from class worksheets are cropped."
                ),
            ]
        )
        new_content = _replace_marker_block(content, "STATUS_BADGES", badges_block)
        new_content = _replace_marker_block(new_content, "STATUS_DASHBOARD", dashboard_block)
        if new_content != content:
            readme_path.write_text(new_content, encoding="utf-8")
    except OSError as exc:
        print(f"[Warning] Failed to sync README.md: {exc}", file=sys.stderr)


def verify_check_mode(report: dict[str, Any]) -> bool:
    """Validates report schema and synced-chapter consistency in read-only --check mode."""
    validated = IngestionStatusReport.model_validate(report)
    chapters_map = report.get("chapters", {})
    errors: list[str] = []
    for ref in validated.summary.notion_synced_chapters:
        ch_data = chapters_map.get(ref.status_key)
        if not ch_data:
            errors.append(f"Synced chapter {ref.key} missing from status report.")
            continue
        tasks = ch_data.get("tasks", {})
        errors.extend(
            f"{ref.key} marked Notion-synced has {task_key} status={tasks.get(task_key, {}).get('status')}"
            for task_key in ("A2_book_vocab_extraction", "C1_reconciliation_and_timestamps", "C2_anki_export")
            if tasks.get(task_key, {}).get("status") != "COMPLETED"
        )
    if errors:
        for err in errors:
            print(f"[Check Error] {err}", file=sys.stderr)
        return False
    return True


def _persist_report(report: dict[str, Any], *, paths: PipelinePaths | None = None) -> None:
    """Saves root ingestion_status.json and updates root README.md."""
    active = _active_paths(paths)
    prev_report = load_previous_status(paths=active)
    if prev_report:
        r_copy = dict(report)
        p_copy = dict(prev_report)
        r_copy.pop("last_updated", None)
        p_copy.pop("last_updated", None)
        if r_copy == p_copy and "last_updated" in prev_report:
            report["last_updated"] = prev_report["last_updated"]

    write_json(active.status_json, report)
    sync_readme_matrix(report, paths=active)


def _print_single_chapter(ref: ChapterRef, report: dict[str, Any], *, as_json: bool) -> None:
    """Prints status and next actions for a single target (book, chapter)."""
    ch_key = ref.status_key
    if ch_key not in report.get("chapters", {}):
        print(f"Error: {ref.key} not found in tracked pipeline.", file=sys.stderr)
        sys.exit(1)

    ch_data = report["chapters"][ch_key]
    actions = get_next_actions_for_chapter(ref, ch_data)
    if as_json:
        print(
            json.dumps(
                {
                    "book": ref.book,
                    "chapter": ref.chapter,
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
    print(f"PIPELINE ORCHESTRATION: BOOK {ref.book} CHAPTER {ref.chapter}")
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
            ref = ChapterRef(book=str(ch_data["book"]), chapter=int(ch_data["chapter"]))
            all_actions[ch_key] = {
                "overall_status": ch_data["overall_status"],
                "next_actions": get_next_actions_for_chapter(ref, ch_data),
            }
        print(json.dumps({"summary": report["summary"], "chapters": all_actions}, indent=2, ensure_ascii=False))
        return

    if not read_only:
        print(f"Status file generated at: {STATUS_JSON_PATH}")
    print("\n" + "=" * 78)
    print("MANDARIN NTNU INGESTION STATUS & ORCHESTRATION")
    print("=" * 78)
    summary = report["summary"]
    tracked_keys = [ChapterRef.parse(item).key for item in summary["chapters"]]
    print(f"Tracked Chapters: {tracked_keys}")
    print(
        f"Master List Total: {summary['total_vocabulary_items']} items "
        f"(Syllabus: {summary['syllabus_vocabulary_items']}, Derivatives: {summary['unlearned_derivatives_items']})"
    )
    print("-" * 78)
    print(
        f"{'Book':<6} | {'Chapter':<10} | {'Overall State':<32} "
        f"| {'Book':<6} | {'Notes':<6} | {'Writing':<7} | {'Anki':<6}"
    )
    print("-" * 78)
    for ch_data in report.get("chapters", {}).values():
        book_str = str(ch_data["book"])
        ch_num = ch_data["chapter"]
        tasks = ch_data["tasks"]
        b_scan = "✅" if tasks["A1_book_scan_deposit"]["status"] == "COMPLETED" else "❌"
        notes = "✅" if tasks["B1_class_notes_deposit"]["status"] == "COMPLETED" else "❌"
        crops = "✅" if tasks["B2_handwriting_grid_extraction"]["status"] == "COMPLETED" else "❌"
        anki = "✅" if tasks["C2_anki_export"]["status"] == "COMPLETED" else "❌"
        state_str = ch_data["overall_status"]
        print(
            f"{book_str:<6} | Chapter {ch_num:<2} | {state_str:<32} | {b_scan:<6} | {notes:<6} | {crops:<7} | {anki:<6}"
        )

    print("\nChapters Requiring Action:")
    pending = [ch_d for ch_d in report.get("chapters", {}).values() if ch_d["overall_status"] != "FULLY_INGESTED"]
    if not pending:
        print("  All chapters are fully ingested!")
    for ch_data in pending:
        ref = ChapterRef(book=str(ch_data["book"]), chapter=int(ch_data["chapter"]))
        print(f"\n  ▶ Book {ref.book} Chapter {ref.chapter} ({ch_data['overall_status']}):")
        for act in get_next_actions_for_chapter(ref, ch_data):
            prefix = "[BLOCKED]" if act.get("blocked") else "[READY]"
            print(f"    - {prefix} {act.get('track')}: {act.get('action')}")
    print("=" * 78 + "\n")


def _resolve_cli_ref_arg(
    raw_value: str | None,
    book: str | None,
    known_refs: list[ChapterRef],
) -> ChapterRef | None:
    """Resolves a single CLI chapter/mark value against --book and known_refs."""
    if raw_value is None:
        return None
    return resolve_chapter_ref(raw_value, book=book, known_refs=known_refs)


def main() -> None:
    """CLI entry point for pipeline status inspection and orchestration."""
    parser = argparse.ArgumentParser(description="Mandarin NTNU Pipeline Status & Next-Step Orchestrator")
    parser.add_argument("--book", default=None, help="Target book ID (e.g. '1-2', '2-1')")
    parser.add_argument("--chapter", "-c", default=None, help="Target chapter (e.g. 5 or '2-1:1')")
    parser.add_argument(
        "--mark-notion-synced",
        default=None,
        help="Record Notion sync completion for a chapter (e.g. '1-2:10' or '10' with --book)",
    )
    parser.add_argument("--json", action="store_true", help="Output raw JSON")
    parser.add_argument("--check", action="store_true", help="Read-only CI check mode (does not mutate status files)")
    args = parser.parse_args()

    known_refs = discover_chapters()
    try:
        mark_ref = _resolve_cli_ref_arg(args.mark_notion_synced, args.book, known_refs)
        target_ref = _resolve_cli_ref_arg(args.chapter, args.book, known_refs)
    except ValueError as exc:
        parser.error(str(exc))

    report = generate_status_report(mark_notion_synced=mark_ref)
    if args.check:
        if not verify_check_mode(report):
            sys.exit(1)
    else:
        _persist_report(report)

    if target_ref is not None:
        _print_single_chapter(target_ref, report, as_json=args.json)
    else:
        _print_all_chapters(report, as_json=args.json, read_only=args.check)


if __name__ == "__main__":
    main()
