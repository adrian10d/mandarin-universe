"""Deterministic state and MCP payload builder for Mandarin NTNU Notion Sync (Tracks C & D)."""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
from typing import Any

from src.models import ChapterRef
from src.shared import (
    CROPS_DIR,
    CROPS_JSON,
    DATA_SOURCE_ID,
    DERIVATIVE_CATEGORIES,
    VOCABULARY_JSON,
    clean_character_name,
    discover_chapter_refs,
    entry_chapter_ref,
    format_logical_jpg_path,
    group_and_merge_vocabulary,
    infer_known_book,
    load_crops_manifest,
    merge_duplicate_entries,
    parse_chapter_ref_from_path,
    resolve_chapter_ref,
    resolve_crops_dir,
    resolve_media_path,
    save_vocabulary,
)

BATCH_SIZE = 10
UUID_HEX_LEN = 32
HEX_CHARS = frozenset("0123456789abcdef")


def is_handwriting_present(hw: Any) -> bool:
    """Checks if a Notion row already has a non-empty Handwriting attachment."""
    if not hw:
        return False
    if isinstance(hw, list):
        return len(hw) > 0
    if isinstance(hw, str):
        cleaned = hw.strip()
        if not cleaned or cleaned in ("[]", "null", "None", '""'):
            return False
        if cleaned.startswith("[") and cleaned.endswith("]"):
            try:
                parsed = json.loads(cleaned)
                return isinstance(parsed, list) and len(parsed) > 0
            except json.JSONDecodeError:
                pass
        return len(cleaned) > 0
    return False


def format_body(char: str, pinyin: str, file_upload_id: str | None = None) -> str:
    """Option A canonical page body: H1 Character - Pinyin, plus optional image block."""
    heading = f"# {char} - {pinyin}" if pinyin else f"# {char}"
    if file_upload_id:
        return f"{heading}\n\n![{char}](file-upload://{file_upload_id})"
    return heading


def parse_pos(pos_raw: Any) -> list[str]:
    """Parses Part of Speech values from list, JSON array string, or comma/slash-delimited string."""
    if not pos_raw:
        return []
    if isinstance(pos_raw, list):
        return [str(p).strip() for p in pos_raw if str(p).strip()]
    if isinstance(pos_raw, str):
        cleaned = pos_raw.strip()
        if cleaned.startswith("[") and cleaned.endswith("]"):
            try:
                parsed = json.loads(cleaned)
                if isinstance(parsed, list):
                    return [str(p).strip() for p in parsed if str(p).strip()]
            except json.JSONDecodeError:
                pass
        return [p.strip() for p in re.split(r"[,/]", cleaned) if p.strip()]
    return []


def format_dashed_uuid(raw_id: str) -> str | None:
    """Normalizes a Notion page ID or URL into a lowercase 8-4-4-4-12 dashed UUID."""
    cleaned = raw_id.split("?", maxsplit=1)[0].rstrip("/").split("/")[-1].replace("-", "").strip().lower()
    if len(cleaned) == UUID_HEX_LEN and all(c in HEX_CHARS for c in cleaned):
        return f"{cleaned[:8]}-{cleaned[8:12]}-{cleaned[12:16]}-{cleaned[16:20]}-{cleaned[20:]}"
    return None


def extract_page_id(row: dict[str, Any]) -> str | None:
    """Extracts a normalized dashed UUID from a Notion row's _page_id, id, or url."""
    for key in ("_page_id", "id", "url"):
        val = row.get(key)
        if isinstance(val, str) and val.strip():
            dashed = format_dashed_uuid(val)
            if dashed:
                return dashed
    return None


def parse_relation_ids(rel_raw: Any) -> list[str]:
    """Parses a Notion relation property into a deduplicated list of dashed page UUIDs."""
    if not rel_raw:
        return []
    items = rel_raw
    if isinstance(rel_raw, str):
        try:
            items = json.loads(rel_raw)
        except json.JSONDecodeError:
            items = [rel_raw]
    if not isinstance(items, list):
        return []
    out: list[str] = []
    for item in items:
        dashed = format_dashed_uuid(str(item))
        if dashed and dashed not in out:
            out.append(dashed)
    return out


