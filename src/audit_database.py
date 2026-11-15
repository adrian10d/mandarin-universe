"""Validates Notion Mandarin database integrity, S3 links, component relations, and crop coverage."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.parse
from pathlib import Path
from typing import Any

from src.models import BOOK_ID_PATTERN, ChapterRef, validate_book_chapter_bounds
from src.shared import (
    CHAR_ALIASES,
    COMPONENTS_JSON,
    CROPS_DIR,
    DERIVATIVE_CATEGORIES,
    SYLLABUS_CATEGORIES,
    VOCABULARY_JSON,
    discover_chapter_refs,
    entry_chapter_ref,
    group_and_merge_vocabulary,
    infer_known_book,
    parse_chapter_ref_from_path,
    resolve_chapter_ref,
)

UUID_RAW_LEN = 32


def is_handwriting_present(hw: Any) -> bool:
    """Robustly checks if a card has a non-empty Handwriting attachment."""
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


def _build_page_id_catalog(rows_data: list[dict[str, Any]]) -> tuple[set[str], dict[str, str]]:
    """Builds a set of valid page IDs and a map of raw_id -> Character title."""
    valid_page_ids: set[str] = set()
    id_to_char: dict[str, str] = {}
    for item in rows_data:
        c_title = str(item.get("Character") or "").strip()
        url = str(item.get("url") or "")
        pid_no_dashes = url.split("?", maxsplit=1)[0].rstrip("/").split("/")[-1]
        if len(pid_no_dashes) == UUID_RAW_LEN:
            raw_lower = pid_no_dashes.lower()
            valid_page_ids.add(raw_lower)
            pid_dashed = f"{raw_lower[:8]}-{raw_lower[8:12]}-{raw_lower[12:16]}-{raw_lower[16:20]}-{raw_lower[20:]}"
            valid_page_ids.add(pid_dashed)
            if c_title:
                id_to_char[raw_lower] = c_title
        elif item.get("id"):
            raw_id = str(item["id"]).replace("-", "").lower()
            valid_page_ids.add(raw_id)
            valid_page_ids.add(str(item["id"]).lower())
            if c_title:
                id_to_char[raw_id] = c_title
    return valid_page_ids, id_to_char


def _load_local_stores() -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Loads local vocabulary (merged by character) and components stores."""
    local_vocab: dict[str, dict[str, Any]] = {}
    local_comp: dict[str, dict[str, Any]] = {}
    vocab_path = Path(VOCABULARY_JSON)
    if vocab_path.exists():
        raw_vocab = json.loads(vocab_path.read_text(encoding="utf-8"))
        local_vocab = group_and_merge_vocabulary(raw_vocab)
    comp_path = Path(COMPONENTS_JSON)
    if comp_path.exists():
        for comp in json.loads(comp_path.read_text(encoding="utf-8")):
            local_comp[str(comp["character"])] = comp
    return local_vocab, local_comp


def _check_row_components(
    char: str,
    comps_raw: Any,
    valid_page_ids: set[str],
    id_to_char: dict[str, str],
) -> tuple[list[str], list[str]]:
    """Checks Component relation links for a single row; returns (resolved_chars, broken_links)."""
    resolved: list[str] = []
    broken: list[str] = []
    if not comps_raw:
        return resolved, broken
    try:
        comps = json.loads(comps_raw) if isinstance(comps_raw, str) else comps_raw
    except json.JSONDecodeError:
        return resolved, broken
    if not isinstance(comps, list):
        return resolved, broken
    for comp in comps:
        cid = str(comp).split("?")[0].rstrip("/").split("/")[-1].replace("-", "").lower()
        if cid and cid not in valid_page_ids:
            broken.append(f"{char} -> {comp}")
        elif cid in id_to_char:
            resolved.append(id_to_char[cid])
    return resolved, broken


