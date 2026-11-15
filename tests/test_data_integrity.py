"""Validates Pydantic v2 data contracts, byte-for-byte JSON canonicalization, and knowledge graph closure."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import TypeAdapter, ValidationError

from src.models import (
    ChapterRef,
    ComponentEntry,
    DictionaryEntry,
    IngestionStatusReport,
    ManifestEntry,
    VocabEntry,
)
from src.shared import (
    COMPONENTS_JSON,
    CROPS_DIR,
    CROPS_JSON,
    DICTIONARY_JSONL,
    STATUS_JSON_PATH,
    SYLLABUS_CATEGORIES,
    VOCABULARY_JSON,
)

ATOMIC_BASE_CHARS = {
    "一",
    "二",
    "三",
    "四",
    "五",
    "六",
    "七",
    "八",
    "九",
    "十",
    "兩",
    "百",
    "千",
    "人",
    "大",
    "小",
    "不",
    "我",
    "也",
    "幾",
    "山",
    "又",
}
IDC_CHARS = set("⿰⿱⿲⿳⿴⿵⿶⿷⿸⿹⿺⿻？")


def _load_stores() -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, dict[str, Any]]]:
    vocab: list[dict[str, Any]] = json.loads(Path(VOCABULARY_JSON).read_text(encoding="utf-8"))
    comps: list[dict[str, Any]] = json.loads(Path(COMPONENTS_JSON).read_text(encoding="utf-8"))
    dict_map: dict[str, dict[str, Any]] = {}
    for line in Path(DICTIONARY_JSONL).read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped:
            entry = json.loads(stripped)
            dict_map[entry["character"]] = entry
    return vocab, comps, dict_map


def _dict_subparts(dict_map: dict[str, dict[str, Any]], ch: str) -> list[str]:
    decomp = str(dict_map.get(ch, {}).get("decomposition") or "")
    return [p for p in decomp if p not in IDC_CHARS and p != ch]


def test_vocabulary_schema_and_byte_identity_roundtrip() -> None:
    vocab_path = Path(VOCABULARY_JSON)
    assert vocab_path.exists(), f"Missing {VOCABULARY_JSON}"
    disk_text = vocab_path.read_text(encoding="utf-8")
    raw_items: list[dict[str, Any]] = json.loads(disk_text)
    assert isinstance(raw_items, list)

    adapter = TypeAdapter(list[VocabEntry])
    validated = adapter.validate_python(raw_items)
    assert len(validated) == len(raw_items)

    expected_keys = [
        "character",
        "pinyin",
        "english",
        "book",
        "chapter",
        "category",
        "part_of_speech",
        "stroke_url",
        "timestamp",
        "jpg_path",
        "components",
    ]
    for item_dict, model_item in zip(raw_items, validated, strict=True):
        assert list(item_dict.keys()) == expected_keys
        assert model_item.category in SYLLABUS_CATEGORIES
        assert isinstance(model_item.book, str)
        assert isinstance(model_item.chapter, int)

    dumped_text = json.dumps([m.model_dump() for m in validated], ensure_ascii=False, indent=2)
    assert dumped_text.strip() == disk_text.strip()


def test_components_schema_and_byte_identity_roundtrip() -> None:
    comp_path = Path(COMPONENTS_JSON)
    assert comp_path.exists(), f"Missing {COMPONENTS_JSON}"
    disk_text = comp_path.read_text(encoding="utf-8")
    raw_items: list[dict[str, Any]] = json.loads(disk_text)
    assert isinstance(raw_items, list)

    adapter = TypeAdapter(list[ComponentEntry])
    validated = adapter.validate_python(raw_items)
    assert len(validated) == len(raw_items)

    expected_keys = ["character", "category", "pinyin", "english", "stroke_url", "components"]
    valid_cats = {"Radical", "Component", "Character"}
    for item_dict, model_item in zip(raw_items, validated, strict=True):
        assert list(item_dict.keys()) == expected_keys
        assert model_item.category in valid_cats
        assert isinstance(model_item.components, list)

    dumped_text = json.dumps([m.model_dump() for m in validated], ensure_ascii=False, indent=2)
    assert dumped_text.strip() == disk_text.strip()


def test_dictionary_jsonl_integrity() -> None:
    dict_path = Path(DICTIONARY_JSONL)
    assert dict_path.exists(), f"Missing {DICTIONARY_JSONL}"
    adapter = TypeAdapter(DictionaryEntry)
    count = 0
    for line in dict_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped:
            entry = adapter.validate_json(stripped)
            assert entry.character
            count += 1
    assert count > 9000, "Dictionary should contain > 9,000 reference characters"


def test_status_and_manifests_pydantic_integrity() -> None:
    status_path = Path(STATUS_JSON_PATH)
    assert status_path.exists()
    report = IngestionStatusReport.model_validate_json(status_path.read_text(encoding="utf-8"))
    assert report.version == "2.0.0"
    assert report.summary.total_chapters_tracked >= 9
    assert len(report.summary.notion_synced_chapters) >= 9
    assert all(isinstance(ref, ChapterRef) for ref in report.summary.notion_synced_chapters)

    manifest_adapter = TypeAdapter(dict[str, dict[str, ManifestEntry]])
    sample_manifest = manifest_adapter.validate_python(
        {"1-1:1": {"好": {"source_pdf": "Note.pdf", "date": "2026-09-09", "page": 1, "row": 1}}}
    )
    assert sample_manifest["1-1:1"]["好"].source_pdf == "Note.pdf"

    crops_json_path = Path(CROPS_JSON)
    assert crops_json_path.is_file(), "Missing unified data/crops.json"
    unified_manifest = manifest_adapter.validate_json(crops_json_path.read_text(encoding="utf-8"))
    assert len(unified_manifest) >= 5
    for key, entries in unified_manifest.items():
        assert ChapterRef.parse(key).key == key
        assert len(entries) >= 1

    crops_dir = Path(CROPS_DIR)
    if crops_dir.exists():
        assert list(crops_dir.rglob("manifest.json")) == []


def test_pydantic_strict_rejection_of_extra_fields_and_wrong_types() -> None:
    with pytest.raises(ValidationError):
        VocabEntry.model_validate(
            {
                "character": "好",
                "pinyin": "hǎo",
                "english": "good",
                "book": "1-1",
                "chapter": 1,
                "category": "Vocabulary",
                "unexpected_extra": "boom",
            }
        )
    with pytest.raises(ValidationError):
        VocabEntry.model_validate(
            {
                "character": "好",
                "pinyin": "hǎo",
                "english": "good",
                "book": "1-1",
                "chapter": "1",
                "category": "Vocabulary",
            }
        )
    with pytest.raises(ValidationError):
        VocabEntry.model_validate(
            {
                "character": "好",
                "pinyin": "hǎo",
                "english": "good",
                "chapter": 1,
                "category": "Vocabulary",
            }
        )
    with pytest.raises(ValidationError):
        VocabEntry.model_validate(
            {
                "character": "好",
                "pinyin": "hǎo",
                "english": "good",
                "book": "1-1",
                "chapter": 6,
                "category": "Vocabulary",
            }
        )
    with pytest.raises(ValidationError):
        VocabEntry.model_validate(
            {
                "character": "新",
                "pinyin": "xīn",
                "english": "new",
                "book": "1-2",
                "chapter": 1,
                "category": "Vocabulary",
            }
        )
    future_entry = VocabEntry.model_validate(
        {
            "character": "新",
            "pinyin": "xīn",
            "english": "new",
            "book": "2-1",
            "chapter": 1,
            "category": "Vocabulary",
        }
    )
    assert future_entry.book == "2-1"
    with pytest.raises(ValidationError):
        ComponentEntry.model_validate(
            {
                "character": "女",
                "pinyin": "nǚ",
                "english": "woman",
                "category": "Vocabulary",
            }
        )


def _find_unpromoted_tier2_chars(
    vocab: list[dict[str, Any]],
    comp_by_char: dict[str, dict[str, Any]],
    radicals: set[str],
    dict_map: dict[str, dict[str, Any]],
) -> list[str]:
    issues: list[str] = []
    seen: set[str] = set()
    for v in vocab:
        word = str(v["character"])
        hanzi = [c for c in word if "\u4e00" <= c <= "\u9fff"]
        if len(hanzi) < 2:
            continue
        for ch in hanzi:
            if ch in seen or ch in radicals or ch in ATOMIC_BASE_CHARS or ch not in comp_by_char:
                continue
            c_entry = comp_by_char[ch]
            subparts = _dict_subparts(dict_map, ch)
            if len(subparts) >= 2 and (c_entry["category"] != "Character" or not c_entry.get("components")):
                seen.add(ch)
                decomp = dict_map.get(ch, {}).get("decomposition", "")
                issues.append(
                    f"{ch} (in '{word}', Ch.{v['chapter']}): category='{c_entry['category']}', "
                    f"components={c_entry.get('components')}, dict='{decomp}'"
                )
    return issues


def test_tier2_constituent_promotion_and_decomposition() -> None:
    vocab, comps, dict_map = _load_stores()
    comp_by_char = {str(c["character"]): c for c in comps}
    radicals = {str(c["character"]) for c in comps if c.get("category") == "Radical"}
    issues = _find_unpromoted_tier2_chars(vocab, comp_by_char, radicals, dict_map)
    assert issues == [], "Tier 2 constituent characters not promoted:\n" + "\n".join(issues)


def test_dictionary_anchored_known_component_links() -> None:
    vocab, comps, dict_map = _load_stores()
    all_known = {str(v["character"]) for v in vocab} | {str(c["character"]) for c in comps}
    missing_links: list[str] = []
    for c in comps:
        ch = str(c["character"])
        if c.get("category") == "Radical" or ch in ATOMIC_BASE_CHARS or c.get("components"):
            continue
        subparts = _dict_subparts(dict_map, ch)
        if len(subparts) >= 2 and all(p in all_known for p in subparts):
            decomp = dict_map.get(ch, {}).get("decomposition", "")
            dedup_parts = list(dict.fromkeys(subparts))
            missing_links.append(
                f"{ch} ({c['category']}, '{c.get('english')}'): components=[] but dict='{decomp}' -> {dedup_parts}"
            )
    assert missing_links == [], "Components missing known dictionary links:\n" + "\n".join(missing_links)


def _check_single_vocab_decomposition(
    v: dict[str, Any],
    radicals: set[str],
    dict_map: dict[str, dict[str, Any]],
) -> str | None:
    word = str(v["character"])
    hanzi = [c for c in word if "\u4e00" <= c <= "\u9fff"]
    actual = list(v.get("components") or [])
    if len(hanzi) >= 2:
        dedup = list(dict.fromkeys(hanzi))
        if actual not in (hanzi, dedup):
            return f"Ch.{v['chapter']} {word} ({v['category']}): components={actual}, expected={dedup}"
        return None
    if len(hanzi) == 1:
        ch = hanzi[0]
        if ch not in radicals and ch not in ATOMIC_BASE_CHARS and len(_dict_subparts(dict_map, ch)) >= 2 and not actual:
            decomp = dict_map.get(ch, {}).get("decomposition", "")
            return f"Ch.{v['chapter']} {ch}: components=[], dict='{decomp}'"
    return None


def test_syllabus_decomposition_completeness() -> None:
    vocab, comps, dict_map = _load_stores()
    radicals = {str(c["character"]) for c in comps if c.get("category") == "Radical"}
    issues = [issue for v in vocab if (issue := _check_single_vocab_decomposition(v, radicals, dict_map)) is not None]
    assert issues == [], "Syllabus decomposition gaps:\n" + "\n".join(issues)
