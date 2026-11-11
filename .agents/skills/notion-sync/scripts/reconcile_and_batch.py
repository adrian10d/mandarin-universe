#!/usr/bin/env python3
"""
reconcile_and_batch.py
Deterministic state & MCP payload builder for Mandarin NTNU Notion Sync (Tracks C & D).

Responsibilities:
1. Reconciles textbook vocabulary (master_list.json) with handwriting crops & manifest.json dates.
2. Optionally syncs learning timestamps & jpg_paths back to data/vocabulary.json (and auto-updates data/anki.tsv).
3. Diffs Chapter N syllabus items and their 1-level building blocks (Tier 2 Characters, Tier 3 Radicals/Components)
   against a live Notion snapshot (scratch/existing_db.json).
4. Emits ready-to-pass Notion MCP payloads with all schema invariants hardcoded:
   - Explicit parent data_source_id ("3e9ce150-ad87-80a9-830f-000b635afc70")
   - Synchronous execution ("allow_async": false) on all notion-update-page calls
   - Option A page body ("# {Character} - {Pinyin}" + optional embedded handwriting image)
   - Relation preservation (merges existing Components without clobbering)
   - 10-item batching for handwriting uploads
"""

import os
import re
import sys
import csv
import json
import argparse
from typing import Dict, List, Any, Optional, Tuple

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "scripts")))
from shared import (  # noqa: E402
    VOCABULARY_JSON,
    COMPONENTS_JSON,
    MY_WRITING_DIR,
    DATA_SOURCE_ID,
    DERIVATIVE_CATEGORIES,
    clean_character_name,
    format_logical_jpg_path,
    resolve_media_path,
    save_vocabulary,
    save_components,
)

BATCH_SIZE = 10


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
            except Exception:
                pass
        return len(cleaned) > 0
    return False


def format_body(char: str, pinyin: str, file_upload_id: Optional[str] = None) -> str:
    """Option A canonical page body: H1 Character - Pinyin, plus optional image block."""
    heading = f"# {char} - {pinyin}" if pinyin else f"# {char}"
    if file_upload_id:
        return f"{heading}\n\n![{char}](file-upload://{file_upload_id})"
    return heading


def parse_pos(pos_raw: Any) -> List[str]:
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
            except Exception:
                pass
        return [p.strip() for p in cleaned.split(",") if p.strip()]
    return []


def format_dashed_uuid(raw_id: str) -> Optional[str]:
    cleaned = raw_id.split("?")[0].rstrip("/").split("/")[-1].replace("-", "").strip().lower()
    if len(cleaned) == 32 and all(c in "0123456789abcdef" for c in cleaned):
        return f"{cleaned[:8]}-{cleaned[8:12]}-{cleaned[12:16]}-{cleaned[16:20]}-{cleaned[20:]}"
    return None


def extract_page_id(row: Dict[str, Any]) -> Optional[str]:
    for key in ("_page_id", "id", "url"):
        val = row.get(key)
        if isinstance(val, str) and val.strip():
            dashed = format_dashed_uuid(val)
            if dashed:
                return dashed
    return None


def parse_relation_ids(rel_raw: Any) -> List[str]:
    if not rel_raw:
        return []
    items = rel_raw
    if isinstance(rel_raw, str):
        try:
            items = json.loads(rel_raw)
        except Exception:
            items = [rel_raw]
    if not isinstance(items, list):
        return []
    out = []
    for it in items:
        dashed = format_dashed_uuid(str(it))
        if dashed and dashed not in out:
            out.append(dashed)
    return out