def _check_derivative_hygiene(
    item: dict[str, Any],
    char: str,
    cat: str,
    *,
    has_hw: bool,
    derivatives_with_book: list[str],
    derivatives_with_chapter: list[str],
    derivatives_with_timestamp: list[str],
    derivatives_with_handwriting: list[str],
    derivatives_missing_metadata: list[str],
) -> None:
    """Validates that an unlearned derivative card has no book/chapter/timestamp/handwriting and full metadata."""
    if str(item.get("Book") or "").strip():
        derivatives_with_book.append(char)
    if item.get("Chapter"):
        derivatives_with_chapter.append(char)
    if item.get("date:Timestamp:start") or item.get("Timestamp"):
        derivatives_with_timestamp.append(char)
    if has_hw:
        derivatives_with_handwriting.append(char)
    missing_fields = [
        field for field in ("Pinyin", "English", "Stroke Order") if not str(item.get(field) or "").strip()
    ]
    if missing_fields:
        derivatives_missing_metadata.append(f"{char} ({cat}): missing {', '.join(missing_fields)}")


def _audit_disk_crops(
    handwriting_dir: str | None,
    valid_attachments: list[str],
    syllabus_missing_hw: list[str],
    missing_hw_refs: dict[str, ChapterRef | None] | None = None,
) -> tuple[int | None, list[str], list[str], list[str]]:
    """Cross-references local disk crops against Notion attachments using composite (ChapterRef, char) keys."""
    if not handwriting_dir or not Path(handwriting_dir).exists():
        return None, [], [], []

    crops_on_disk: dict[tuple[ChapterRef | None, str], str] = {}
    for root, _, files in os.walk(handwriting_dir):
        for fname in files:
            if fname.endswith(".jpg") and not fname.startswith(("test_", "page_")):
                full_path = Path(root) / fname
                crop_ref = parse_chapter_ref_from_path(full_path)
                crops_on_disk[(crop_ref, fname[:-4])] = str(full_path)

    valid_set = set(valid_attachments)
    crops_unattached: list[str] = []
    seen_unattached: set[str] = set()
    for _crop_ref, stem in crops_on_disk:
        if CHAR_ALIASES.get(stem, stem) not in valid_set and stem not in seen_unattached:
            crops_unattached.append(stem)
            seen_unattached.add(stem)

    missing_with_disk: list[str] = []
    missing_no_disk: list[str] = []
    refs_map = missing_hw_refs or {}
    for ch in syllabus_missing_hw:
        row_ref = refs_map.get(ch)
        has_crop = any(
            CHAR_ALIASES.get(stem, stem) == ch and (crop_ref is None or row_ref is None or crop_ref == row_ref)
            for crop_ref, stem in crops_on_disk
        )
        if has_crop:
            missing_with_disk.append(ch)
        else:
            missing_no_disk.append(ch)
    return len(crops_on_disk), crops_unattached, missing_with_disk, missing_no_disk


def _extract_row_book_and_chapter(item: dict[str, Any]) -> tuple[str | None, int | None, str | None]:
    """Parses Notion row Book and Chapter properties into normalized (book, chapter_int, chapter_str)."""
    book_raw = str(item.get("Book") or "").strip()
    chap_raw = item.get("Chapter")
    chap_str = str(chap_raw).strip() if chap_raw is not None and str(chap_raw).strip() else None
    chap_int = int(chap_str) if chap_str and chap_str.isdigit() else None
    return (book_raw or None), chap_int, chap_str


def _row_matches_target_ref(
    item: dict[str, Any],
    target_ref: ChapterRef,
    local_vocab: dict[str, dict[str, Any]],
) -> bool:
    """Checks whether a Notion row belongs to target_ref without false legacy cross-book matches."""
    char = str(item.get("Character") or "").strip()
    book_val, chap_int, _ = _extract_row_book_and_chapter(item)
    if chap_int is None:
        return False
    if book_val is not None:
        return book_val == target_ref.book and chap_int == target_ref.chapter
    if infer_known_book(chap_int) != target_ref.book or chap_int != target_ref.chapter:
        return False
    local_entry = local_vocab.get(char)
    expected_ref = entry_chapter_ref(local_entry) if local_entry is not None else None
    return expected_ref is None or expected_ref == target_ref


def _check_filtered_view_desync(
    rows_data: list[dict[str, Any]],
    filtered_rows_data: list[dict[str, Any]] | None,
    target_ref: ChapterRef | None,
    local_vocab: dict[str, dict[str, Any]],
) -> list[str] | None:
    """Checks for syllabus cards with Chapter set that are missing from Notion's filtered view index."""
    if filtered_rows_data is None:
        return None
    indexed_chars = {str(r.get("Character") or "").strip() for r in filtered_rows_data if r.get("Character")}
    missing: list[str] = []
    for item in rows_data:
        char = str(item.get("Character") or "").strip()
        chap = item.get("Chapter")
        chap_str = str(chap) if chap is not None else None
        if not char or not chap_str:
            continue
        if target_ref is not None and not _row_matches_target_ref(item, target_ref, local_vocab):
            continue
        if char not in indexed_chars:
            missing.append(char)
    return missing