def _record_created_page(
    existing_map: dict[str, dict[str, Any]],
    char_raw: str,
    pid: str,
) -> None:
    """Inserts or updates a newly created page entry in existing_map."""
    char_key = char_raw.strip()
    was_in_db = char_key in existing_map
    entry = existing_map.setdefault(char_key, {"Character": char_key})
    entry["page_id"] = pid
    if not was_in_db:
        entry["_from_created_pages"] = True


def _merge_created_pages_file(existing_map: dict[str, dict[str, Any]], cp_path: str) -> None:
    """Merges a single created-pages JSON file into existing_map."""
    path = Path(cp_path)
    if not path.exists():
        return
    cp_data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(cp_data, dict) and "pages" not in cp_data and "results" not in cp_data:
        for key, val in cp_data.items():
            if isinstance(val, str):
                pid = format_dashed_uuid(val)
                if pid:
                    _record_created_page(existing_map, key, pid)
        return

    pages_list = cp_data.get("pages", cp_data.get("results", cp_data)) if isinstance(cp_data, dict) else cp_data
    if not isinstance(pages_list, list):
        return
    for page in pages_list:
        if not isinstance(page, dict):
            continue
        char_val = page.get("Character") or page.get("title") or (page.get("properties") or {}).get("Character")
        pid = extract_page_id(page)
        if isinstance(char_val, str) and char_val.strip() and pid:
            _record_created_page(existing_map, char_val, pid)


def load_existing_db(
    existing_db_path: str | None,
    created_pages_paths: list[str] | None = None,
) -> dict[str, dict[str, Any]]:
    """Returns a map of Character -> row dict (with normalized 'page_id')."""
    existing_map: dict[str, dict[str, Any]] = {}
    if existing_db_path and Path(existing_db_path).exists():
        data = json.loads(Path(existing_db_path).read_text(encoding="utf-8"))
        rows = data.get("results", data.get("rows", data)) if isinstance(data, dict) else data
        if isinstance(rows, list):
            for row in rows:
                if isinstance(row, dict) and isinstance(row.get("Character"), str):
                    char_val = row["Character"].strip()
                    pid = extract_page_id(row)
                    if char_val and pid:
                        r_copy = dict(row)
                        r_copy["page_id"] = pid
                        existing_map[char_val] = r_copy

    for cp_path in created_pages_paths or []:
        _merge_created_pages_file(existing_map, cp_path)
    return existing_map


CropKey = tuple[ChapterRef | None, str]


def _read_manifest_dates(
    crops_manifest: dict[str, Any],
    dir_ref: ChapterRef | None,
    manifest_dates: dict[CropKey, str],
) -> None:
    """Loads non-empty dates from unified crops manifest slice into manifest_dates keyed by (dir_ref, char)."""
    if dir_ref is None:
        return
    mdata = crops_manifest.get(dir_ref.key, {})
    if not isinstance(mdata, dict):
        return
    for key, val in mdata.items():
        if isinstance(val, dict) and isinstance(val.get("date"), str) and val["date"]:
            manifest_dates[(dir_ref, str(key))] = val["date"]


def _scan_single_crop_dir(
    directory: str,
    handwriting_dir: str,
    available_files: dict[CropKey, str],
    manifest_dates: dict[CropKey, str],
    *,
    crops_manifest: dict[str, Any],
    explicit_ref: ChapterRef | None = None,
) -> None:
    """Scans a single chapter handwriting directory for manifest dates and .jpg crops."""
    dir_path = Path(directory)
    dir_ref = parse_chapter_ref_from_path(dir_path) or explicit_ref
    _read_manifest_dates(crops_manifest, dir_ref, manifest_dates)

    for fname in os.listdir(directory):
        if not fname.endswith(".jpg") or fname.startswith(("page_", "test_")):
            continue
        char_key = fname[:-4]
        if dir_ref is not None:
            rel_path = format_logical_jpg_path(dir_ref, char_key)
        else:
            rel_sub = os.path.relpath(os.path.join(directory, fname), handwriting_dir).replace("\\", "/")
            rel_path = f"crops/{rel_sub}"
        available_files[(dir_ref, char_key)] = rel_path


def _lookup_crop_value(
    crop_map: dict[CropKey, str],
    ref: ChapterRef | None,
    char_key: str,
) -> str | None:
    """Looks up (ref, char_key) first, falling back to (None, char_key) for flat custom dirs."""
    if ref is not None and (ref, char_key) in crop_map:
        return crop_map[(ref, char_key)]
    return crop_map.get((None, char_key))


