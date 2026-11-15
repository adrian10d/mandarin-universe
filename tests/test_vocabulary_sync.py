"""Integration, property-based, and unit tests for vocabulary sorting, Anki export, and pipeline modules."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from src import (
    audit_database,
    check_status,
    extract_book_vocab,
    lookup_quiz_words,
    reconcile_and_batch,
    sync_vocabulary_and_anki,
    update_notion_status_page,
)
from src.models import ChapterRef
from src.shared import (
    ANKI_TSV,
    COMPONENTS_JSON,
    DICTIONARY_JSONL,
    STATUS_JSON_PATH,
    SYLLABUS_CATEGORIES,
    VOCABULARY_JSON,
    clean_character_name,
    entry_chapter_ref,
    format_logical_jpg_path,
    load_dictionary_stroke_counts,
    load_dotenv,
    merge_duplicate_entries,
    resolve_media_path,
    save_components,
    save_vocabulary,
    sort_components,
    sort_vocabulary,
)


def _load_data() -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[list[str]]]:
    vocab: list[dict[str, Any]] = json.loads(Path(VOCABULARY_JSON).read_text(encoding="utf-8"))
    components: list[dict[str, Any]] = json.loads(Path(COMPONENTS_JSON).read_text(encoding="utf-8"))
    anki_lines = [
        line.strip().split("\t") for line in Path(ANKI_TSV).read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    return vocab, components, anki_lines


def test_vocabulary_is_sorted() -> None:
    vocab, _, _ = _load_data()
    sorted_vocab = sort_vocabulary(vocab)
    assert [x["character"] for x in vocab] == [x["character"] for x in sorted_vocab]


def test_components_are_sorted() -> None:
    _, components, _ = _load_data()
    stroke_counts = load_dictionary_stroke_counts()
    sorted_comps = sort_components(components, stroke_counts=stroke_counts)
    assert [x["character"] for x in components] == [x["character"] for x in sorted_comps]


def test_dynamic_anki_card_count_and_correspondence() -> None:
    vocab, _, anki_lines = _load_data()
    learned_syllabus = [x for x in vocab if x.get("timestamp") and x.get("category") in SYLLABUS_CATEGORIES]
    seen_chars: set[str] = set()
    unique_learned: list[str] = []
    for it in learned_syllabus:
        c = str(it["character"])
        if c not in seen_chars:
            seen_chars.add(c)
            unique_learned.append(c)

    assert len(anki_lines) == len(unique_learned)
    assert [cols[0] for cols in anki_lines] == unique_learned


def test_no_unlearned_or_derivatives_in_anki() -> None:
    vocab, components, anki_lines = _load_data()
    comp_chars = {str(x["character"]) for x in components}
    vocab_chars = {str(x["character"]) for x in vocab}

    for cols in anki_lines:
        assert len(cols) == 4
        hanzi, _pinyin, _english, tags = cols
        assert "Chapter_" in tags
        assert hanzi in vocab_chars
        assert hanzi not in comp_chars or hanzi in vocab_chars


def test_unlearned_queue_protection() -> None:
    vocab, _, anki_lines = _load_data()
    unlearned_chars = {str(item["character"]) for item in vocab if not item.get("timestamp")}
    learned_chars = {str(item["character"]) for item in vocab if item.get("timestamp")}
    strictly_unlearned = unlearned_chars - learned_chars
    anki_hanzi = {cols[0] for cols in anki_lines}
    assert strictly_unlearned & anki_hanzi == set()


def test_completed_chapters_integrity() -> None:
    vocab, _, anki_lines = _load_data()
    status_report = json.loads(Path(STATUS_JSON_PATH).read_text(encoding="utf-8"))
    synced_refs = {ChapterRef.parse(ref) for ref in status_report.get("summary", {}).get("notion_synced_chapters", [])}
    anki_hanzi = {cols[0] for cols in anki_lines}

    for item in vocab:
        if entry_chapter_ref(item) in synced_refs:
            assert item.get("timestamp")
            assert item["character"] in anki_hanzi


def test_component_graph_closure() -> None:
    vocab, components, _ = _load_data()
    known = {str(x["character"]) for x in vocab} | {str(x["character"]) for x in components}
    dict_chars = {
        str(json.loads(line).get("character"))
        for line in Path(DICTIONARY_JSONL).read_text(encoding="utf-8").splitlines()
        if line.strip()
    }
    all_known = known | dict_chars
    missing = {c for item in vocab for c in item.get("components", []) if c not in all_known}
    assert missing == set()


@given(
    items=st.lists(
        st.fixed_dictionaries(
            {
                "character": st.sampled_from(["好", "學", "生", "茶", "點"]),
                "pinyin": st.sampled_from(["hǎo", "xué", "shēng", "chá", "diǎn"]),
                "english": st.sampled_from(["good", "study", "student", "tea", "o'clock"]),
                "chapter": st.integers(min_value=1, max_value=10),
                "category": st.sampled_from(["Vocabulary", "Proper Noun", "Phrases"]),
                "part_of_speech": st.sampled_from(["N", "V", "Vs", ""]),
                "stroke_url": st.just("https://example.com"),
                "timestamp": st.sampled_from(["2026-09-10", "2026-10-01", ""]),
                "jpg_path": st.just(""),
                "components": st.lists(st.sampled_from(["女", "子"]), max_size=2),
            }
        ),
        max_size=12,
    )
)
def test_property_sort_vocabulary_idempotent(items: list[dict[str, Any]]) -> None:
    once = sort_vocabulary(items)
    twice = sort_vocabulary(once)
    assert once == twice
    assert len(once) == len(items)


@given(
    items=st.lists(
        st.fixed_dictionaries(
            {
                "character": st.sampled_from(["女", "子", "木", "水", "火"]),
                "pinyin": st.sampled_from(["nǚ", "zǐ", "mù", "shuǐ", "huǒ"]),
                "english": st.sampled_from(["woman", "child", "tree", "water", "fire"]),
                "category": st.sampled_from(["Radical", "Component", "Character"]),
                "stroke_url": st.just("https://example.com"),
                "components": st.just([]),
            }
        ),
        max_size=10,
    )
)
def test_property_sort_components_idempotent(items: list[dict[str, Any]]) -> None:
    strokes = {"女": 3, "子": 3, "木": 4, "水": 4, "火": 4}
    once = sort_components(items, stroke_counts=strokes)
    twice = sort_components(once, stroke_counts=strokes)
    assert once == twice


@given(
    ch1=st.integers(min_value=1, max_value=5),
    ch2=st.integers(min_value=6, max_value=10),
    eng1=st.sampled_from(["to sit", "can", "dot"]),
    eng2=st.sampled_from(["to ride", "allowed", "o'clock"]),
)
def test_property_merge_duplicate_entries_order_invariant(ch1: int, ch2: int, eng1: str, eng2: str) -> None:
    e1 = {
        "character": "坐",
        "pinyin": "zuò",
        "english": eng1,
        "chapter": ch1,
        "category": "Vocabulary",
        "part_of_speech": "Vi",
        "stroke_url": "https://s1",
        "timestamp": "2026-09-01",
        "jpg_path": f"crops/1-1/ch-{ch1}/坐.jpg",
        "components": ["人"],
    }
    e2 = {
        "character": "坐",
        "pinyin": "zuò",
        "english": eng2,
        "chapter": ch2,
        "category": "Vocabulary",
        "part_of_speech": "V",
        "stroke_url": "https://s2",
        "timestamp": "2026-11-01",
        "jpg_path": f"crops/1-2/ch-{ch2}/坐.jpg",
        "components": ["土"],
    }
    m_forward = merge_duplicate_entries([e1, e2])
    m_reverse = merge_duplicate_entries([e2, e1])
    assert m_forward == m_reverse
    assert m_forward["chapter"] == ch1
    assert m_forward["timestamp"] == "2026-09-01"
    assert m_forward["english"] == f"{eng1} / {eng2}"


def test_shared_helpers_and_save_roundtrip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("# comment\nTEST_MANDARIN_KEY='hello_world'\n", encoding="utf-8")
    monkeypatch.delenv("TEST_MANDARIN_KEY", raising=False)
    load_dotenv(str(env_file))
    assert os.environ.get("TEST_MANDARIN_KEY") == "hello_world"
    load_dotenv(str(tmp_path / "nonexistent.env"))

    assert format_logical_jpg_path(ChapterRef(book="1-1", chapter=3), "好") == "crops/1-1/ch-3/好.jpg"
    assert format_logical_jpg_path(ChapterRef(book="2-1", chapter=3), "新") == "crops/2-1/ch-3/新.jpg"
    assert resolve_media_path("") == ""
    assert resolve_media_path(str(env_file)) == str(env_file)
    assert resolve_media_path("data/vocabulary.json").endswith("data/vocabulary.json")
    assert clean_character_name("台南") == "臺南"
    assert clean_character_name("高興 (高兴)") == "高興"

    with pytest.raises(ValueError, match="entries must not be empty"):
        merge_duplicate_entries([])

    single_item = [
        {
            "character": "好",
            "pinyin": "hǎo",
            "english": "good",
            "book": "1-1",
            "chapter": 1,
            "category": "Vocabulary",
            "part_of_speech": "Vs",
            "stroke_url": "https://s",
            "timestamp": "2026-09-09",
            "jpg_path": "",
            "components": ["女", "子"],
        }
    ]
    assert merge_duplicate_entries(single_item)["character"] == "好"

    v_out = tmp_path / "vocab.json"
    c_out = tmp_path / "comps.json"
    save_vocabulary(single_item, auto_export_anki=False, path=str(v_out))
    save_components(
        [
            {
                "character": "女",
                "pinyin": "nǚ",
                "english": "woman",
                "category": "Radical",
                "stroke_url": "https://s",
                "components": [],
            }
        ],
        path=str(c_out),
    )
    assert v_out.exists()
    assert c_out.exists()


def test_sync_vocabulary_and_anki_cli(tmp_path: Path) -> None:
    v_file = tmp_path / "vocabulary.json"
    c_file = tmp_path / "components.json"
    a_file = tmp_path / "anki.tsv"
    v_file.write_text(
        json.dumps(
            [
                {
                    "character": "好",
                    "pinyin": "hǎo",
                    "english": "good",
                    "book": "1-1",
                    "chapter": 1,
                    "category": "Vocabulary",
                    "part_of_speech": "Vs",
                    "stroke_url": "",
                    "timestamp": "2026-09-09",
                    "jpg_path": "",
                    "components": ["女", "子"],
                }
            ]
        ),
        encoding="utf-8",
    )
    c_file.write_text(
        json.dumps(
            [
                {
                    "character": "女",
                    "pinyin": "nǚ",
                    "english": "woman",
                    "category": "Radical",
                    "stroke_url": "",
                    "components": [],
                }
            ]
        ),
        encoding="utf-8",
    )
    a_cnt = sync_vocabulary_and_anki.sync_all(
        vocab_path=str(v_file),
        comp_path=str(c_file),
        anki_path=str(a_file),
    )
    assert a_cnt == 1
    assert a_file.exists()
    assert "好\thao3\tgood\tBook_1-1::Chapter_01" in a_file.read_text(encoding="utf-8")

    with pytest.raises(SystemExit):
        sync_vocabulary_and_anki.sync_all(
            vocab_path=str(tmp_path / "missing_v.json"),
            comp_path=str(c_file),
            anki_path=str(a_file),
        )
    with pytest.raises(SystemExit):
        sync_vocabulary_and_anki.sync_all(
            vocab_path=str(v_file),
            comp_path=str(tmp_path / "missing_c.json"),
            anki_path=str(a_file),
        )


def test_extract_book_vocab_functions_and_cli(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    url = extract_book_vocab.build_stroke_url("好")
    assert "WORD=%E5%A5%BD" in url
    assert extract_book_vocab.split_zhuyin("ㄉㄢˋ ㄕˋ", char_count=2) == ["ㄉㄢˋ", "ㄕˋ"]
    assert extract_book_vocab.split_zhuyin("ㄉㄢˋㄕˋ") == ["ㄉㄢˋ", "ㄕˋ"]
    assert extract_book_vocab.split_zhuyin("") == []
    assert extract_book_vocab.detect_zhuyin_tone("ㄉㄢˋ") == 4
    assert extract_book_vocab.detect_zhuyin_tone("ㄇㄚ") == 1
    assert extract_book_vocab.apply_tone_to_syl("shi", 4) == "shì"
    assert extract_book_vocab.apply_tone_to_syl("hao", 3) == "hǎo"
    assert extract_book_vocab.apply_tone_to_syl("liu", 2) == "liú"
    assert extract_book_vocab.apply_tone_to_syl("gui", 4) == "guì"
    assert extract_book_vocab.apply_tone_to_syl("gou", 3) == "gǒu"
    assert extract_book_vocab.apply_tone_to_syl("ma", 5) == "ma"

    is_ok, fixed_py, warnings = extract_book_vocab.cross_check_pinyin_with_zhuyin(
        "dànshi",
        "ㄉㄢˋ ㄕˋ",
        char_count=2,
    )
    assert is_ok is True
    assert fixed_py == "dànshì"
    assert len(warnings) == 1

    is_ok_conflict, _, conflict_warns = extract_book_vocab.cross_check_pinyin_with_zhuyin(
        "dánshì",
        "ㄉㄢˋ ㄕˋ",
        char_count=2,
    )
    assert is_ok_conflict is False
    assert any("conflict" in w for w in conflict_warns)

    record = extract_book_vocab.format_vocab_item(
        chapter=8,
        category="Vocabulary",
        character="但是",
        pinyin="dànshi",
        english="but",
        part_of_speech="Conj",
        components=["但", "是"],
        zhuyin="ㄉㄢˋ ㄕˋ",
    )
    assert "id" not in record
    assert record["jpg_path"] == ""
    assert record["pinyin"] == "dànshì"

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "extract_book_vocab.py",
            "--char",
            "但是",
            "--pinyin",
            "dànshi",
            "--zhuyin",
            "ㄉㄢˋ ㄕˋ",
            "--english",
            "but",
            "--chapter",
            "8",
            "--components",
            "但,是",
        ],
    )
    extract_book_vocab.main()
    out = capsys.readouterr().out
    assert '"character": "但是"' in out


def _setup_synthetic_media_dirs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    book_scans = tmp_path / "book-scans"
    class_notes = tmp_path / "class-notes"
    crops_dir = tmp_path / "crops"
    crops_json_file = tmp_path / "crops.json"
    (book_scans / "1-1").mkdir(parents=True)
    (book_scans / "1-2").mkdir(parents=True)
    (book_scans / "1-1" / "ch-1.pdf").write_bytes(b"pdf1")
    (book_scans / "1-2" / "ch-10.pdf").write_bytes(b"pdf10")

    ch1_notes = class_notes / "1-1" / "ch-1"
    ch1_notes.mkdir(parents=True)
    (ch1_notes / "Note1.pdf").write_bytes(b"note1")

    ch1_crops = crops_dir / "1-1" / "ch-1"
    ch1_crops.mkdir(parents=True)
    vocab, _, _ = _load_data()
    ch1_manifest: dict[str, dict[str, Any]] = {}
    for item in vocab:
        if item.get("chapter") == 1 and item.get("jpg_path"):
            ch_name = clean_character_name(str(item["character"]))
            (ch1_crops / f"{ch_name}.jpg").write_bytes(b"jpg")
            ch1_manifest[ch_name] = {"source_pdf": "Note1.pdf", "date": "2026-09-09", "page": 1, "row": 1}
    crops_json_file.write_text(json.dumps({"1-1:1": ch1_manifest}), encoding="utf-8")

    monkeypatch.setattr(check_status, "BOOK_SCANS_DIR", str(book_scans))
    monkeypatch.setattr(check_status, "CLASS_NOTES_DIR", str(class_notes))
    monkeypatch.setattr(check_status, "CROPS_DIR", str(crops_dir))
    monkeypatch.setattr(check_status, "CROPS_JSON", str(crops_json_file))


def test_check_status_synthetic_next_actions() -> None:
    synthetic_ch = {
        "tasks": {
            "A1_book_scan_deposit": {"status": "COMPLETED"},
            "A2_book_vocab_extraction": {"status": "READY"},
            "B1_class_notes_deposit": {"status": "COMPLETED"},
            "B2_handwriting_grid_extraction": {"status": "READY", "unprocessed_pdfs": ["note1.pdf"]},
            "C1_reconciliation_and_timestamps": {"status": "BLOCKED", "unreconciled_crops": []},
            "D1_notion_sync": {"status": "BLOCKED"},
            "C2_anki_export": {"status": "BLOCKED"},
        }
    }
    target_99 = ChapterRef(book="2-1", chapter=99)
    syn_actions = check_status.get_next_actions_for_chapter(target_99, synthetic_ch)
    assert any(a["task_id"] == "TASK_A2_BOOK_VOCAB_EXTRACTION" for a in syn_actions)
    assert any(a["task_id"] == "TASK_B2_HANDWRITING_GRID_EXTRACTION" for a in syn_actions)

    synthetic_c_ready = {
        "tasks": {
            "A1_book_scan_deposit": {"status": "COMPLETED"},
            "A2_book_vocab_extraction": {"status": "COMPLETED"},
            "B1_class_notes_deposit": {"status": "COMPLETED"},
            "B2_handwriting_grid_extraction": {"status": "COMPLETED"},
            "C1_reconciliation_and_timestamps": {"status": "READY"},
            "D1_notion_sync": {"status": "BLOCKED"},
            "C2_anki_export": {"status": "BLOCKED"},
        }
    }
    c_actions = check_status.get_next_actions_for_chapter(target_99, synthetic_c_ready)
    assert any(a["task_id"] == "TASK_C1_VOCAB_HANDWRITING_RECONCILIATION" for a in c_actions)


def test_check_status_report_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(check_status, "BOOK_SCANS_DIR", str(tmp_path / "no_scans"))
    monkeypatch.setattr(check_status, "CLASS_NOTES_DIR", str(tmp_path / "no_notes"))
    monkeypatch.setattr(check_status, "CROPS_DIR", str(tmp_path / "no_crops"))
    no_media_report = check_status.generate_status_report()
    assert check_status.verify_check_mode(no_media_report) is True

    _setup_synthetic_media_dirs(tmp_path, monkeypatch)
    report = check_status.generate_status_report()
    assert check_status.verify_check_mode(report) is True

    ch1 = report["chapters"]["1-1:chapter_1"]
    assert check_status.get_next_actions_for_chapter(ChapterRef(book="1-1", chapter=1), ch1)[0]["status"] == "COMPLETE"
    ch10 = report["chapters"]["1-2:chapter_10"]
    actions_10 = check_status.get_next_actions_for_chapter(ChapterRef(book="1-2", chapter=10), ch10)
    assert len(actions_10) >= 1

    monkeypatch.setattr(sys, "argv", ["check_status.py", "--check", "--chapter", "1", "--json"])
    check_status.main()
    out_ch1 = capsys.readouterr().out
    assert '"chapter": 1' in out_ch1

    monkeypatch.setattr(sys, "argv", ["check_status.py", "--check", "--chapter", "1"])
    check_status.main()
    assert "PIPELINE ORCHESTRATION: BOOK 1-1 CHAPTER 1" in capsys.readouterr().out

    monkeypatch.setattr(sys, "argv", ["check_status.py", "--check", "--chapter", "10"])
    check_status.main()
    assert "PIPELINE ORCHESTRATION: BOOK 1-2 CHAPTER 10" in capsys.readouterr().out

    monkeypatch.setattr(sys, "argv", ["check_status.py", "--check", "--chapter", "999"])
    with pytest.raises(SystemExit):
        check_status.main()
    capsys.readouterr()

    assert (
        check_status.verify_check_mode(
            {"version": "2.0.0", "last_updated": "now", "summary": report["summary"], "chapters": {}}
        )
        is False
    )
    capsys.readouterr()

    monkeypatch.setattr(sys, "argv", ["check_status.py", "--check", "--json"])
    check_status.main()
    assert '"summary"' in capsys.readouterr().out

    monkeypatch.setattr(sys, "argv", ["check_status.py", "--check"])
    check_status.main()
    assert "MANDARIN NTNU INGESTION STATUS" in capsys.readouterr().out

    tmp_status_json = tmp_path / "ingestion_status.json"
    tmp_readme = tmp_path / "README.md"
    tmp_readme.write_text(
        "<!-- STATUS_BADGES_START -->\nold\n<!-- STATUS_BADGES_END -->\n"
        "<!-- STATUS_DASHBOARD_START -->\nold\n<!-- STATUS_DASHBOARD_END -->\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(check_status, "STATUS_JSON_PATH", str(tmp_status_json))
    monkeypatch.setattr(check_status, "README_PATH", str(tmp_readme))
    monkeypatch.setattr(sys, "argv", ["check_status.py", "--json"])
    check_status.main()
    capsys.readouterr()
    assert tmp_status_json.exists()
    readme_out = tmp_readme.read_text(encoding="utf-8")
    assert "Chapter 1" in readme_out
    assert "Building_Blocks-" in readme_out
    assert "Track E" not in readme_out


def test_check_status_sync_readme_matrix_states(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tmp_readme = tmp_path / "README.md"
    tmp_readme.write_text(
        "<!-- STATUS_BADGES_START -->\nold\n<!-- STATUS_BADGES_END -->\n"
        "<!-- STATUS_DASHBOARD_START -->\nold\n<!-- STATUS_DASHBOARD_END -->\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(check_status, "README_PATH", str(tmp_readme))
    synthetic_report = {
        "summary": {
            "total_chapters_tracked": 2,
            "syllabus_vocabulary_items": 10,
            "unlearned_derivatives_items": 5,
        },
        "chapters": {
            "2-1:chapter_98": {
                "book": "2-1",
                "chapter": 98,
                "overall_status": "READY_FOR_SYNC",
                "tasks": {
                    "A2_book_vocab_extraction": {"count": 5},
                    "B1_class_notes_deposit": {"count": 1},
                    "B2_handwriting_grid_extraction": {"crop_count": 5},
                    "C1_reconciliation_and_timestamps": {"timestamps_populated": 5},
                },
            },
            "2-1:chapter_99": {
                "book": "2-1",
                "chapter": 99,
                "overall_status": "PARTIALLY_INGESTED_AWAITING_MORE_NOTES",
                "tasks": {
                    "A1_book_scan_deposit": {"status": "COMPLETED"},
                    "A2_book_vocab_extraction": {"count": 5},
                    "B1_class_notes_deposit": {"count": 1},
                    "B2_handwriting_grid_extraction": {"crop_count": 2},
                    "C1_reconciliation_and_timestamps": {"timestamps_populated": 2},
                },
            },
        },
    }
    check_status.sync_readme_matrix(synthetic_report)
    readme_out = tmp_readme.read_text(encoding="utf-8")
    assert "⏳ (ready)" in readme_out
    assert "⏳ (2/5 dates)" in readme_out


def test_reconcile_and_batch_helpers() -> None:
    assert reconcile_and_batch.parse_pos('["N", "V"]') == ["N", "V"]
    assert reconcile_and_batch.parse_pos("N / V") == ["N", "V"]
    assert reconcile_and_batch.parse_pos(["N", "V"]) == ["N", "V"]
    assert reconcile_and_batch.parse_pos(None) == []

    uid = "3e9ce150ad8780a9830f000b635afc70"
    dashed = "3e9ce150-ad87-80a9-830f-000b635afc70"
    dashed2 = "402ce150-ad87-80a1-bd15-f371ad9a974a"
    assert reconcile_and_batch.format_dashed_uuid(f"https://notion.so/{uid}?v=1") == dashed
    assert reconcile_and_batch.format_dashed_uuid("invalid") is None
    assert reconcile_and_batch.extract_page_id({"url": f"https://notion.so/{uid}"}) == dashed
    assert reconcile_and_batch.parse_relation_ids([f"https://notion.so/{uid}"]) == [dashed]
    assert reconcile_and_batch.parse_relation_ids(f'["{uid}"]') == [dashed]
    assert reconcile_and_batch.is_handwriting_present('["file.jpg"]') is True
    assert reconcile_and_batch.is_handwriting_present(["file.jpg"]) is True
    assert reconcile_and_batch.is_handwriting_present("[]") is False
    assert reconcile_and_batch.is_handwriting_present(None) is False

    upd_calls = reconcile_and_batch.build_update_calls_for_existing(
        {
            "character": "好",
            "pinyin": "hǎo",
            "english": "good / fine",
            "book": "1-1",
            "chapter": 1,
            "category": "Vocabulary",
            "part_of_speech": "Vs",
            "stroke_url": "https://s",
            "timestamp": "2026-09-09",
        },
        {
            "page_id": dashed,
            "Category": "Character",
            "Pinyin": "hǎo",
            "English": "good",
            "Components": [],
            "Part of Speech": [],
        },
        [dashed2],
        has_new_crop=False,
        already_has_hw=False,
    )
    assert len(upd_calls) == 2
    assert upd_calls[0]["properties"]["Book"] == "1-1"

    no_op_calls = reconcile_and_batch.build_update_calls_for_existing(
        {
            "character": "好",
            "pinyin": "hǎo",
            "english": "good",
            "book": "1-1",
            "chapter": 1,
            "category": "Vocabulary",
            "part_of_speech": "Vs",
            "timestamp": "2026-09-09",
        },
        {
            "page_id": dashed,
            "Category": "Vocabulary",
            "Chapter": "1",
            "Pinyin": "hǎo",
            "English": "good",
            "Components": [dashed2],
            "Part of Speech": ["Vs"],
            "Timestamp": "2026-09-09",
        },
        [dashed2],
        has_new_crop=False,
        already_has_hw=True,
    )
    assert no_op_calls == []


def test_reconcile_and_batch_workflow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    uid = "3e9ce150ad8780a9830f000b635afc70"
    uid2 = "402ce150ad8780a1bd15f371ad9a974a"
    dashed = "3e9ce150-ad87-80a9-830f-000b635afc70"
    v_path = tmp_path / "vocabulary.json"
    c_path = tmp_path / "components.json"
    hw_dir = tmp_path / "crops"
    crops_json_path = tmp_path / "crops.json"
    ch_hw = hw_dir / "1-1" / "ch-1"
    ch_hw.mkdir(parents=True)
    (ch_hw / "好.jpg").write_bytes(b"fake_jpg")
    crops_json_path.write_text(
        json.dumps({"1-1:1": {"好": {"source_pdf": "Note.pdf", "date": "2026-09-09", "page": 1, "row": 1}}}),
        encoding="utf-8",
    )
    v_path.write_text(
        json.dumps(
            [
                {
                    "character": "好",
                    "pinyin": "hǎo",
                    "english": "good",
                    "book": "1-1",
                    "chapter": 1,
                    "category": "Vocabulary",
                    "part_of_speech": "Vs",
                    "stroke_url": "https://s",
                    "timestamp": "",
                    "jpg_path": "",
                    "components": ["女", "子"],
                }
            ]
        ),
        encoding="utf-8",
    )
    c_path.write_text(
        json.dumps(
            [
                {
                    "character": "女",
                    "pinyin": "nǚ",
                    "english": "woman",
                    "category": "Radical",
                    "stroke_url": "https://s",
                    "components": [],
                },
                {
                    "character": "子",
                    "pinyin": "zǐ",
                    "english": "child",
                    "category": "Radical",
                    "stroke_url": "https://s",
                    "components": [],
                },
            ]
        ),
        encoding="utf-8",
    )
    db_path = tmp_path / "existing_db.json"
    db_path.write_text(
        json.dumps({"results": [{"Character": "女", "id": uid, "Category": "Radical"}]}),
        encoding="utf-8",
    )
    cp_dict_path = tmp_path / "created_dict.json"
    cp_dict_path.write_text(json.dumps({"子": uid2}), encoding="utf-8")
    cp_list_path = tmp_path / "created_list.json"
    cp_list_path.write_text(
        json.dumps({"pages": [{"Character": "好", "id": uid}]}),
        encoding="utf-8",
    )
    loaded_db = reconcile_and_batch.load_existing_db(
        str(db_path),
        [str(cp_dict_path), str(cp_list_path)],
    )
    assert "子" in loaded_db
    assert "好" in loaded_db

    summary = reconcile_and_batch.reconcile(
        master_list_path=str(v_path),
        handwriting_dir=str(hw_dir),
        chapter=1,
        crops_json_path=str(crops_json_path),
        output_prefix=str(tmp_path / "out"),
        existing_db_path=str(db_path),
        sync_master=True,
    )
    assert summary["tier3_new"] == 1
    assert summary["tier1_new"] == 1
    assert summary["handwriting_batches"] == 1

    tickets_path = tmp_path / "tickets.json"
    tickets_path.write_text(
        json.dumps([{"char": "好", "page_id": dashed, "file_upload_id": dashed, "pinyin": "hǎo"}]),
        encoding="utf-8",
    )
    attach_out = tmp_path / "attach.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "reconcile_and_batch.py",
            "--master-list",
            str(v_path),
            "--existing-db",
            str(db_path),
            "--build-attach-payloads",
            str(tickets_path),
            "--attach-out",
            str(attach_out),
        ],
    )
    reconcile_and_batch.main()
    assert attach_out.exists()


def test_audit_database_rows_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    uid1 = "3e9ce150ad8780a9830f000b635afc70"
    uid2 = "402ce150ad8780a1bd15f371ad9a974a"
    uid3 = "502ce150ad8780a1bd15f371ad9a974b"
    uid4 = "602ce150ad8780a1bd15f371ad9a974c"
    rows = [
        {
            "Character": "女",
            "url": f"https://www.notion.so/{uid1}",
            "Category": "Radical",
            "Pinyin": "nǚ",
            "English": "woman",
            "Stroke Order": "https://s",
            "Components": [],
        },
        {
            "Character": "子",
            "url": f"https://www.notion.so/{uid4}",
            "Category": "Radical",
            "Pinyin": "zǐ",
            "English": "child",
            "Stroke Order": "https://s",
            "Components": [],
        },
        {
            "Character": "好",
            "url": f"https://www.notion.so/{uid2}",
            "Category": "Vocabulary",
            "Chapter": "1",
            "Pinyin": "hǎo",
            "English": "good",
            "Stroke Order": "https://s",
            "date:Timestamp:start": "2026-09-09",
            "Handwriting": '[{"type": "file_upload"}]',
            "Components": [f"https://www.notion.so/{uid1}", f"https://www.notion.so/{uid4}"],
        },
    ]
    hw_dir = tmp_path / "hw"
    hw_dir.mkdir()
    (hw_dir / "好.jpg").write_bytes(b"jpg")
    vocab_stub = tmp_path / "vocab_audit.json"
    comp_stub = tmp_path / "comp_audit.json"
    vocab_stub.write_text(
        json.dumps(
            [{"character": "好", "book": "1-1", "chapter": 1, "category": "Vocabulary", "components": ["女", "子"]}]
        ),
        encoding="utf-8",
    )
    comp_stub.write_text("[]", encoding="utf-8")
    monkeypatch.setattr(audit_database, "VOCABULARY_JSON", str(vocab_stub))
    monkeypatch.setattr(audit_database, "COMPONENTS_JSON", str(comp_stub))
    report = audit_database.audit_rows(
        rows,
        filtered_rows_data=[{"Character": "好"}],
        target_chapter="1",
        target_book="1-1",
        handwriting_dir=str(hw_dir),
    )
    assert report["passed"] is True

    bad_rows = [
        *rows,
        {
            "Character": "木",
            "id": uid3,
            "Category": "Radical",
            "Chapter": "1",
            "Timestamp": "2026-09-09",
            "Handwriting": ["unexpected.jpg"],
            "Pinyin": "",
            "English": "",
            "Stroke Order": "",
            "Components": ["https://www.notion.so/deadbeefdeadbeefdeadbeefdeadbeef"],
        },
    ]
    bad_report = audit_database.audit_rows(bad_rows, handwriting_dir=str(hw_dir))
    assert bad_report["passed"] is False

    rows_file = tmp_path / "rows.json"
    rows_file.write_text(json.dumps({"results": rows}), encoding="utf-8")
    filt_file = tmp_path / "filtered.json"
    filt_file.write_text(json.dumps([{"Character": "好"}]), encoding="utf-8")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "audit_database.py",
            str(rows_file),
            "--handwriting-dir",
            str(hw_dir),
            "--filtered-view-json",
            str(filt_file),
            "--book",
            "1-1",
            "--chapter",
            "1",
        ],
    )
    audit_database.main()
    assert "[AUDIT PASSED]" in capsys.readouterr().out

    monkeypatch.setattr(
        sys,
        "argv",
        ["audit_database.py", str(rows_file), "--book", "2-1", "--chapter", "1-1:1"],
    )
    with pytest.raises(SystemExit):
        audit_database.main()

    bad_file = tmp_path / "bad_rows.json"
    bad_file.write_text(
        json.dumps(
            [
                *bad_rows,
                {
                    "Character": "人",
                    "id": uid1,
                    "Category": "Vocabulary",
                    "Chapter": "2",
                    "Pinyin": "rén",
                    "English": "person",
                    "Stroke Order": "https://s",
                    "Handwriting": "[]",
                },
            ]
        ),
        encoding="utf-8",
    )
    (hw_dir / "unattached.jpg").write_bytes(b"jpg")
    monkeypatch.setattr(
        sys,
        "argv",
        ["audit_database.py", str(bad_file), "--handwriting-dir", str(hw_dir), "--strict-handwriting"],
    )
    with pytest.raises(SystemExit):
        audit_database.main()
    assert "[AUDIT FAILED]" in capsys.readouterr().out


def test_lookup_quiz_words_functions_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert lookup_quiz_words.split_pinyin_syllables("nǐ hǎo") == [["nǐ", 3], ["hǎo", 3]]

    spec = lookup_quiz_words.lookup_words(chapter=8, words=["東西", "書法", "剛"], known_up_to=2)
    assert spec["chapter"] == 8
    assert spec["count"] == 3
    assert len(spec["rows"]) == 3

    out_spec = tmp_path / "quiz_spec.json"
    monkeypatch.setattr(
        sys,
        "argv",
        ["lookup_quiz_words.py", "--chapter", "8", "--words", "東西,書法", "--out-spec", str(out_spec)],
    )
    lookup_quiz_words.main()
    assert out_spec.exists()

    monkeypatch.setattr(sys, "argv", ["lookup_quiz_words.py", "--chapter", "8", "--list-chapter"])
    lookup_quiz_words.main()
    assert "Chapter 8 Syllabus Vocabulary" in capsys.readouterr().out

    monkeypatch.setattr(sys, "argv", ["lookup_quiz_words.py", "--chapter", "2", "--list-known"])
    lookup_quiz_words.main()
    assert "Known Syllabus Vocabulary" in capsys.readouterr().out


def test_check_status_mark_notion_synced_and_update_notion_status_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    tmp_status_json = tmp_path / "ingestion_status.json"
    tmp_status_json.write_text(
        json.dumps({"summary": {"notion_synced_chapters": ["1-1:1", {"book": "1-1", "chapter": 2}]}, "chapters": {}}),
        encoding="utf-8",
    )
    tmp_readme = tmp_path / "README.md"
    tmp_readme.write_text(
        "<!-- STATUS_BADGES_START -->\nold\n<!-- STATUS_BADGES_END -->\n"
        "<!-- STATUS_DASHBOARD_START -->\nold\n<!-- STATUS_DASHBOARD_END -->\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(check_status, "STATUS_JSON_PATH", str(tmp_status_json))
    monkeypatch.setattr(check_status, "README_PATH", str(tmp_readme))
    monkeypatch.setattr(sys, "argv", ["check_status.py", "--mark-notion-synced", "10", "--json"])
    check_status.main()
    capsys.readouterr()
    persisted = json.loads(tmp_status_json.read_text(encoding="utf-8"))
    assert {"book": "1-2", "chapter": 10} in persisted["summary"]["notion_synced_chapters"]
    assert {"book": "1-1", "chapter": 1} in persisted["summary"]["notion_synced_chapters"]

    assert update_notion_status_page.chapter_book_group(1) == "1-1"
    assert update_notion_status_page.chapter_book_group(6) == "1-2"
    assert update_notion_status_page.chapter_book_group(11) == "1-3"
    assert update_notion_status_page.chapter_book_group(16) == "2-1"
    assert update_notion_status_page.map_overall_status_to_notion_state("FULLY_INGESTED") == "Fully Ingested"
    assert update_notion_status_page.map_overall_status_to_notion_state("UNKNOWN_STATE") == "Pending Inputs"

    chapters_data = {
        "1-1:chapter_1": {
            "book": "1-1",
            "chapter": 1,
            "overall_status": "FULLY_INGESTED",
            "tasks": {
                "A1_book_scan_deposit": {"status": "COMPLETED"},
                "A2_book_vocab_extraction": {"status": "COMPLETED", "count": 10},
                "B1_class_notes_deposit": {"status": "COMPLETED", "count": 2},
                "B2_handwriting_grid_extraction": {"status": "COMPLETED", "crop_count": 10},
                "C1_reconciliation_and_timestamps": {"status": "COMPLETED", "timestamps_populated": 10},
                "C2_anki_export": {"status": "COMPLETED"},
                "D1_notion_sync": {"status": "COMPLETED"},
            },
        },
        "1-2:chapter_10": {
            "book": "1-2",
            "chapter": 10,
            "overall_status": "INPUTS_READY_PENDING_EXTRACTION",
            "tasks": {
                "A1_book_scan_deposit": {"status": "COMPLETED"},
                "A2_book_vocab_extraction": {"status": "PENDING", "count": 0},
                "B1_class_notes_deposit": {"status": "COMPLETED", "count": 1},
                "B2_handwriting_grid_extraction": {"status": "PENDING", "crop_count": 0},
                "C1_reconciliation_and_timestamps": {"status": "BLOCKED", "timestamps_populated": 0},
                "C2_anki_export": {"status": "BLOCKED"},
                "D1_notion_sync": {"status": "BLOCKED"},
            },
        },
    }
    existing_db_json = tmp_path / "existing_db.json"
    existing_db_json.write_text(
        json.dumps(
            {
                "results": [
                    {
                        "url": "https://www.notion.so/11111111111111111111111111111111",
                        "Book": "1-1",
                        "Chapter": "Chapter 1",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    payloads = update_notion_status_page.build_status_db_payloads(
        chapters_data,
        existing_rows=json.loads(existing_db_json.read_text(encoding="utf-8"))["results"],
    )
    assert len(payloads["updates"]) == 1
    assert payloads["updates"][0]["page_id"] == "11111111111111111111111111111111"
    assert payloads["create"] is not None
    assert len(payloads["create"]["pages"]) == 1

    md = update_notion_status_page.build_notion_markdown(
        {
            "date": "2026-11-15",
            "total_master": 100,
            "syllabus_master": 60,
            "derivatives_master": 40,
            "total_live_cards": 100,
            "syllabus_cards": 60,
            "derivative_cards": 40,
            "total_crops": 50,
            "unique_crop_chars": 50,
            "cards_with_hw": 50,
            "completed_count": 9,
            "completed_chapters": [ChapterRef(book="1-1", chapter=c) for c in range(1, 6)]
            + [ChapterRef(book="1-2", chapter=c) for c in range(6, 10)],
            "anki_count": 55,
            "chapters_data": chapters_data,
        }
    )
    assert update_notion_status_page.STATUS_INLINE_VIEW_TAG in md

    monkeypatch.setattr(update_notion_status_page, "WORKSPACE_ROOT", str(tmp_path))
    monkeypatch.setattr(
        sys,
        "argv",
        ["update_notion_status_page.py", "--existing-status-db", str(existing_db_json)],
    )
    update_notion_status_page.main()
    out = capsys.readouterr().out
    assert "Generated Notion Status Dashboard payload" in out
    assert (tmp_path / "scratch" / "notion_status_db_payload.json").exists()
    assert (tmp_path / "scratch" / "notion_status_payload.json").exists()