def _compile_failed_reasons(
    state: dict[str, Any],
    *,
    handwriting_dir: str | None,
    allow_missing_handwriting: bool,
    strict_handwriting: bool,
) -> list[str]:
    """Builds the list of human-readable failure reasons from collected audit state."""
    desync = state["index_desync"]
    broken_rel = state["broken_component_relations"]
    drift = state["component_relation_drift"]
    missing_meta = state["derivatives_missing_metadata"]
    deriv_book = state["derivatives_with_book"]
    deriv_chap = state["derivatives_with_chapter"]
    deriv_ts = state["derivatives_with_timestamp"]
    deriv_hw = state["derivatives_with_handwriting"]
    syl_no_book = state["syllabus_missing_book"]
    book_mismatch = state["book_mismatch"]
    syl_no_chap = state["syllabus_missing_chapter"]
    syl_no_ts = state["syllabus_hw_missing_timestamp"]
    unattached = state["crops_on_disk_unattached"]
    missing_with_crop = state["syllabus_missing_hw_with_crop_on_disk"]
    checks: list[tuple[Any, str]] = [
        (
            desync,
            (
                f"{len(desync or [])} syllabus cards have Chapter set on block but are MISSING from Notion "
                f"filtered view index (run synchronous notion-update-page with allow_async=false): {desync}"
            ),
        ),
        (broken_rel, f"{len(broken_rel)} broken/unresolved Component relations: {broken_rel}"),
        (drift, f"{len(drift)} cards with Notion vs local Component relation drift: {drift}"),
        (
            missing_meta,
            f"{len(missing_meta)} derivative cards missing Pinyin/English/Stroke Order in Notion: {missing_meta}",
        ),
        (state["broken_s3_urls"], f"{len(state['broken_s3_urls'])} cards with broken/expiring raw S3 URLs"),
        (state["duplicates"], f"{len(state['duplicates'])} duplicate Hanzi titles: {state['duplicates']}"),
        (deriv_book, f"{len(deriv_book)} unlearned derivatives with Book: {deriv_book}"),
        (deriv_chap, f"{len(deriv_chap)} unlearned derivatives with chapter: {deriv_chap}"),
        (deriv_ts, f"{len(deriv_ts)} unlearned derivatives with timestamp: {deriv_ts}"),
        (deriv_hw, f"{len(deriv_hw)} unlearned derivatives with handwriting: {deriv_hw}"),
        (syl_no_book, f"{len(syl_no_book)} syllabus cards missing Book: {syl_no_book}"),
        (book_mismatch, f"{len(book_mismatch)} syllabus cards with invalid/mismatched Book: {book_mismatch}"),
        (syl_no_chap, f"{len(syl_no_chap)} syllabus cards missing chapter: {syl_no_chap}"),
        (syl_no_ts, f"{len(syl_no_ts)} syllabus cards with handwriting missing timestamp: {syl_no_ts}"),
        (unattached, f"{len(unattached)} crops on disk NOT attached in Notion: {unattached}"),
        (
            missing_with_crop,
            (
                f"{len(missing_with_crop)} syllabus cards missing handwriting in Notion despite crop "
                f"existing on disk: {missing_with_crop}"
            ),
        ),
    ]
    reasons = [msg for val, msg in checks if val]
    missing_hw = state["syllabus_missing_hw"]
    if (strict_handwriting or not handwriting_dir) and not allow_missing_handwriting and missing_hw:
        reasons.append(f"{len(missing_hw)} syllabus cards missing handwriting pictures in Notion: {missing_hw}")
    return reasons