def scan_handwriting_crops(
    handwriting_dir: str,
    target_ref: ChapterRef | int | None = None,
    *,
    book: str | None = None,
    crops_json_path: str | None = None,
) -> tuple[dict[CropKey, str], dict[CropKey, str]]:
    """Returns ((ChapterRef | None, char_key) -> rel_path, manifest_dates) from handwriting_dir and crops.json."""
    available_files: dict[CropKey, str] = {}
    manifest_dates: dict[CropKey, str] = {}
    if not handwriting_dir or not Path(handwriting_dir).exists():
        return available_files, manifest_dates

    crops_manifest = load_crops_manifest(crops_json_path if crops_json_path is not None else CROPS_JSON)
    resolved_target = resolve_chapter_ref(target_ref, book=book) if target_ref is not None else None
    search_dirs: list[tuple[str, ChapterRef | None]] = []
    if resolved_target is not None:
        ch_dir = resolve_crops_dir(resolved_target, base_dir=handwriting_dir)
        if ch_dir.exists():
            search_dirs.append((str(ch_dir), resolved_target))
        elif any(f.endswith(".jpg") for f in os.listdir(handwriting_dir)):
            search_dirs.append((handwriting_dir, resolved_target))
    else:
        search_dirs = [(root, None) for root, _, _ in os.walk(handwriting_dir)]

    for directory, exp_ref in search_dirs:
        _scan_single_crop_dir(
            directory,
            handwriting_dir,
            available_files,
            manifest_dates,
            crops_manifest=crops_manifest,
            explicit_ref=exp_ref,
        )
    return available_files, manifest_dates


def build_create_page_entry(
    item: dict[str, Any],
    resolved_component_ids: list[str],
    *,
    is_derivative: bool,
) -> dict[str, Any]:
    """Builds a notion-create-pages entry with Option A H1 content."""
    char = clean_character_name(str(item["character"]))
    pinyin = str(item.get("pinyin") or "")
    raw_cat = item.get("category")
    if is_derivative:
        category = raw_cat if raw_cat in DERIVATIVE_CATEGORIES else "Character"
        book_val: str | None = None
    else:
        category = raw_cat or "Vocabulary"
        raw_ch = item.get("chapter")
        raw_book = item.get("book")
        book_val = str(raw_book).strip() if isinstance(raw_book, str) and raw_book.strip() else None
        if book_val is None and isinstance(raw_ch, int):
            book_val = infer_known_book(raw_ch)
    props: dict[str, Any] = {
        "Character": char,
        "Pinyin": pinyin,
        "English": item.get("english", ""),
        "Category": category,
        "Book": book_val,
        "Chapter": None if is_derivative or item.get("chapter") is None else str(item["chapter"]),
        "Stroke Order": item.get("stroke_url", ""),
        "Part of Speech": [] if is_derivative else parse_pos(item.get("part_of_speech")),
        "Components": resolved_component_ids,
        "Timestamp": None if is_derivative or not item.get("timestamp") else item.get("timestamp"),
    }
    clean_props = {
        k: v for k, v in props.items() if v is not None and not (isinstance(v, list) and len(v) == 0) and v != ""
    }
    return {
        "properties": clean_props,
        "content": format_body(char, pinyin, file_upload_id=None),
    }


def _merge_unique_strings(first: list[str], second: list[str]) -> list[str]:
    """Returns a deduplicated list of strings preserving order."""
    return list(dict.fromkeys([*first, *second]))


def _resolve_target_book_for_existing(
    item: dict[str, Any],
    existing_row: dict[str, Any],
    existing_chap: str | None,
) -> tuple[str | None, bool]:
    """Resolves target Book property and whether Book alone requires an update (zero-backfill safe)."""
    existing_book = str(existing_row.get("Book") or "").strip() or None
    item_ref = entry_chapter_ref(item)
    item_book = item_ref.book if item_ref is not None else None
    existing_ch_int = int(existing_chap) if existing_chap and existing_chap.isdigit() else None
    inferred_existing_book = infer_known_book(existing_ch_int) if existing_ch_int is not None else None
    target_book = existing_book or inferred_existing_book or item_book
    if existing_book is not None:
        return target_book, False
    if existing_chap is None:
        return target_book, False
    # Zero-backfill invariant: legacy Ch 1..10 rows missing Book emit 0 updates when already clean.
    if inferred_existing_book is not None and (item_book is None or item_book == inferred_existing_book):
        return target_book, False
    return target_book, bool(target_book)


