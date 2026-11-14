"""Golden SHA-256 regression tests for graduated Chapters 1-9 and cross-chapter duplicate merging."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from src.models import ComponentEntry, IngestionStatusReport, VocabEntry
from src.shared import (
    ANKI_TSV,
    COMPONENTS_JSON,
    STATUS_JSON_PATH,
    VOCABULARY_JSON,
    WORKSPACE_ROOT,
    export_anki_tsv,
    group_and_merge_vocabulary,
    merge_duplicate_entries,
    sort_components,
    sort_vocabulary,
)

GOLDEN_PATH = Path(WORKSPACE_ROOT) / "tests" / "golden" / "chapters_1_to_9.sha256.json"


def _load_golden() -> dict[str, Any]:
    return dict(json.loads(GOLDEN_PATH.read_text(encoding="utf-8")))


def test_graduated_chapters_vocabulary_sha256() -> None:
    golden = _load_golden()
    report = IngestionStatusReport.model_validate_json(Path(STATUS_JSON_PATH).read_text(encoding="utf-8"))
    assert report.summary.notion_synced_chapters == golden["graduated_chapters"]

    vocab_raw: list[dict[str, Any]] = json.loads(Path(VOCABULARY_JSON).read_text(encoding="utf-8"))
    vocab = [VocabEntry.model_validate(v).model_dump() for v in sort_vocabulary(vocab_raw)]

    for ch in golden["graduated_chapters"]:
        ch_key = f"chapter_{ch}"
        ch_items = [v for v in vocab if v["chapter"] == ch]
        assert len(ch_items) == golden["chapter_vocabulary_counts"][ch_key]
        payload = json.dumps(ch_items, ensure_ascii=False, indent=2)
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        assert digest == golden["chapter_vocabulary_sha256"][ch_key]


def test_components_sha256() -> None:
    golden = _load_golden()
    comps_raw: list[dict[str, Any]] = json.loads(Path(COMPONENTS_JSON).read_text(encoding="utf-8"))
    comps = [ComponentEntry.model_validate(c).model_dump() for c in sort_components(comps_raw)]
    assert len(comps) == golden["components_count"]
    payload = json.dumps(comps, ensure_ascii=False, indent=2)
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    assert digest == golden["components_sha256"]


def test_anki_tsv_sha256_and_export_roundtrip(tmp_path: Path) -> None:
    golden = _load_golden()
    disk_text = Path(ANKI_TSV).read_text(encoding="utf-8")
    disk_digest = hashlib.sha256(disk_text.encode("utf-8")).hexdigest()
    assert disk_digest == golden["anki_tsv_sha256"]

    tmp_tsv = tmp_path / "anki.tsv"
    count = export_anki_tsv(output_path=str(tmp_tsv))
    assert count == golden["anki_tsv_row_count"]
    exported_text = tmp_tsv.read_text(encoding="utf-8")
    assert exported_text == disk_text
    assert hashlib.sha256(exported_text.encode("utf-8")).hexdigest() == golden["anki_tsv_sha256"]


def test_cross_chapter_duplicate_merge_preserves_earliest_origin_and_unions_senses() -> None:
    vocab_raw: list[dict[str, Any]] = json.loads(Path(VOCABULARY_JSON).read_text(encoding="utf-8"))
    merged_map = group_and_merge_vocabulary(vocab_raw)

    expected_origins = {
        "坐": (2, "2026-09-16", "class-notes/my-writing/chapter-2/坐.jpg"),
        "可以": (3, "2026-10-01", "class-notes/my-writing/chapter-3/可以.jpg"),
        "點": (5, "2026-10-14", "class-notes/my-writing/chapter-5/點.jpg"),
        "得": (5, "2026-10-16", "class-notes/my-writing/chapter-5/得.jpg"),
        "在": (6, "2026-10-21", "class-notes/my-writing/chapter-6/在.jpg"),
    }
    for char, (exp_chap, exp_ts, exp_jpg) in expected_origins.items():
        entry = merged_map[char]
        assert entry["chapter"] == exp_chap
        assert entry["timestamp"] == exp_ts
        assert entry["jpg_path"] == exp_jpg

    synthetic_later_first = [
        {
            "character": "坐",
            "pinyin": "zuò",
            "english": "to take (transportation)",
            "chapter": 8,
            "category": "Vocabulary",
            "part_of_speech": "V",
            "stroke_url": "https://example.com/8",
            "timestamp": "2026-11-05",
            "jpg_path": "class-notes/my-writing/chapter-8/坐.jpg",
            "components": ["土"],
        },
        {
            "character": "坐",
            "pinyin": "zuò",
            "english": "to sit",
            "chapter": 2,
            "category": "Vocabulary",
            "part_of_speech": "Vi",
            "stroke_url": "https://example.com/2",
            "timestamp": "2026-09-16",
            "jpg_path": "class-notes/my-writing/chapter-2/坐.jpg",
            "components": ["人", "土"],
        },
    ]
    merged = merge_duplicate_entries(synthetic_later_first)
    assert merged["chapter"] == 2
    assert merged["timestamp"] == "2026-09-16"
    assert merged["jpg_path"] == "class-notes/my-writing/chapter-2/坐.jpg"
    assert merged["english"] == "to sit / to take (transportation)"
    assert merged["pinyin"] == "zuò"
    assert merged["part_of_speech"] == "Vi / V"
    assert merged["components"] == ["人", "土"]