def _validate_syllabus_book(
    char: str,
    book_val: str | None,
    chap_int: int | None,
    expected_ref: ChapterRef | None,
    state: dict[str, Any],
) -> ChapterRef | None:
    """Validates Book property on a syllabus row with un-backfilled Ch 1..10 tolerance."""
    if book_val is None:
        is_exempt_unbackfilled = (
            expected_ref is not None
            and chap_int is not None
            and chap_int == expected_ref.chapter
            and infer_known_book(chap_int) == expected_ref.book
        )
        if not is_exempt_unbackfilled:
            state["syllabus_missing_book"].append(char)
        return expected_ref

    if not re.fullmatch(BOOK_ID_PATTERN, book_val):
        state["book_mismatch"].append(f"{char}: invalid Book={book_val!r}")
        return expected_ref

    if chap_int is not None:
        try:
            validate_book_chapter_bounds(book_val, chap_int)
        except ValueError as exc:
            state["book_mismatch"].append(f"{char}: {exc}")
            return expected_ref

    if expected_ref is not None and book_val != expected_ref.book:
        state["book_mismatch"].append(f"{char}: notion Book={book_val!r} vs local={expected_ref.book!r}")
    if chap_int is not None:
        return ChapterRef(book=book_val, chapter=chap_int)
    return expected_ref


def _audit_syllabus_row(
    char: str,
    book_val: str | None,
    chap_int: int | None,
    chap_str: str | None,
    ts: Any,
    expected_ref: ChapterRef | None,
    *,
    has_hw: bool,
    state: dict[str, Any],
) -> None:
    """Checks syllabus-specific invariants for a single Notion row."""
    state["syllabus_cards"].append(char)
    if not chap_str:
        state["syllabus_missing_chapter"].append(char)
    row_ref = _validate_syllabus_book(char, book_val, chap_int, expected_ref, state)
    if has_hw:
        state["syllabus_with_hw"].append(char)
        if not ts:
            state["syllabus_hw_missing_timestamp"].append(char)
    else:
        state["syllabus_missing_hw"].append(char)
        state["missing_hw_refs"][char] = row_ref
        if row_ref is not None:
            ch_key = row_ref.status_key
        elif chap_str:
            inferred = infer_known_book(chap_int) if chap_int is not None else None
            ch_key = f"{inferred}:chapter_{chap_str}" if inferred else chap_str
        else:
            ch_key = "Unassigned"
        state["syllabus_missing_hw_by_chapter"].setdefault(ch_key, []).append(char)


def _record_handwriting_attachment(char: str, hw: Any, state: dict[str, Any]) -> None:
    """Categorizes an attached handwriting value as valid or broken S3 URL."""
    hw_decoded = urllib.parse.unquote(str(hw))
    if "https://prod-files-secure.s3" in hw_decoded or "amazonaws.com" in hw_decoded:
        state["broken_s3_urls"].append(char)
    else:
        state["valid_attachments"].append(char)


def _audit_single_row(
    item: dict[str, Any],
    state: dict[str, Any],
    valid_page_ids: set[str],
    id_to_char: dict[str, str],
    local_vocab: dict[str, dict[str, Any]],
    local_comp: dict[str, dict[str, Any]],
) -> None:
    """Audits a single Notion row and mutates accumulators in state."""
    char = str(item.get("Character") or "").strip()
    if not char:
        return
    if char in state["characters"]:
        state["duplicates_set"].add(char)
    state["characters"].add(char)

    resolved_comps, broken_comps = _check_row_components(char, item.get("Components"), valid_page_ids, id_to_char)
    state["broken_component_relations"].extend(broken_comps)

    cat = str(item.get("Category") or "None")
    state["categories"][cat] = state["categories"].get(cat, 0) + 1

    book_val, chap_int, chap_str = _extract_row_book_and_chapter(item)
    ts = item.get("date:Timestamp:start") or item.get("Timestamp")
    hw = item.get("Handwriting")
    has_hw = is_handwriting_present(hw)

    is_derivative = cat in DERIVATIVE_CATEGORIES and not chap_str
    is_syllabus = cat in SYLLABUS_CATEGORIES or chap_str is not None

    local_entry = local_vocab.get(char) if is_syllabus else local_comp.get(char)
    expected_ref = entry_chapter_ref(local_entry) if (is_syllabus and local_entry is not None) else None
    if local_entry is not None:
        local_comps = list(dict.fromkeys(local_entry.get("components") or []))
        if set(resolved_comps) != set(local_comps):
            state["component_relation_drift"].append(f"{char} ({cat}): notion={resolved_comps} vs local={local_comps}")

    if is_derivative:
        _check_derivative_hygiene(
            item,
            char,
            cat,
            has_hw=has_hw,
            derivatives_with_book=state["derivatives_with_book"],
            derivatives_with_chapter=state["derivatives_with_chapter"],
            derivatives_with_timestamp=state["derivatives_with_timestamp"],
            derivatives_with_handwriting=state["derivatives_with_handwriting"],
            derivatives_missing_metadata=state["derivatives_missing_metadata"],
        )

    if is_syllabus:
        _audit_syllabus_row(
            char,
            book_val,
            chap_int,
            chap_str,
            ts,
            expected_ref,
            has_hw=has_hw,
            state=state,
        )

    if has_hw:
        _record_handwriting_attachment(char, hw, state)