def load_existing_db(existing_db_path: Optional[str], created_pages_paths: Optional[List[str]] = None) -> Dict[str, Dict[str, Any]]:
    """Returns a map of Character -> row dict (with normalized 'page_id')."""
    existing_map: Dict[str, Dict[str, Any]] = {}
    if existing_db_path and os.path.exists(existing_db_path):
        with open(existing_db_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        rows = data.get("results", data.get("rows", data)) if isinstance(data, dict) else data
        if isinstance(rows, list):
            for r in rows:
                if isinstance(r, dict) and r.get("Character"):
                    char_val = r["Character"].strip()
                    pid = extract_page_id(r)
                    if pid:
                        r_copy = dict(r)
                        r_copy["page_id"] = pid
                        existing_map[char_val] = r_copy

    if created_pages_paths:
        for cp_path in created_pages_paths:
            if not os.path.exists(cp_path):
                continue
            with open(cp_path, "r", encoding="utf-8") as f:
                cp_data = json.load(f)
            # Support either {"pages": [...]} from notion-create-pages output, a list of page objects, or {char: page_id}
            if isinstance(cp_data, dict) and "pages" not in cp_data and "results" not in cp_data:
                for k, v in cp_data.items():
                    if isinstance(v, str):
                        pid = format_dashed_uuid(v)
                        if pid:
                            char_key = k.strip()
                            was_in_db = char_key in existing_map
                            entry = existing_map.setdefault(char_key, {"Character": char_key})
                            entry["page_id"] = pid
                            if not was_in_db:
                                entry["_from_created_pages"] = True
            else:
                pages_list = cp_data.get("pages", cp_data.get("results", cp_data)) if isinstance(cp_data, dict) else cp_data
                if isinstance(pages_list, list):
                    for p in pages_list:
                        if not isinstance(p, dict):
                            continue
                        char_val = (
                            p.get("Character")
                            or p.get("title")
                            or (p.get("properties", {}) or {}).get("Character")
                        )
                        pid = extract_page_id(p)
                        if char_val and pid:
                            char_key = char_val.strip()
                            was_in_db = char_key in existing_map
                            entry = existing_map.setdefault(char_key, {"Character": char_key})
                            entry["page_id"] = pid
                            if not was_in_db:
                                entry["_from_created_pages"] = True

    return existing_map


def scan_handwriting_crops(handwriting_dir: str, chapter: Optional[int] = None) -> Tuple[Dict[str, str], Dict[str, str]]:
    """
    Returns (available_files, manifest_dates):
      - available_files: char -> relative jpg path
      - manifest_dates: char -> YYYY-MM-DD from manifest.json
    """
    available_files: Dict[str, str] = {}
    manifest_dates: Dict[str, str] = {}

    if not handwriting_dir or not os.path.exists(handwriting_dir):
        return available_files, manifest_dates

    search_dirs = []
    if chapter is not None:
        ch_dir = os.path.join(handwriting_dir, f"chapter-{chapter}")
        if os.path.exists(ch_dir):
            search_dirs.append(ch_dir)
    else:
        for root, _, _ in os.walk(handwriting_dir):
            search_dirs.append(root)

    for d in search_dirs:
        manifest_path = os.path.join(d, "manifest.json")
        if os.path.exists(manifest_path):
            try:
                with open(manifest_path, "r", encoding="utf-8") as mf:
                    mdata = json.load(mf)
                for k, v in mdata.items():
                    if isinstance(v, dict) and v.get("date"):
                        manifest_dates[k] = v["date"]
            except Exception:
                pass

        ch_match = re.search(r"chapter-(\d+)$", os.path.basename(d))
        for f in os.listdir(d):
            if f.endswith(".jpg") and not f.startswith("page_") and not f.startswith("test_"):
                char_key = f[:-4]
                if ch_match:
                    rel_path = format_logical_jpg_path(int(ch_match.group(1)), char_key)
                else:
                    rel_sub = os.path.relpath(os.path.join(d, f), handwriting_dir).replace("\\", "/")
                    rel_path = f"class-notes/my-writing/{rel_sub}"
                available_files[char_key] = rel_path

    return available_files, manifest_dates


def sync_master_list_files(master_list: List[Dict[str, Any]], master_json_path: str, master_csv_path: Optional[str] = None) -> None:
    """Deterministically sorts and saves vocabulary (and automatically regenerates anki.tsv)."""
    save_vocabulary(master_list, auto_export_anki=True, path=master_json_path)


def build_create_page_entry(item: Dict[str, Any], resolved_component_ids: List[str], is_derivative: bool) -> Dict[str, Any]:
    char = clean_character_name(item["character"])
    pinyin = item.get("pinyin", "")
    raw_cat = item.get("category")
    if is_derivative:
        # Unlearned building blocks (including future single-char syllabus words needed early as components)
        # must be created as Radical/Component/Character with null Chapter/Timestamp until learned.
        category = raw_cat if raw_cat in DERIVATIVE_CATEGORIES else "Character"
    else:
        category = raw_cat or "Vocabulary"
    props: Dict[str, Any] = {
        "Character": char,
        "Pinyin": pinyin,
        "English": item.get("english", ""),
        "Category": category,
        "Chapter": None if is_derivative or item.get("chapter") is None else str(item["chapter"]),
        "Stroke Order": item.get("stroke_url", ""),
        "Part of Speech": [] if is_derivative else parse_pos(item.get("part_of_speech")),
        "Components": resolved_component_ids,
        "Timestamp": None if is_derivative or not item.get("timestamp") else item.get("timestamp"),
    }
    clean_props = {
        k: v for k, v in props.items()
        if v is not None and not (isinstance(v, list) and len(v) == 0) and v != ""
    }
    return {
        "properties": clean_props,
        "content": format_body(char, pinyin, file_upload_id=None),
    }


def build_update_calls_for_existing(
    item: Dict[str, Any],
    existing_row: Dict[str, Any],
    resolved_component_ids: List[str],
    has_new_crop: bool,
    already_has_hw: bool = False,
    force_update: bool = False,
) -> List[Dict[str, Any]]:
    """
    Builds synchronous notion-update-page call(s) for Card Graduation or Expansion.
    Always sets allow_async=False and preserves existing Components relations.
    Skips redundant property updates if the Notion row already matches all target properties.
    """
    page_id = existing_row["page_id"]
    char = clean_character_name(item["character"])
    pinyin = item.get("pinyin") or existing_row.get("Pinyin") or ""

    # Merge Components without clobbering
    existing_comps = parse_relation_ids(existing_row.get("Components"))
    merged_comps = list(existing_comps)
    for cid in resolved_component_ids:
        if cid not in merged_comps:
            merged_comps.append(cid)

    # Merge Part of Speech
    existing_pos = parse_pos(existing_row.get("Part of Speech"))
    merged_pos = list(existing_pos)
    for p in parse_pos(item.get("part_of_speech")):
        if p not in merged_pos:
            merged_pos.append(p)

    # Keep earliest chapter if expanding an already-learned syllabus card, or set new chapter if graduating
    existing_chap_raw = existing_row.get("Chapter")
    existing_chap = str(existing_chap_raw) if existing_chap_raw is not None and str(existing_chap_raw).strip() != "" else None
    target_chap = existing_chap if existing_chap else (str(item["chapter"]) if item.get("chapter") is not None else None)

    existing_ts = existing_row.get("date:Timestamp:start") or existing_row.get("Timestamp") or None
    target_ts = existing_ts if existing_ts else (item.get("timestamp") or None)

    target_cat = item.get("category", "Vocabulary")
    target_eng = item.get("english", existing_row.get("English", ""))

    props: Dict[str, Any] = {
        "Category": target_cat,
        "Chapter": target_chap,
        "Pinyin": pinyin,
        "English": target_eng,
        "Part of Speech": merged_pos,
        "Components": merged_comps,
        "Timestamp": target_ts,
    }
    if item.get("stroke_url"):
        props["Stroke Order"] = item["stroke_url"]

    needs_prop_update = (
        force_update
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

    calls = [
        {
            "allow_async": False,
            "command": "update_properties",
            "page_id": page_id,
            "properties": props,
        }
    ]

    # If no new handwriting crop is being uploaded in Step 5 AND the card does not already
    # have a handwriting image embedded, run replace_content synchronously so graduated/unwritten
    # cards get Option A heading and trigger Notion's filtered view indexer.
    if not has_new_crop and not already_has_hw:
        calls.append({
            "allow_async": False,
            "command": "replace_content",
            "page_id": page_id,
            "new_str": format_body(char, pinyin, file_upload_id=None),
        })

    return calls


def build_attach_payloads(
    tickets_path: str,
    master_list: List[Dict[str, Any]],
    existing_map: Dict[str, Dict[str, Any]],
    out_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Given a batch tickets JSON file (with char, file_upload_id, and optional page_id/pinyin),
    builds the exact notion-update-page calls (update_properties + replace_content) with allow_async=False.
    """
    with open(tickets_path, "r", encoding="utf-8") as f:
        tickets = json.load(f)

    pinyin_by_char = {clean_character_name(it["character"]): it.get("pinyin", "") for it in master_list if it.get("character")}

    calls: List[Dict[str, Any]] = []
    for t in tickets:
        char = clean_character_name(t["char"])
        file_upload_id = t["file_upload_id"]
        page_id = t.get("page_id") or (existing_map.get(char, {}) or {}).get("page_id")
        if not page_id:
            raise ValueError(f"Cannot resolve page_id for '{char}'. Ensure page is in existing_db.json or pass --created-pages.")
        pinyin = t.get("pinyin") or pinyin_by_char.get(char) or (existing_map.get(char, {}) or {}).get("Pinyin") or ""

        calls.append({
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
        })
        calls.append({
            "allow_async": False,
            "command": "replace_content",
            "page_id": page_id,
            "new_str": format_body(char, pinyin, file_upload_id=file_upload_id),
        })

    if not out_path:
        base = os.path.splitext(tickets_path)[0]
        out_path = f"{base}_mcp_attach.json"

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(calls, f, ensure_ascii=False, indent=2)

    print(f"Generated {len(calls)} synchronous notion-update-page calls ({len(tickets)} cards) at: {out_path}")
    return calls


def reconcile(
    master_list_path: str,
    handwriting_dir: str,
    chapter: Optional[int] = None,
    output_prefix: str = "scratch/upload_payload",
    existing_db_path: Optional[str] = "scratch/existing_db.json",
    created_pages_paths: Optional[List[str]] = None,
    sync_master: bool = True,
    include_unwritten: bool = False,
    force_reupload_handwriting: bool = False,
    force_update_existing: bool = False,
) -> Dict[str, Any]:
    with open(master_list_path, "r", encoding="utf-8") as f:
        master_list: List[Dict[str, Any]] = json.load(f)

    # Load components to resolve building blocks (Tier 2 & 3)
    comp_path = os.path.join(os.path.dirname(master_list_path), "components.json")
    components_list: List[Dict[str, Any]] = []
    if os.path.exists(comp_path):
        with open(comp_path, "r", encoding="utf-8") as f:
            components_list = json.load(f)

    existing_map = load_existing_db(existing_db_path, created_pages_paths)
    available_files, manifest_dates = scan_handwriting_crops(handwriting_dir, chapter)

    # Index components first, then syllabus vocabulary by cleaned character
    master_by_char: Dict[str, Dict[str, Any]] = {}
    for it in components_list:
        c = clean_character_name(it["character"])
        master_by_char[c] = it
    for it in master_list:
        c = clean_character_name(it["character"])
        master_by_char[c] = it

    # 1. Sync timestamps & jpg_paths from manifest/disk into master_list for target chapter
    master_modified = False
    for it in master_list:
        ch = it.get("chapter")
        if ch is None:
            continue
        if chapter is not None and ch != chapter:
            continue
        lookup_char = clean_character_name(it["character"])
        if lookup_char in available_files:
            rel_jpg = available_files[lookup_char]
            if it.get("jpg_path") != rel_jpg:
                it["jpg_path"] = rel_jpg
                master_modified = True
        if lookup_char in manifest_dates and not it.get("timestamp"):
            it["timestamp"] = manifest_dates[lookup_char]
            master_modified = True

    if master_modified and sync_master:
        save_vocabulary(master_list, auto_export_anki=True, path=master_list_path)
        print(f"Synchronized timestamps and jpg_paths in {master_list_path} (and auto-updated anki.tsv)")

    # 2. Collect target syllabus items and their 1-level building blocks (Tier 2 & Tier 3)
    all_chapter_syllabus = [
        it for it in master_list
        if it.get("chapter") is not None and (chapter is None or it.get("chapter") == chapter)
    ]

    syllabus_items: List[Dict[str, Any]] = []
    deferred_unwritten: List[str] = []
    for it in all_chapter_syllabus:
        lookup_char = clean_character_name(it["character"])
        has_crop = lookup_char in available_files
        has_ts = bool(it.get("timestamp"))
        if include_unwritten or has_crop or has_ts:
            syllabus_items.append(it)
        else:
            deferred_unwritten.append(it["character"])

    active_syllabus_by_char: Dict[str, Dict[str, Any]] = {
        clean_character_name(it["character"]): it for it in syllabus_items
    }

    tier2_needed: Dict[str, Dict[str, Any]] = {}
    tier3_needed: Dict[str, Dict[str, Any]] = {}

    for item in syllabus_items:
        for comp_char in item.get("components") or []:
            if comp_char not in existing_map and comp_char in master_by_char:
                comp_entry = master_by_char[comp_char]
                if comp_entry.get("category") in ("Radical", "Component"):
                    tier3_needed[comp_char] = comp_entry
                else:
                    tier2_needed[comp_char] = comp_entry
                    for leaf_char in comp_entry.get("components") or []:
                        if leaf_char not in existing_map and leaf_char in master_by_char:
                            tier3_needed[leaf_char] = master_by_char[leaf_char]

    def resolve_comps(comp_chars: List[str]) -> Tuple[List[str], List[str]]:
        resolved, unresolved = [], []
        for c in comp_chars or []:
            pid = (existing_map.get(c) or {}).get("page_id")
            if pid:
                resolved.append(pid)
            else:
                unresolved.append(c)
        return resolved, unresolved

    tier3_pages = []
    for c, entry in tier3_needed.items():
        tier3_pages.append(build_create_page_entry(entry, [], is_derivative=True))

    tier2_pages = []
    unresolved_tier2_comps = {}
    for c, entry in tier2_needed.items():
        res_ids, unres = resolve_comps(entry.get("components") or [])
        if unres:
            unresolved_tier2_comps[c] = unres
        # If this Tier 2 component is ALSO an active syllabus item in the current run,
        # create it directly with full syllabus properties (is_derivative=False) in Tier 2
        # so Tier 1 compounds can link to its UUID without needing a separate graduation call.
        if c in active_syllabus_by_char:
            tier2_pages.append(build_create_page_entry(active_syllabus_by_char[c], res_ids, is_derivative=False))
        else:
            tier2_pages.append(build_create_page_entry(entry, res_ids, is_derivative=True))

    tier1_pages = []
    update_calls = []
    new_items_legacy = []
    update_items_legacy = []
    missing_handwriting = []
    crops_to_upload = []
    skipped_existing_crops = []
    unresolved_tier1_comps = {}

    for item in syllabus_items:
        orig_char = item["character"]
        lookup_char = clean_character_name(orig_char)
        has_crop = lookup_char in available_files
        existing_row = existing_map.get(lookup_char)
        already_has_hw = bool(existing_row and is_handwriting_present(existing_row.get("Handwriting")))
        if not has_crop and not already_has_hw:
            missing_handwriting.append(orig_char)

        res_ids, unres = resolve_comps(item.get("components") or [])
        if unres:
            unresolved_tier1_comps[lookup_char] = unres

        item_summary = dict(item)
        item_summary["character"] = lookup_char
        if has_crop:
            item_summary["jpg_path"] = resolve_media_path(available_files[lookup_char])

        created_in_session = bool(existing_row and existing_row.get("_from_created_pages"))
        has_new_crop = has_crop and (not already_has_hw or force_reupload_handwriting)

        if has_crop and already_has_hw and not force_reupload_handwriting:
            skipped_existing_crops.append(lookup_char)

        if lookup_char in tier2_needed or created_in_session:
            # Already staged or created in Tier 2 of this session with full syllabus properties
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

        if has_new_crop:
            crops_to_upload.append({
                "char": lookup_char,
                "pinyin": item.get("pinyin", ""),
                "page_id": (existing_map.get(lookup_char) or {}).get("page_id"),
                "filename": f"{lookup_char}.jpg",
                "file_path": available_files[lookup_char],
            })

    # Chunk handwriting uploads into <= 10 item batches
    handwriting_batches = [
        crops_to_upload[i : i + BATCH_SIZE]
        for i in range(0, len(crops_to_upload), BATCH_SIZE)
    ]

    if output_prefix:
        out_dir = os.path.dirname(output_prefix) or "."
        os.makedirs(out_dir, exist_ok=True)

        # Legacy payloads
        with open(f"{output_prefix}_new.json", "w", encoding="utf-8") as f:
            json.dump(new_items_legacy, f, ensure_ascii=False, indent=2)
        with open(f"{output_prefix}_update.json", "w", encoding="utf-8") as f:
            json.dump(update_items_legacy, f, ensure_ascii=False, indent=2)

        # Ready-to-call MCP payloads
        mcp_files = {
            f"{output_prefix}_mcp_create_tier3.json": {"parent": {"type": "data_source_id", "data_source_id": DATA_SOURCE_ID}, "pages": tier3_pages},
            f"{output_prefix}_mcp_create_tier2.json": {"parent": {"type": "data_source_id", "data_source_id": DATA_SOURCE_ID}, "pages": tier2_pages},
            f"{output_prefix}_mcp_create_tier1.json": {"parent": {"type": "data_source_id", "data_source_id": DATA_SOURCE_ID}, "pages": tier1_pages},
            f"{output_prefix}_mcp_update_existing.json": update_calls,
            f"{output_prefix}_handwriting_batches.json": handwriting_batches,
        }
        for path, payload in mcp_files.items():
            with open(path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)

    print(
        f"Reconciled Chapter {chapter if chapter is not None else 'ALL'}: "
        f"Tier3_new={len(tier3_pages)}, Tier2_new={len(tier2_pages)}, "
        f"Tier1_new={len(tier1_pages)}, Existing_updates={len(update_items_legacy)}, "
        f"Handwriting_crops_to_upload={len(crops_to_upload)} ({len(handwriting_batches)} batches of <={BATCH_SIZE})."
    )
    if skipped_existing_crops:
        print(f"Skipped {len(skipped_existing_crops)} crop(s) already attached in Notion (pass --force-reupload-handwriting to re-upload).")
    if deferred_unwritten:
        print(
            f"Deferred {len(deferred_unwritten)} unwritten syllabus item(s) awaiting future handwriting PDFs: {deferred_unwritten} "
            "(pass --include-unwritten to force-seed without crops/timestamps)."
        )
    if missing_handwriting:
        print(f"Active syllabus items without handwriting crop ({len(missing_handwriting)}): {missing_handwriting}")
    if unresolved_tier2_comps or unresolved_tier1_comps:
        print(
            "Note: Some Component relations depend on newly staged Tier 3 / Tier 2 pages. "
            "After creating Tier 3 / Tier 2 pages, re-run with --created-pages to populate their UUIDs."
        )

    return {
        "tier3_new": len(tier3_pages),
        "tier2_new": len(tier2_pages),
        "tier1_new": len(tier1_pages),
        "existing_updates": len(update_items_legacy),
        "handwriting_batches": len(handwriting_batches),
        "deferred_unwritten": len(deferred_unwritten),
        "skipped_existing_crops": len(skipped_existing_crops),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Deterministic state & MCP payload builder for Notion sync")
    parser.add_argument("--master-list", default=VOCABULARY_JSON, help="Vocabulary JSON (data/vocabulary.json)")
    parser.add_argument("--handwriting-dir", default=MY_WRITING_DIR, help="Handwriting crops directory")
    parser.add_argument("--chapter", type=int, help="Target chapter number")
    parser.add_argument("--existing-db", default="scratch/existing_db.json", help="Path to rows JSON from notion-query-data-sources")
    parser.add_argument("--created-pages", nargs="*", help="Optional JSON file(s) of newly created pages to resolve Component UUIDs")
    parser.add_argument("--output-prefix", default="scratch/upload_payload", help="Path prefix to write MCP payload JSONs")
    parser.add_argument("--no-sync-master", action="store_true", help="Do not write synced timestamps back to vocabulary.json")
    parser.add_argument("--include-unwritten", action="store_true", help="Seed syllabus items even if they have no crop and no timestamp yet")
    parser.add_argument("--force-reupload-handwriting", action="store_true", help="Re-upload handwriting crops even if Notion row already has Handwriting attached")
    parser.add_argument("--force-update-existing", action="store_true", help="Emit update_properties calls for existing rows even if properties already match")
    parser.add_argument("--build-attach-payloads", metavar="TICKETS_JSON", help="Build synchronous notion-update-page calls (property + Option A body image) from a batch tickets JSON")
    parser.add_argument("--attach-out", help="Optional output file path for --build-attach-payloads")

    args = parser.parse_args()

    if args.build_attach_payloads:
        with open(args.master_list, "r", encoding="utf-8") as f:
            mlist = json.load(f)
        cp_paths = list(args.created_pages or [])
        for default_cp in ("scratch/created_t3.json", "scratch/created_t2.json", "scratch/created_t1.json"):
            if os.path.exists(default_cp) and default_cp not in cp_paths:
                cp_paths.append(default_cp)
        emap = load_existing_db(args.existing_db, cp_paths)
        build_attach_payloads(args.build_attach_payloads, mlist, emap, args.attach_out)
    else:
        reconcile(
            master_list_path=args.master_list,
            handwriting_dir=args.handwriting_dir,
            chapter=args.chapter,
            output_prefix=args.output_prefix,
            existing_db_path=args.existing_db,
            created_pages_paths=args.created_pages,
            sync_master=not args.no_sync_master,
            include_unwritten=args.include_unwritten,
            force_reupload_handwriting=args.force_reupload_handwriting,
            force_update_existing=args.force_update_existing,
        )
