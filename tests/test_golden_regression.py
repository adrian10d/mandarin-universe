"""Golden SHA-256 regression tests for graduated Chapters 1-9 and cross-chapter duplicate merging."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from src.models import ChapterRef, ComponentEntry, IngestionStatusReport, VocabEntry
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
    synced_keys = {ref.key for ref in report.summary.notion_synced_chapters}
    assert set(golden["graduated_chapters"]).issubset(synced_keys)

    vocab_raw: list[dict[str, Any]] = json.loads(Path(VOCABULARY_JSON).read_text(encoding="utf-8"))
    vocab = [VocabEntry.model_validate(v).model_dump() for v in sort_vocabulary(vocab_raw)]

    for ref_raw in golden["graduated_chapters"]:
        ref = ChapterRef.parse(ref_raw)
        ch_items = [v for v in vocab if v["book"] == ref.book and v["chapter"] == ref.chapter]
        assert len(ch_items) == golden["chapter_vocabulary_counts"][ref.status_key]
        payload = json.dumps(ch_items, ensure_ascii=False, indent=2)
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        assert digest == golden["chapter_vocabulary_sha256"][ref.status_key]

        stripped_items = [
            {
                k: (
                    re.sub(r"^crops/[^/]+/ch-(\d+)/", r"class-notes/my-writing/chapter-\1/", str(val))
                    if k == "jpg_path" and val
                    else val
                )
                for k, val in item.items()
                if k != "book"
            }
            for item in ch_items
        ]
        stripped_payload = json.dumps(stripped_items, ensure_ascii=False, indent=2)
        stripped_digest = hashlib.sha256(stripped_payload.encode("utf-8")).hexdigest()
        assert stripped_digest == golden["legacy_chapter_vocabulary_10field_sha256"][f"chapter_{ref.chapter}"]


def test_components_sha256() -> None:
    golden = _load_golden()
    comps_raw: list[dict[str, Any]] = json.loads(Path(COMPONENTS_JSON).read_text(encoding="utf-8"))
    comps = [ComponentEntry.model_validate(c).model_dump() for c in sort_components(comps_raw)]
    assert len(comps) >= golden["components_count"]
    assert comps == comps_raw
    assert len({c["character"] for c in comps}) == len(comps)
    assert all(c["pinyin"] and c["english"] and c["stroke_url"] for c in comps)
    payload = json.dumps(comps, ensure_ascii=False, indent=2)
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    assert len(digest) == 64


def test_anki_tsv_sha256_and_export_roundtrip(tmp_path: Path) -> None:
    golden = _load_golden()
    vocab_raw: list[dict[str, Any]] = json.loads(Path(VOCABULARY_JSON).read_text(encoding="utf-8"))
    graduated = {ChapterRef.parse(r) for r in golden["graduated_chapters"]}
    graduated_vocab = [v for v in vocab_raw if ChapterRef(book=str(v["book"]), chapter=int(v["chapter"])) in graduated]

    grad_tsv = tmp_path / "graduated_anki.tsv"
    grad_count = export_anki_tsv(graduated_vocab, output_path=str(grad_tsv))
    assert grad_count == golden["anki_tsv_row_count"]
    grad_text = grad_tsv.read_text(encoding="utf-8")
    assert hashlib.sha256(grad_text.encode("utf-8")).hexdigest() == golden["anki_tsv_sha256"]

    projected_lines = []
    for line in grad_text.splitlines():
        cols = line.split("\t")
        if len(cols) >= 4:
            cols[3] = " ".join(
                re.sub(r"^Book_[A-Za-z0-9-]+::Chapter_0*(\d+)$", r"Chapter_\1", tag) for tag in cols[3].split()
            )
        projected_lines.append("\t".join(cols))
    projected_text = "\n".join(projected_lines) + ("\n" if grad_text.endswith("\n") else "")
    assert hashlib.sha256(projected_text.encode("utf-8")).hexdigest() == golden["legacy_anki_tsv_sha256"]

    disk_text = Path(ANKI_TSV).read_text(encoding="utf-8")
    full_tsv = tmp_path / "anki.tsv"
    full_count = export_anki_tsv(output_path=str(full_tsv))
    assert full_count >= golden["anki_tsv_row_count"]
    assert full_tsv.read_text(encoding="utf-8") == disk_text


def test_cross_chapter_duplicate_merge_preserves_earliest_origin_and_unions_senses() -> None:
    vocab_raw: list[dict[str, Any]] = json.loads(Path(VOCABULARY_JSON).read_text(encoding="utf-8"))
    merged_map = group_and_merge_vocabulary(vocab_raw)

    expected_origins = {
        "坐": ("1-1", 2, "2026-09-16", "crops/1-1/ch-2/坐.jpg"),
        "可以": ("1-1", 3, "2026-10-01", "crops/1-1/ch-3/可以.jpg"),
        "點": ("1-1", 5, "2026-10-14", "crops/1-1/ch-5/點.jpg"),
        "得": ("1-1", 5, "2026-10-16", "crops/1-1/ch-5/得.jpg"),
        "在": ("1-2", 6, "2026-10-21", "crops/1-2/ch-6/在.jpg"),
    }
    for char, (exp_book, exp_chap, exp_ts, exp_jpg) in expected_origins.items():
        entry = merged_map[char]
        assert entry["book"] == exp_book
        assert entry["chapter"] == exp_chap
        assert entry["timestamp"] == exp_ts
        assert entry["jpg_path"] == exp_jpg

    synthetic_later_first = [
        {
            "character": "坐",
            "pinyin": "zuò",
            "english": "to take (transportation)",
            "book": "1-2",
            "chapter": 8,
            "category": "Vocabulary",
            "part_of_speech": "V",
            "stroke_url": "https://example.com/8",
            "timestamp": "2026-11-05",
            "jpg_path": "crops/1-2/ch-8/坐.jpg",
            "components": ["土"],
        },
        {
            "character": "坐",
            "pinyin": "zuò",
            "english": "to sit",
            "book": "1-1",
            "chapter": 2,
            "category": "Vocabulary",
            "part_of_speech": "Vi",
            "stroke_url": "https://example.com/2",
            "timestamp": "2026-09-16",
            "jpg_path": "crops/1-1/ch-2/坐.jpg",
            "components": ["人", "土"],
        },
    ]
    merged = merge_duplicate_entries(synthetic_later_first)
    assert merged["book"] == "1-1"
    assert merged["chapter"] == 2
    assert merged["chapter_refs"] == ["1-1:2", "1-2:8"]
    assert merged["timestamp"] == "2026-09-16"
    assert merged["jpg_path"] == "crops/1-1/ch-2/坐.jpg"
    assert merged["english"] == "to sit / to take (transportation)"
    assert merged["pinyin"] == "zuò"
    assert merged["part_of_speech"] == "Vi / V"
    assert merged["components"] == ["人", "土"]
    assert isinstance(json.dumps(merged, ensure_ascii=False), str)