def _resolve_audit_target_ref(
    target_chapter: int | str | ChapterRef | None,
    target_book: str | None,
    rows_data: list[dict[str, Any]],
) -> ChapterRef | None:
    """Resolves optional audit target chapter and book into a canonical ChapterRef."""
    if target_chapter is None:
        if target_book is not None:
            raise ValueError("--book requires --chapter")
        return None
    if isinstance(target_chapter, ChapterRef):
        if target_book is not None and target_chapter.book != target_book:
            raise ValueError(f"Book mismatch: {target_chapter.book} vs {target_book}")
        return target_chapter

    known_refs: set[ChapterRef] = set(discover_chapter_refs())
    for row in rows_data:
        book_val, chap_int, _ = _extract_row_book_and_chapter(row)
        if chap_int is None:
            continue
        eff_book = book_val or infer_known_book(chap_int)
        if eff_book:
            known_refs.add(ChapterRef(book=eff_book, chapter=chap_int))
    return resolve_chapter_ref(target_chapter, target_book, known_refs=known_refs)


def audit_rows(
    rows_data: list[dict[str, Any]],
    handwriting_dir: str | None = None,
    *,
    allow_missing_handwriting: bool = False,
    strict_handwriting: bool = False,
    filtered_rows_data: list[dict[str, Any]] | None = None,
    target_chapter: int | str | ChapterRef | None = None,
    target_book: str | None = None,
) -> dict[str, Any]:
    """Audits Notion database rows against schema, local stores, and disk handwriting crops."""
    valid_page_ids, id_to_char = _build_page_id_catalog(rows_data)
    local_vocab, local_comp = _load_local_stores()
    target_ref = _resolve_audit_target_ref(target_chapter, target_book, rows_data)

    state: dict[str, Any] = {
        "valid_attachments": [],
        "broken_s3_urls": [],
        "characters": set(),
        "duplicates_set": set(),
        "categories": {},
        "derivatives_with_book": [],
        "derivatives_with_chapter": [],
        "derivatives_with_timestamp": [],
        "derivatives_with_handwriting": [],
        "derivatives_missing_metadata": [],
        "syllabus_missing_book": [],
        "book_mismatch": [],
        "syllabus_missing_chapter": [],
        "syllabus_hw_missing_timestamp": [],
        "syllabus_cards": [],
        "syllabus_with_hw": [],
        "syllabus_missing_hw": [],
        "missing_hw_refs": {},
        "syllabus_missing_hw_by_chapter": {},
        "broken_component_relations": [],
        "component_relation_drift": [],
    }

    for item in rows_data:
        _audit_single_row(item, state, valid_page_ids, id_to_char, local_vocab, local_comp)

    state["duplicates"] = list(state["duplicates_set"])
    crops_count, crops_unattached, missing_with_disk, missing_no_disk = _audit_disk_crops(
        handwriting_dir,
        state["valid_attachments"],
        state["syllabus_missing_hw"],
        state["missing_hw_refs"],
    )
    state["crops_on_disk_unattached"] = crops_unattached
    state["syllabus_missing_hw_with_crop_on_disk"] = missing_with_disk
    state["index_desync"] = _check_filtered_view_desync(rows_data, filtered_rows_data, target_ref, local_vocab)

    failed_reasons = _compile_failed_reasons(
        state,
        handwriting_dir=handwriting_dir,
        allow_missing_handwriting=allow_missing_handwriting,
        strict_handwriting=strict_handwriting,
    )

    return {
        "total_cards": len(rows_data),
        "unique_characters": len(state["characters"]),
        "duplicates": state["duplicates"],
        "valid_internal_attachments": len(state["valid_attachments"]),
        "broken_raw_s3_urls": len(state["broken_s3_urls"]),
        "broken_cards": state["broken_s3_urls"],
        "categories": state["categories"],
        "syllabus_cards_count": len(state["syllabus_cards"]),
        "syllabus_cards_with_handwriting": len(state["syllabus_with_hw"]),
        "syllabus_missing_handwriting_count": len(state["syllabus_missing_hw"]),
        "syllabus_missing_handwriting": state["syllabus_missing_hw"],
        "syllabus_missing_handwriting_by_chapter": state["syllabus_missing_hw_by_chapter"],
        "derivatives_with_book": state["derivatives_with_book"],
        "derivatives_with_chapter": state["derivatives_with_chapter"],
        "derivatives_with_timestamp": state["derivatives_with_timestamp"],
        "derivatives_with_handwriting": state["derivatives_with_handwriting"],
        "derivatives_missing_metadata": state["derivatives_missing_metadata"],
        "component_relation_drift": state["component_relation_drift"],
        "syllabus_missing_book": state["syllabus_missing_book"],
        "book_mismatch": state["book_mismatch"],
        "syllabus_missing_chapter": state["syllabus_missing_chapter"],
        "syllabus_hw_missing_timestamp": state["syllabus_hw_missing_timestamp"],
        "index_desync_missing_from_filtered_view": state["index_desync"],
        "crops_on_disk_count": crops_count,
        "crops_on_disk_unattached": crops_unattached,
        "syllabus_missing_hw_with_crop_on_disk": missing_with_disk,
        "syllabus_missing_hw_no_crop_on_disk": missing_no_disk,
        "failed_reasons": failed_reasons,
        "passed": len(failed_reasons) == 0,
    }


