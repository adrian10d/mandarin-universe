#!/usr/bin/env python3
"""
audit_database.py
Validates database integrity and ensures no broken/expired S3 links exist in Notion.
Detects syllabus cards lacking handwriting pictures, unattached crops on disk,
and enforces derivative hygiene.
"""

import sys
import os
import json
import argparse
import urllib.parse
from typing import List, Dict, Any, Optional

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "scripts")))
from shared import (  # noqa: E402
    MY_WRITING_DIR,
    VOCABULARY_JSON,
    COMPONENTS_JSON,
    SYLLABUS_CATEGORIES,
    DERIVATIVE_CATEGORIES,
    DISK_CROP_ALIASES as CHAR_ALIASES,
)

def is_handwriting_present(hw: Any) -> bool:
    """Robustly checks if a card has a non-empty Handwriting attachment."""
    if not hw:
        return False
    if isinstance(hw, list):
        return len(hw) > 0
    if isinstance(hw, str):
        cleaned = hw.strip()
        if not cleaned or cleaned in ('[]', 'null', 'None', '""'):
            return False
        if cleaned.startswith('[') and cleaned.endswith(']'):
            try:
                parsed = json.loads(cleaned)
                return isinstance(parsed, list) and len(parsed) > 0
            except Exception:
                pass
        return len(cleaned) > 0
    return False