def build_update_calls_for_existing(
    item: dict[str, Any],
    existing_row: dict[str, Any],
    resolved_component_ids: list[str],
    *,
    has_new_crop: bool,
    already_has_hw: bool = False,
    force_update: bool = False,
) -> list[dict[str, Any]]:
    """Builds synchronous notion-update-page calls for Card Graduation or Expansion."""
    page_id = str(existing_row["page_id"])
    char = clean_character_name(str(item["character"]))
    pinyin = str(item.get("pinyin") or existing_row.get("Pinyin") or "")

    existing_comps = parse_relation_ids(existing_row.get("Components"))
    merged_comps = _merge_unique_strings(existing_comps, resolved_component_ids)

    existing_pos = parse_pos(existing_row.get("Part of Speech"))
    merged_pos = _merge_unique_strings(existing_pos, parse_pos(item.get("part_of_speech")))

    existing_chap_raw = existing_row.get("Chapter")
    existing_chap_str = str(existing_chap_raw).strip() if existing_chap_raw is not None else ""
    existing_chap = existing_chap_str or None
    item_chap = str(item["chapter"]) if item.get("chapter") is not None else None
    target_chap = existing_chap or item_chap
    target_book, needs_book_update = _resolve_target_book_for_existing(item, existing_row, existing_chap)

    existing_ts = existing_row.get("date:Timestamp:start") or existing_row.get("Timestamp") or None
    target_ts = existing_ts or item.get("timestamp") or None

    target_cat = item.get("category", "Vocabulary")
    target_eng = item.get("english", existing_row.get("English", ""))

    props: dict[str, Any] = {
        "Category": target_cat,
        "Chapter": target_chap,
        "Pinyin": pinyin,
        "English": target_eng,
        "Part of Speech": merged_pos,
        "Components": merged_comps,
        "Timestamp": target_ts,
    }
    if target_book is not None:
        props["Book"] = target_book
    if item.get("stroke_url"):
        props["Stroke Order"] = item["stroke_url"]

    needs_prop_update = (
        force_update
        or needs_book_update
        or existing_row.get("Category") != target_cat
        or existing_chap != target_chap
        or (existing_row.get("Pinyin") or "") != pinyin
        or (existing_row.get("English") or "") != target_eng
        or existing_pos != merged_pos
        or existing_comps != merged_comps
        or existing_ts != target_ts
    )
    if not needs_prop_update:
        return []

    calls: list[dict[str, Any]] = [
        {
            "allow_async": False,
            "command": "update_properties",
            "page_id": page_id,
            "properties": props,
        }
    ]
    if not has_new_crop and not already_has_hw:
        calls.append(
            {
                "allow_async": False,
                "command": "replace_content",
                "page_id": page_id,
                "new_str": format_body(char, pinyin, file_upload_id=None),
            }
        )
    return calls