def _load_rows_json(path: str) -> list[dict[str, Any]]:
    """Loads a Notion query JSON file as a list of row dicts."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        return list(data.get("results") or data.get("rows") or [])
    return []


def _print_audit_summary(report: dict[str, Any]) -> None:
    """Prints the formatted audit report and exits with code 1 if audit failed."""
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
            print(f"    * {ch} ({len(chars)} items): {', '.join(chars)}")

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
    print("[AUDIT PASSED] All database integrity checks succeeded.")


def main() -> None:
    """CLI entry point for Notion database integrity auditing."""
    parser = argparse.ArgumentParser(description="Audit Notion Mandarin Vocabulary Database")
    parser.add_argument("rows_json_file", help="Path to unfiltered rows JSON file from notion-query-data-sources")
    parser.add_argument("--handwriting-dir", default=CROPS_DIR, help="Path to local handwriting crops directory")
    parser.add_argument(
        "--allow-missing-handwriting", action="store_true", help="Do not fail if cards lack handwriting"
    )
    parser.add_argument("--strict-handwriting", action="store_true", help="Fail if any syllabus card lacks handwriting")
    parser.add_argument("--filtered-view-json", nargs="+", help="One or more JSON files from filtered view queries")
    parser.add_argument("--book", help="Book identifier (e.g. 1-2 or 2-1) when scoping --chapter")
    parser.add_argument(
        "--chapter",
        help="Target chapter number or <book>:<ch> when --filtered-view-json is for a single chapter",
    )

    args = parser.parse_args()
    if not Path(args.rows_json_file).exists():
        print(f"Error: file not found: {args.rows_json_file}")
        sys.exit(1)

    rows = _load_rows_json(args.rows_json_file)
    filtered_rows: list[dict[str, Any]] | None = None
    if args.filtered_view_json:
        filtered_rows = []
        for fpath in args.filtered_view_json:
            if not Path(fpath).exists():
                print(f"Error: filtered view JSON file not found: {fpath}")
                sys.exit(1)
            filtered_rows.extend(_load_rows_json(fpath))

    hw_dir = args.handwriting_dir if args.handwriting_dir and Path(args.handwriting_dir).exists() else None
    try:
        report = audit_rows(
            rows,
            handwriting_dir=hw_dir,
            allow_missing_handwriting=args.allow_missing_handwriting,
            strict_handwriting=args.strict_handwriting,
            filtered_rows_data=filtered_rows,
            target_chapter=args.chapter,
            target_book=args.book,
        )
    except ValueError as exc:
        parser.error(str(exc))
    _print_audit_summary(report)


if __name__ == "__main__":
    main()