def audit_rows(
    rows_data: List[Dict[str, Any]], 
    handwriting_dir: Optional[str] = None,
    allow_missing_handwriting: bool = False,
    strict_handwriting: bool = False,
    filtered_rows_data: Optional[List[Dict[str, Any]]] = None,
    target_chapter: Optional[str] = None
) -> Dict[str, Any]:
    total = len(rows_data)
    valid_attachments = []
    broken_s3_urls = []
    
    characters = set()
    duplicates = set()
    categories = {}

    derivatives_with_chapter = []
    derivatives_with_timestamp = []
    derivatives_with_handwriting = []
    
    syllabus_missing_chapter = []
    syllabus_hw_missing_timestamp = []
    
    syllabus_cards = []
    syllabus_with_hw = []
    syllabus_missing_hw = []
    syllabus_missing_hw_by_chapter: Dict[str, List[str]] = {}

    # Build valid page ID catalog for relation verification
    valid_page_ids = set()
    id_to_char: Dict[str, str] = {}
    for item in rows_data:
        c_title = item.get("Character", "").strip()
        u = item.get("url", "")
        pid_no_dashes = u.split("?")[0].rstrip("/").split("/")[-1]
        if len(pid_no_dashes) == 32:
            valid_page_ids.add(pid_no_dashes.lower())
            pid_dashed = f"{pid_no_dashes[:8]}-{pid_no_dashes[8:12]}-{pid_no_dashes[12:16]}-{pid_no_dashes[16:20]}-{pid_no_dashes[20:]}".lower()
            valid_page_ids.add(pid_dashed)
            if c_title:
                id_to_char[pid_no_dashes.lower()] = c_title
        elif item.get("id"):
            raw_id = item["id"].replace("-", "").lower()
            valid_page_ids.add(raw_id)
            valid_page_ids.add(item["id"].lower())
            if c_title:
                id_to_char[raw_id] = c_title

    # Load local repository stores for Component graph & metadata parity checks
    local_vocab_by_char: Dict[str, Dict[str, Any]] = {}
    local_comp_by_char: Dict[str, Dict[str, Any]] = {}
    if os.path.exists(VOCABULARY_JSON):
        with open(VOCABULARY_JSON, "r", encoding="utf-8") as f:
            for v in json.load(f):
                local_vocab_by_char[v["character"]] = v
    if os.path.exists(COMPONENTS_JSON):
        with open(COMPONENTS_JSON, "r", encoding="utf-8") as f:
            for c in json.load(f):
                local_comp_by_char[c["character"]] = c

    broken_component_relations = []
    component_relation_drift = []
    derivatives_missing_metadata = []

    for item in rows_data:
        char = item.get("Character", "").strip()
        if not char:
            continue
            
        if char in characters:
            duplicates.add(char)
        characters.add(char)

        # Check relation integrity for Components
        comps_raw = item.get("Components")
        resolved_notion_comps: List[str] = []
        if comps_raw:
            try:
                comps = json.loads(comps_raw) if isinstance(comps_raw, str) else comps_raw
                if isinstance(comps, list):
                    for c in comps:
                        cid = str(c).split("?")[0].rstrip("/").split("/")[-1].replace("-", "").lower()
                        if cid and cid not in valid_page_ids:
                            broken_component_relations.append(f"{char} -> {c}")
                        elif cid in id_to_char:
                            resolved_notion_comps.append(id_to_char[cid])
            except Exception:
                pass

        cat = item.get("Category", "None")
        categories[cat] = categories.get(cat, 0) + 1

        chap = item.get("Chapter")
        chap_str = str(chap) if chap is not None else None
        ts = item.get("date:Timestamp:start") or item.get("Timestamp")
        hw = item.get("Handwriting")
        has_hw = is_handwriting_present(hw)

        is_derivative = cat in DERIVATIVE_CATEGORIES and not chap_str
        is_syllabus = cat in SYLLABUS_CATEGORIES or chap_str is not None

        # Compare Notion Components relation against local data stores
        local_entry = local_vocab_by_char.get(char) if is_syllabus else local_comp_by_char.get(char)
        if local_entry is not None:
            local_comps = list(dict.fromkeys(local_entry.get("components") or []))
            if set(resolved_notion_comps) != set(local_comps):
                component_relation_drift.append(
                    f"{char} ({cat}): notion={resolved_notion_comps} vs local={local_comps}"
                )

        if is_derivative:
            if chap:
                derivatives_with_chapter.append(char)
            if ts:
                derivatives_with_timestamp.append(char)
            if has_hw:
                derivatives_with_handwriting.append(char)
            missing_fields = []
            if not (item.get("Pinyin") or "").strip():
                missing_fields.append("Pinyin")
            if not (item.get("English") or "").strip():
                missing_fields.append("English")
            if not (item.get("Stroke Order") or "").strip():
                missing_fields.append("Stroke Order")
            if missing_fields:
                derivatives_missing_metadata.append(f"{char} ({cat}): missing {', '.join(missing_fields)}")

        if is_syllabus:
            syllabus_cards.append(char)
            if not chap:
                syllabus_missing_chapter.append(char)

            if has_hw:
                syllabus_with_hw.append(char)
                if not ts:
                    syllabus_hw_missing_timestamp.append(char)
            else:
                syllabus_missing_hw.append(char)
                ch_key = chap_str if chap_str else "Unassigned"
                syllabus_missing_hw_by_chapter.setdefault(ch_key, []).append(char)

        if has_hw:
            hw_str = str(hw)
            hw_decoded = urllib.parse.unquote(hw_str)
            if "https://prod-files-secure.s3" in hw_decoded or "amazonaws.com" in hw_decoded:
                broken_s3_urls.append(char)
            else:
                valid_attachments.append(char)

    # Cross-reference against local crops on disk if handwriting_dir exists
    crops_on_disk: Dict[str, str] = {}
    crops_on_disk_unattached: List[str] = []
    syllabus_missing_hw_with_crop_on_disk: List[str] = []
    syllabus_missing_hw_no_crop_on_disk: List[str] = []

    if handwriting_dir and os.path.exists(handwriting_dir):
        for root, _, files in os.walk(handwriting_dir):
            for f in files:
                if f.endswith(".jpg") and not f.startswith("test_") and not f.startswith("page_"):
                    c = f[:-4]
                    crops_on_disk[c] = os.path.join(root, f)

        # Check for crops on disk that are NOT attached in Notion
        for c in crops_on_disk:
            canonical = CHAR_ALIASES.get(c, c)
            if canonical not in valid_attachments:
                crops_on_disk_unattached.append(c)

        for c in syllabus_missing_hw:
            if c in crops_on_disk or any(k for k, v in CHAR_ALIASES.items() if v == c and k in crops_on_disk):
                syllabus_missing_hw_with_crop_on_disk.append(c)
            else:
                syllabus_missing_hw_no_crop_on_disk.append(c)

    # Cross-reference unfiltered block snapshot against filtered view index if provided
    index_desync_missing_from_filtered_view: List[str] = []
    if filtered_rows_data is not None:
        indexed_chars = {
            r.get("Character", "").strip()
            for r in filtered_rows_data
            if isinstance(r, dict) and r.get("Character")
        }
        for item in rows_data:
            char = item.get("Character", "").strip()
            chap = item.get("Chapter")
            chap_str = str(chap) if chap is not None else None
            if not char or not chap_str:
                continue
            if target_chapter and chap_str != str(target_chapter):
                continue
            if char not in indexed_chars:
                index_desync_missing_from_filtered_view.append(char)

    # Core audit failure assertions
    failed_reasons = []
    if index_desync_missing_from_filtered_view:
        failed_reasons.append(
            f"{len(index_desync_missing_from_filtered_view)} syllabus cards have Chapter set on block but are MISSING from Notion filtered view index (run synchronous notion-update-page with allow_async=false): {index_desync_missing_from_filtered_view}"
        )
    if broken_component_relations:
        failed_reasons.append(f"{len(broken_component_relations)} broken/unresolved Component relations: {broken_component_relations}")
    if component_relation_drift:
        failed_reasons.append(f"{len(component_relation_drift)} cards with Notion vs local Component relation drift: {component_relation_drift}")
    if derivatives_missing_metadata:
        failed_reasons.append(f"{len(derivatives_missing_metadata)} derivative cards missing Pinyin/English/Stroke Order in Notion: {derivatives_missing_metadata}")
    if broken_s3_urls:
        failed_reasons.append(f"{len(broken_s3_urls)} cards with broken/expiring raw S3 URLs")
    if duplicates:
        failed_reasons.append(f"{len(duplicates)} duplicate Hanzi titles: {list(duplicates)}")
    if derivatives_with_chapter:
        failed_reasons.append(f"{len(derivatives_with_chapter)} unlearned derivatives with chapter: {derivatives_with_chapter}")
    if derivatives_with_timestamp:
        failed_reasons.append(f"{len(derivatives_with_timestamp)} unlearned derivatives with timestamp: {derivatives_with_timestamp}")
    if derivatives_with_handwriting:
        failed_reasons.append(f"{len(derivatives_with_handwriting)} unlearned derivatives with handwriting: {derivatives_with_handwriting}")
    if syllabus_missing_chapter:
        failed_reasons.append(f"{len(syllabus_missing_chapter)} syllabus cards missing chapter: {syllabus_missing_chapter}")
    if syllabus_hw_missing_timestamp:
        failed_reasons.append(f"{len(syllabus_hw_missing_timestamp)} syllabus cards with handwriting missing timestamp: {syllabus_hw_missing_timestamp}")
    if crops_on_disk_unattached:
        failed_reasons.append(f"{len(crops_on_disk_unattached)} crops on disk NOT attached in Notion: {crops_on_disk_unattached}")
    if syllabus_missing_hw_with_crop_on_disk:
        failed_reasons.append(
            f"{len(syllabus_missing_hw_with_crop_on_disk)} syllabus cards missing handwriting in Notion despite crop existing on disk: {syllabus_missing_hw_with_crop_on_disk}"
        )

    if strict_handwriting and not allow_missing_handwriting and syllabus_missing_hw:
        failed_reasons.append(f"{len(syllabus_missing_hw)} syllabus cards missing handwriting pictures in Notion: {syllabus_missing_hw}")
    elif not handwriting_dir and not allow_missing_handwriting and syllabus_missing_hw:
        failed_reasons.append(f"{len(syllabus_missing_hw)} syllabus cards missing handwriting pictures in Notion: {syllabus_missing_hw}")

    passed = len(failed_reasons) == 0

    report = {
        "total_cards": total,
        "unique_characters": len(characters),
        "duplicates": list(duplicates),
        "valid_internal_attachments": len(valid_attachments),
        "broken_raw_s3_urls": len(broken_s3_urls),
        "broken_cards": broken_s3_urls,
        "categories": categories,
        "syllabus_cards_count": len(syllabus_cards),
        "syllabus_cards_with_handwriting": len(syllabus_with_hw),
        "syllabus_missing_handwriting_count": len(syllabus_missing_hw),
        "syllabus_missing_handwriting": syllabus_missing_hw,
        "syllabus_missing_handwriting_by_chapter": syllabus_missing_hw_by_chapter,
        "derivatives_with_chapter": derivatives_with_chapter,
        "derivatives_with_timestamp": derivatives_with_timestamp,
        "derivatives_with_handwriting": derivatives_with_handwriting,
        "derivatives_missing_metadata": derivatives_missing_metadata,
        "component_relation_drift": component_relation_drift,
        "syllabus_missing_chapter": syllabus_missing_chapter,
        "syllabus_hw_missing_timestamp": syllabus_hw_missing_timestamp,
        "index_desync_missing_from_filtered_view": index_desync_missing_from_filtered_view if filtered_rows_data is not None else None,
        "crops_on_disk_count": len(crops_on_disk) if handwriting_dir else None,
        "crops_on_disk_unattached": crops_on_disk_unattached,
        "syllabus_missing_hw_with_crop_on_disk": syllabus_missing_hw_with_crop_on_disk,
        "syllabus_missing_hw_no_crop_on_disk": syllabus_missing_hw_no_crop_on_disk,
        "failed_reasons": failed_reasons,
        "passed": passed
    }
    return report

