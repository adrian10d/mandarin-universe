"""Golden SHA-256 regression tests for graduated Chapters 1-9 and cross-chapter duplicate merging."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from src.models import ComponentEntry, IngestionStatusReport
from src.pre_notion_audit import (
    check_graduated_anki_projection,
    check_graduated_vocab_chapters,
    load_golden_oracle,
    project_graduated_anki_tsv,
    project_legacy_anki_sha256,
    verify_golden_oracle,
)
from src.shared import (
    ANKI_TSV,
    STATUS_JSON_PATH,
    export_anki_tsv,
    group_and_merge_vocabulary,
    load_components,
    load_vocabulary,
    merge_duplicate_entries,
    sort_components,
)


def test_graduated_chapters_vocabulary_sha256() -> None:
    golden = load_golden_oracle()
    report = IngestionStatusReport.model_validate_json(Path(STATUS_JSON_PATH).read_text(encoding="utf-8"))
    synced_keys = {ref.key for ref in report.summary.notion_synced_chapters}
    assert set(golden["graduated_chapters"]).issubset(synced_keys)

    vocab_raw = load_vocabulary()
    graduated_vocab, errors = check_graduated_vocab_chapters(golden, vocab_raw)
    assert len(graduated_vocab) == sum(golden["chapter_vocabulary_counts"].values())
    assert errors == []

    oracle_res = verify_golden_oracle(run_pytest=False)
    assert oracle_res["ok"] is True
    assert oracle_res["errors"] == []


def test_components_sha256() -> None:
    golden = load_golden_oracle()
    comps_raw = load_components()
    comps = [ComponentEntry.model_validate(c).model_dump() for c in sort_components(comps_raw)]
    assert len(comps) >= golden["components_count"]
    assert comps == comps_raw
    assert len({c["character"] for c in comps}) == len(comps)
    assert all(c["pinyin"] and c["english"] and c["stroke_url"] for c in comps)
    payload = json.dumps(comps, ensure_ascii=False, indent=2)
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    assert len(digest) == 64


def test_anki_tsv_sha256_and_export_roundtrip(tmp_path: Path) -> None:
    golden = load_golden_oracle()
    graduated_vocab, vocab_errors = check_graduated_vocab_chapters(golden, load_vocabulary())
    assert vocab_errors == []

    grad_count, grad_text, grad_sha = project_graduated_anki_tsv(graduated_vocab)
    assert grad_count == golden["anki_tsv_row_count"]
    assert grad_sha == golden["anki_tsv_sha256"]
    assert project_legacy_anki_sha256(grad_text) == golden["legacy_anki_tsv_sha256"]
    assert check_graduated_anki_projection(golden, graduated_vocab) == []

    disk_text = Path(ANKI_TSV).read_text(encoding="utf-8")
    full_tsv = tmp_path / "anki.tsv"
    full_count = export_anki_tsv(output_path=str(full_tsv))
    assert full_count >= golden["anki_tsv_row_count"]
    assert full_tsv.read_text(encoding="utf-8") == disk_text


def test_cross_chapter_duplicate_merge_preserves_earliest_origin_and_unions_senses() -> None:
    vocab_raw = load_vocabulary()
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