def build_attach_payloads(
    tickets_path: str,
    master_list: list[dict[str, Any]],
    existing_map: dict[str, dict[str, Any]],
    out_path: str | None = None,
) -> list[dict[str, Any]]:
    """Builds synchronous notion-update-page calls (property + Option A body) from a batch tickets JSON."""
    tickets = json.loads(Path(tickets_path).read_text(encoding="utf-8"))
    merged_vocab = group_and_merge_vocabulary(master_list)
    pinyin_by_char = {char: str(entry.get("pinyin") or "") for char, entry in merged_vocab.items()}

    calls: list[dict[str, Any]] = []
    for ticket in tickets:
        char = clean_character_name(str(ticket["char"]))
        file_upload_id = str(ticket["file_upload_id"])
        page_id = ticket.get("page_id") or (existing_map.get(char) or {}).get("page_id")
        if not page_id:
            msg = f"Cannot resolve page_id for '{char}'. Ensure page is in existing_db.json or pass --created-pages."
            raise ValueError(msg)
        pinyin = ticket.get("pinyin") or pinyin_by_char.get(char) or (existing_map.get(char) or {}).get("Pinyin") or ""
        calls.extend(
            [
                {
                    "allow_async": False,
                    "command": "update_properties",
                    "page_id": page_id,
                    "properties": {
                        "Handwriting": [
                            {
                                "type": "file_upload",
                                "file_upload": {"id": file_upload_id},
                            }
                        ]
                    },
                },
                {
                    "allow_async": False,
                    "command": "replace_content",
                    "page_id": page_id,
                    "new_str": format_body(char, str(pinyin), file_upload_id=file_upload_id),
                },
            ]
        )

    target_out = out_path or f"{os.path.splitext(tickets_path)[0]}_mcp_attach.json"
    Path(target_out).write_text(json.dumps(calls, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Generated {len(calls)} synchronous notion-update-page calls ({len(tickets)} cards) at: {target_out}")
    return calls


def _sync_timestamps_and_paths(
    master_list: list[dict[str, Any]],
    available_files: dict[CropKey, str],
    manifest_dates: dict[CropKey, str],
    target_ref: ChapterRef | None,
) -> bool:
    """Updates jpg_path and timestamp in-place for matching (book, chapter) items; returns True if modified."""
    modified = False
    for item in master_list:
        item_ref = entry_chapter_ref(item)
        if item_ref is None or (target_ref is not None and item_ref != target_ref):
            continue
        lookup_char = clean_character_name(str(item["character"]))
        rel_jpg = _lookup_crop_value(available_files, item_ref, lookup_char)
        if rel_jpg is not None and item.get("jpg_path") != rel_jpg:
            item["jpg_path"] = rel_jpg
            modified = True
        manifest_dt = _lookup_crop_value(manifest_dates, item_ref, lookup_char)
        if manifest_dt is not None and not item.get("timestamp"):
            item["timestamp"] = manifest_dt
            modified = True
    return modified


def _collect_tier2_and_tier3_needed(
    syllabus_items: list[dict[str, Any]],
    existing_map: dict[str, dict[str, Any]],
    master_by_char: dict[str, dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Collects missing Tier 2 (Characters) and Tier 3 (Radicals/Components) needed by syllabus_items."""
    tier2_needed: dict[str, dict[str, Any]] = {}
    tier3_needed: dict[str, dict[str, Any]] = {}
    for item in syllabus_items:
        for comp_char in item.get("components") or []:
            if comp_char in existing_map or comp_char not in master_by_char:
                continue
            comp_entry = master_by_char[comp_char]
            if comp_entry.get("category") in ("Radical", "Component"):
                tier3_needed[comp_char] = comp_entry
            else:
                tier2_needed[comp_char] = comp_entry
                for leaf_char in comp_entry.get("components") or []:
                    if leaf_char not in existing_map and leaf_char in master_by_char:
                        tier3_needed[leaf_char] = master_by_char[leaf_char]
    return tier2_needed, tier3_needed


def _resolve_component_page_ids(
    comp_chars: list[str],
    existing_map: dict[str, dict[str, Any]],
) -> tuple[list[str], list[str]]:
    """Resolves component characters to Notion page UUIDs."""
    resolved: list[str] = []
    unresolved: list[str] = []
    for ch in comp_chars:
        pid = (existing_map.get(ch) or {}).get("page_id")
        if pid:
            resolved.append(str(pid))
        else:
            unresolved.append(ch)
    return resolved, unresolved


def _write_reconcile_outputs(
    output_prefix: str,
    new_items_legacy: list[dict[str, Any]],
    update_items_legacy: list[dict[str, Any]],
    tier3_pages: list[dict[str, Any]],
    tier2_pages: list[dict[str, Any]],
    tier1_pages: list[dict[str, Any]],
    update_calls: list[dict[str, Any]],
    handwriting_batches: list[list[dict[str, Any]]],
) -> None:
    """Writes all legacy and MCP JSON payloads to output_prefix_*."""
    if not output_prefix:
        return
    out_dir = Path(output_prefix).parent
    if str(out_dir):
        out_dir.mkdir(parents=True, exist_ok=True)

    payloads: dict[str, Any] = {
        f"{output_prefix}_new.json": new_items_legacy,
        f"{output_prefix}_update.json": update_items_legacy,
        f"{output_prefix}_mcp_create_tier3.json": {
            "parent": {"type": "data_source_id", "data_source_id": DATA_SOURCE_ID},
            "pages": tier3_pages,
        },
        f"{output_prefix}_mcp_create_tier2.json": {
            "parent": {"type": "data_source_id", "data_source_id": DATA_SOURCE_ID},
            "pages": tier2_pages,
        },
        f"{output_prefix}_mcp_create_tier1.json": {
            "parent": {"type": "data_source_id", "data_source_id": DATA_SOURCE_ID},
            "pages": tier1_pages,
        },
        f"{output_prefix}_mcp_update_existing.json": update_calls,
        f"{output_prefix}_handwriting_batches.json": handwriting_batches,
    }
    for path_str, payload in payloads.items():
        Path(path_str).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _filter_active_syllabus(
    master_list: list[dict[str, Any]],
    available_files: dict[CropKey, str],
    target_ref: ChapterRef | None,
    *,
    include_unwritten: bool,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Filters chapter syllabus entries into active items (with crop/timestamp) and deferred unwritten items."""
    all_chapter = [
        it
        for it in master_list
        if (item_ref := entry_chapter_ref(it)) is not None and (target_ref is None or item_ref == target_ref)
    ]
    merged_by_char: dict[str, list[dict[str, Any]]] = {}
    for it in master_list:
        item_ref = entry_chapter_ref(it)
        if item_ref is not None and (target_ref is None or item_ref <= target_ref):
            merged_by_char.setdefault(clean_character_name(str(it["character"])), []).append(it)

    syllabus_items: list[dict[str, Any]] = []
    deferred_unwritten: list[str] = []
    seen_chars: set[str] = set()
    for it in all_chapter:
        lookup_char = clean_character_name(str(it["character"]))
        if lookup_char in seen_chars:
            continue
        seen_chars.add(lookup_char)
        item_ref = entry_chapter_ref(it)
        crop_rel = _lookup_crop_value(available_files, item_ref, lookup_char)
        has_crop = crop_rel is not None
        has_ts = bool(it.get("timestamp"))
        if include_unwritten or has_crop or has_ts:
            candidates = merged_by_char.get(lookup_char, [it])
            merged = merge_duplicate_entries(candidates)
            if crop_rel is not None and not merged.get("jpg_path"):
                merged["jpg_path"] = crop_rel
            syllabus_items.append(merged)
        else:
            deferred_unwritten.append(str(it["character"]))
    return syllabus_items, deferred_unwritten


def _build_tier2_and_tier3_pages(
    tier2_needed: dict[str, dict[str, Any]],
    tier3_needed: dict[str, dict[str, Any]],
    active_syllabus_by_char: dict[str, dict[str, Any]],
    existing_map: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Builds create_page entries for Tier 3 and Tier 2 derivatives."""
    tier3_pages = [build_create_page_entry(entry, [], is_derivative=True) for entry in tier3_needed.values()]
    tier2_pages: list[dict[str, Any]] = []
    for ch_key, entry in tier2_needed.items():
        res_ids, _ = _resolve_component_page_ids(list(entry.get("components") or []), existing_map)
        target_entry = active_syllabus_by_char.get(ch_key, entry)
        tier2_pages.append(
            build_create_page_entry(target_entry, res_ids, is_derivative=(ch_key not in active_syllabus_by_char))
        )
    return tier2_pages, tier3_pages


def _process_syllabus_items(
    syllabus_items: list[dict[str, Any]],
    available_files: dict[CropKey, str],
    existing_map: dict[str, dict[str, Any]],
    tier2_needed: dict[str, dict[str, Any]],
    target_ref: ChapterRef | None,
    *,
    force_reupload_handwriting: bool,
    force_update_existing: bool,
) -> dict[str, Any]:
    """Routes each active syllabus item into tier1 creation, property updates, and crop upload batches."""
    tier1_pages: list[dict[str, Any]] = []
    update_calls: list[dict[str, Any]] = []
    new_items_legacy: list[dict[str, Any]] = []
    update_items_legacy: list[dict[str, Any]] = []
    crops_to_upload: list[dict[str, Any]] = []
    skipped_existing_crops: list[str] = []

    for item in syllabus_items:
        lookup_char = clean_character_name(str(item["character"]))
        crop_rel = _lookup_crop_value(available_files, entry_chapter_ref(item), lookup_char)
        if crop_rel is None and target_ref is not None:
            crop_rel = _lookup_crop_value(available_files, target_ref, lookup_char)
        has_crop = crop_rel is not None
        existing_row = existing_map.get(lookup_char)
        already_has_hw = bool(existing_row and is_handwriting_present(existing_row.get("Handwriting")))
        res_ids, _ = _resolve_component_page_ids(list(item.get("components") or []), existing_map)

        item_summary = dict(item)
        item_summary["character"] = lookup_char
        if crop_rel is not None:
            item_summary["jpg_path"] = resolve_media_path(crop_rel)

        created_in_session = bool(existing_row and existing_row.get("_from_created_pages"))
        has_new_crop = has_crop and (not already_has_hw or force_reupload_handwriting)
        if has_crop and already_has_hw and not force_reupload_handwriting:
            skipped_existing_crops.append(lookup_char)

        if lookup_char in tier2_needed or created_in_session:
            new_items_legacy.append(item_summary)
        elif existing_row:
            item_summary["existing_page_id"] = existing_row["page_id"]
            item_updates = build_update_calls_for_existing(
                item,
                existing_row,
                res_ids,
                has_new_crop=has_new_crop,
                already_has_hw=already_has_hw,
                force_update=force_update_existing,
            )
            if item_updates:
                update_items_legacy.append(item_summary)
                update_calls.extend(item_updates)
        else:
            new_items_legacy.append(item_summary)
            tier1_pages.append(build_create_page_entry(item_summary, res_ids, is_derivative=False))

        if has_new_crop and crop_rel is not None:
            crops_to_upload.append(
                {
                    "char": lookup_char,
                    "pinyin": item.get("pinyin", ""),
                    "page_id": (existing_map.get(lookup_char) or {}).get("page_id"),
                    "filename": f"{lookup_char}.jpg",
                    "file_path": crop_rel,
                }
            )

    return {
        "tier1_pages": tier1_pages,
        "update_calls": update_calls,
        "new_items_legacy": new_items_legacy,
        "update_items_legacy": update_items_legacy,
        "crops_to_upload": crops_to_upload,
        "skipped_existing_crops": skipped_existing_crops,
    }


def reconcile(
    master_list_path: str,
    handwriting_dir: str,
    chapter: int | str | ChapterRef | None = None,
    output_prefix: str = "scratch/upload_payload",
    existing_db_path: str | None = "scratch/existing_db.json",
    created_pages_paths: list[str] | None = None,
    *,
    book: str | None = None,
    crops_json_path: str | None = None,
    sync_master: bool = True,
    include_unwritten: bool = False,
    force_reupload_handwriting: bool = False,
    force_update_existing: bool = False,
) -> dict[str, Any]:
    """Reconciles vocabulary with handwriting crops and emits Notion MCP payloads."""
    master_list: list[dict[str, Any]] = json.loads(Path(master_list_path).read_text(encoding="utf-8"))
    comp_path = Path(master_list_path).parent / "components.json"
    components_list: list[dict[str, Any]] = (
        json.loads(comp_path.read_text(encoding="utf-8")) if comp_path.exists() else []
    )

    target_ref: ChapterRef | None = None
    manifest_path = crops_json_path if crops_json_path is not None else CROPS_JSON
    if chapter is not None:
        known = discover_chapter_refs(
            crops_dir=handwriting_dir,
            vocab_path=master_list_path,
            crops_json_path=manifest_path,
        )
        target_ref = resolve_chapter_ref(chapter, book=book, known_refs=known)

    existing_map = load_existing_db(existing_db_path, created_pages_paths)
    available_files, manifest_dates = scan_handwriting_crops(
        handwriting_dir,
        target_ref,
        crops_json_path=manifest_path,
    )

    if _sync_timestamps_and_paths(master_list, available_files, manifest_dates, target_ref) and sync_master:
        save_vocabulary(master_list, auto_export_anki=True, path=master_list_path)
        print(f"Synchronized timestamps and jpg_paths in {master_list_path} (and auto-updated anki.tsv)")

    master_by_char: dict[str, dict[str, Any]] = {
        clean_character_name(str(it["character"])): it for it in components_list
    }
    master_by_char.update(group_and_merge_vocabulary(master_list))

    syllabus_items, deferred_unwritten = _filter_active_syllabus(
        master_list,
        available_files,
        target_ref,
        include_unwritten=include_unwritten,
    )
    active_syllabus_by_char = {clean_character_name(str(it["character"])): it for it in syllabus_items}
    tier2_needed, tier3_needed = _collect_tier2_and_tier3_needed(syllabus_items, existing_map, master_by_char)
    tier2_pages, tier3_pages = _build_tier2_and_tier3_pages(
        tier2_needed, tier3_needed, active_syllabus_by_char, existing_map
    )

    routed = _process_syllabus_items(
        syllabus_items,
        available_files,
        existing_map,
        tier2_needed,
        target_ref,
        force_reupload_handwriting=force_reupload_handwriting,
        force_update_existing=force_update_existing,
    )
    crops_to_upload = routed["crops_to_upload"]
    handwriting_batches = [crops_to_upload[i : i + BATCH_SIZE] for i in range(0, len(crops_to_upload), BATCH_SIZE)]
    _write_reconcile_outputs(
        output_prefix,
        routed["new_items_legacy"],
        routed["update_items_legacy"],
        tier3_pages,
        tier2_pages,
        routed["tier1_pages"],
        routed["update_calls"],
        handwriting_batches,
    )
    return {
        "tier3_new": len(tier3_pages),
        "tier2_new": len(tier2_pages),
        "tier1_new": len(routed["tier1_pages"]),
        "existing_updates": len(routed["update_items_legacy"]),
        "handwriting_batches": len(handwriting_batches),
        "deferred_unwritten": len(deferred_unwritten),
        "skipped_existing_crops": len(routed["skipped_existing_crops"]),
    }


def main() -> None:
    """CLI entry point for Notion reconciliation and payload generation."""
    parser = argparse.ArgumentParser(description="Deterministic state & MCP payload builder for Notion sync")
    parser.add_argument("--master-list", default=VOCABULARY_JSON, help="Vocabulary JSON (data/vocabulary.json)")
    parser.add_argument("--handwriting-dir", default=CROPS_DIR, help="Handwriting crops directory")
    parser.add_argument("--crops-manifest", default=None, help="Unified crops manifest JSON (default: data/crops.json)")
    parser.add_argument("--book", default=None, help="Target book ID (e.g. '1-2', '2-1')")
    parser.add_argument("--chapter", default=None, help="Target chapter number or '<book>:<chapter>'")
    parser.add_argument("--existing-db", default="scratch/existing_db.json", help="Path to rows JSON")
    parser.add_argument("--created-pages", nargs="*", help="Optional JSON file(s) of newly created pages")
    parser.add_argument("--output-prefix", default="scratch/upload_payload", help="Path prefix to write payloads")
    parser.add_argument(
        "--no-sync-master", action="store_true", help="Do not write synced timestamps to vocabulary.json"
    )
    parser.add_argument("--include-unwritten", action="store_true", help="Seed syllabus items without crops/timestamps")
    parser.add_argument(
        "--force-reupload-handwriting", action="store_true", help="Re-upload existing handwriting crops"
    )
    parser.add_argument(
        "--force-update-existing", action="store_true", help="Emit update_properties for all existing rows"
    )
    parser.add_argument(
        "--build-attach-payloads", metavar="TICKETS_JSON", help="Build attach payloads from tickets JSON"
    )
    parser.add_argument("--attach-out", help="Optional output file path for --build-attach-payloads")

    args = parser.parse_args()
    if args.build_attach_payloads:
        mlist = json.loads(Path(args.master_list).read_text(encoding="utf-8"))
        cp_paths = list(args.created_pages or [])
        for default_cp in ("scratch/created_t3.json", "scratch/created_t2.json", "scratch/created_t1.json"):
            if Path(default_cp).exists() and default_cp not in cp_paths:
                cp_paths.append(default_cp)
        emap = load_existing_db(args.existing_db, cp_paths)
        build_attach_payloads(args.build_attach_payloads, mlist, emap, args.attach_out)
        return

    try:
        reconcile(
            master_list_path=args.master_list,
            handwriting_dir=args.handwriting_dir,
            chapter=args.chapter,
            book=args.book,
            crops_json_path=args.crops_manifest,
            output_prefix=args.output_prefix,
            existing_db_path=args.existing_db,
            created_pages_paths=args.created_pages,
            sync_master=not args.no_sync_master,
            include_unwritten=args.include_unwritten,
            force_reupload_handwriting=args.force_reupload_handwriting,
            force_update_existing=args.force_update_existing,
        )
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