def _load_rows_json(path: str) -> List[Dict[str, Any]]:
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        return data.get("results") or data.get("rows") or []
    return []

def main():
    parser = argparse.ArgumentParser(description="Audit Notion Mandarin Vocabulary Database")
    parser.add_argument("rows_json_file", help="Path to unfiltered rows JSON file from notion-query-data-sources")
    parser.add_argument("--handwriting-dir", default=MY_WRITING_DIR, help="Path to local handwriting crops directory (default: class-notes/my-writing)")
    parser.add_argument("--allow-missing-handwriting", action="store_true", help="Do not fail audit if syllabus cards lack handwriting (e.g. unwritten cards)")
    parser.add_argument("--strict-handwriting", action="store_true", help="Fail audit if any syllabus card in Notion lacks handwriting even when no crop exists on disk")
    parser.add_argument("--filtered-view-json", nargs="+", help="One or more JSON files from filtered view queries (e.g. By chapter or Chapter N gallery view) to detect Notion filter index desyncs")
    parser.add_argument("--chapter", help="Target chapter number when --filtered-view-json is for a single chapter view")

    args = parser.parse_args()

    if not os.path.exists(args.rows_json_file):
        print(f"Error: file not found: {args.rows_json_file}")
        sys.exit(1)

    rows = _load_rows_json(args.rows_json_file)

    filtered_rows: Optional[List[Dict[str, Any]]] = None
    if args.filtered_view_json:
        filtered_rows = []
        for fpath in args.filtered_view_json:
            if not os.path.exists(fpath):
                print(f"Error: filtered view JSON file not found: {fpath}")
                sys.exit(1)
            filtered_rows.extend(_load_rows_json(fpath))

    hw_dir = args.handwriting_dir
    if hw_dir and not os.path.exists(hw_dir):
        hw_dir = None

    report = audit_rows(
        rows, 
        handwriting_dir=hw_dir, 
        allow_missing_handwriting=args.allow_missing_handwriting,
        strict_handwriting=args.strict_handwriting,
        filtered_rows_data=filtered_rows,
        target_chapter=args.chapter
    )

    print(json.dumps(report, ensure_ascii=False, indent=2))

    print("\n" + "=" * 60)
    print("MANDARIN DATABASE AUDIT SUMMARY")
    print("=" * 60)
    print(f"Total Cards:                 {report['total_cards']}")
    print(f"Unique Hanzi:                {report['unique_characters']}")
    print(f"Duplicates:                  {len(report['duplicates'])}")
    print(f"Broken S3 URLs:              {report['broken_raw_s3_urls']}")
    print(f"Syllabus Cards:              {report['syllabus_cards_count']}")
    print(f"  - With Handwriting:        {report['syllabus_cards_with_handwriting']}")
    print(f"  - Missing Handwriting:     {report['syllabus_missing_handwriting_count']}")
    if report["syllabus_missing_handwriting_by_chapter"]:
        print("\n  Missing Handwriting by Chapter:")
        for ch, chars in sorted(report["syllabus_missing_handwriting_by_chapter"].items()):
            print(f"    * Chapter {ch} ({len(chars)} items): {', '.join(chars)}")

    if report["crops_on_disk_count"] is not None:
        print(f"\nLocal Crops on Disk:         {report['crops_on_disk_count']}")
        print(f"Unattached Local Crops:      {len(report['crops_on_disk_unattached'])}")
        if report["crops_on_disk_unattached"]:
            print(f"  * Unattached: {', '.join(report['crops_on_disk_unattached'])}")

    print("-" * 60)
    if not report["passed"]:
        print("[AUDIT FAILED] Issues identified:")
        for reason in report["failed_reasons"]:
            print(f"  ❌ {reason}")
        sys.exit(1)
    else:
        print("[AUDIT PASSED] All database integrity checks succeeded.")

if __name__ == "__main__":
    main()
