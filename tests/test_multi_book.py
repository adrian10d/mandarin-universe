"""Multi-book composite (book, chapter) indexing regression tests (#9)."""

from __future__ import annotations

import json
import sys
from typing import TYPE_CHECKING, Any

import pytest
from PIL import Image
from pydantic import ValidationError

from src import (
    audit_database,
    check_status,
    extract_book_vocab,
    generate_quiz_pdf,
    lookup_quiz_words,
    pre_notion_audit,
    reconcile_and_batch,
    render_contact_sheet,
    shared,
    update_notion_status_page,
)
from src.models import ChapterRef, ChapterStatusReport, VocabEntry

if TYPE_CHECKING:
    from pathlib import Path


def _make_vocab(
    character: str,
    *,
    book: str,
    chapter: int,
    pinyin: str = "zi4",
    english: str = "word",
    timestamp: str = "",
    jpg_path: str = "",
    components: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "character": character,
        "pinyin": pinyin,
        "english": english,
        "book": book,
        "chapter": chapter,
        "category": "Vocabulary",
        "part_of_speech": "N",
        "stroke_url": f"https://stroke-order.learningweb.moe.edu.tw/searchW.jsp?ID2=1&WORD={character}",
        "timestamp": timestamp,
        "jpg_path": jpg_path,
        "components": list(components or []),
    }


def _create_dummy_crop(path: Path, size: tuple[int, int] = (120, 380)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color=(255, 255, 255)).save(path, format="JPEG")


def test_chapter_ref_ordering_parsing_and_bounds() -> None:
    """ChapterRef sorts naturally by numeric book/chapter segments and validates known book ranges."""
    refs = [
        ChapterRef.parse("2-1:1"),
        ChapterRef.parse("1-10:1"),
        ChapterRef(book="1-2", chapter=10),
        ChapterRef(book="1-1", chapter=5),
        ChapterRef(book="1-1", chapter=1),
    ]
    assert sorted(refs) == [
        ChapterRef(book="1-1", chapter=1),
        ChapterRef(book="1-1", chapter=5),
        ChapterRef(book="1-2", chapter=10),
        ChapterRef(book="1-10", chapter=1),
        ChapterRef(book="2-1", chapter=1),
    ]
    assert ChapterRef.parse({"book": "2-1", "chapter": 3}).anki_tag == "Book_2-1::Chapter_03"
    assert ChapterRef(book="1-2", chapter=10).status_key == "1-2:chapter_10"

    for bad_ref in ("no_colon", "1-1:abc", "1-10:chapter_1", "1_1:1", "-1:1", "1-1:6", "1-2:1", "1-2:11"):
        with pytest.raises(ValueError, match=r".+"):
            ChapterRef.parse(bad_ref)

    future_entry = VocabEntry(**_make_vocab("新", book="2-1", chapter=1))
    assert future_entry.book == "2-1"
    with pytest.raises(ValidationError):
        VocabEntry(**_make_vocab("舊", book="1-1", chapter=6))

    status_report = ChapterStatusReport(
        book="2-1",
        chapter=1,
        overall_status="READY_FOR_SYNC",
        tasks={},
    )
    assert status_report.book == "2-1"
    with pytest.raises(ValidationError):
        ChapterStatusReport(book="1-2", chapter=1, overall_status="READY_FOR_SYNC", tasks={})


def test_uniform_book_media_resolution_and_isolation(tmp_path: Path) -> None:
    """All volumes resolve uniformly to <root>/<book>/ch-<n> with strict cross-book isolation."""
    scans_dir = tmp_path / "book-scans"
    notes_dir = tmp_path / "class-notes"
    crops_dir = tmp_path / "crops"

    # Populate Book 1-1 Chapter 1 artifacts that MUST NOT satisfy Book 2-1 Chapter 1.
    (scans_dir / "1-1").mkdir(parents=True, exist_ok=True)
    (scans_dir / "1-1" / "ch-1.pdf").write_bytes(b"%PDF-1.4")
    (notes_dir / "1-1" / "ch-1").mkdir(parents=True, exist_ok=True)
    _create_dummy_crop(crops_dir / "1-1" / "ch-1" / "你.jpg")

    ref_1_1 = ChapterRef(book="1-1", chapter=1)
    ref_2_1 = ChapterRef(book="2-1", chapter=1)

    assert shared.resolve_book_scan_path(ref_1_1, base_dir=str(scans_dir)) == scans_dir / "1-1" / "ch-1.pdf"
    assert shared.resolve_book_scan_path(ref_2_1, base_dir=str(scans_dir)) == scans_dir / "2-1" / "ch-1.pdf"
    assert not shared.resolve_book_scan_path(ref_2_1, base_dir=str(scans_dir)).exists()

    assert shared.resolve_class_notes_dir(ref_1_1, base_dir=str(notes_dir)) == notes_dir / "1-1" / "ch-1"
    assert shared.resolve_class_notes_dir(ref_2_1, base_dir=str(notes_dir)) == notes_dir / "2-1" / "ch-1"
    assert not shared.resolve_class_notes_dir(ref_2_1, base_dir=str(notes_dir)).exists()

    assert shared.resolve_crops_dir(ref_1_1, base_dir=str(crops_dir)) == crops_dir / "1-1" / "ch-1"
    assert shared.resolve_crops_dir(ref_2_1, base_dir=str(crops_dir)) == crops_dir / "2-1" / "ch-1"
    assert not shared.resolve_crops_dir(ref_2_1, base_dir=str(crops_dir)).exists()

    assert shared.format_logical_jpg_path(ref_1_1, "你") == "crops/1-1/ch-1/你.jpg"
    assert shared.format_logical_jpg_path(ref_2_1, "新") == "crops/2-1/ch-1/新.jpg"
    assert shared.parse_chapter_ref_from_path("book-scans/1-2/ch-8.pdf") == ChapterRef(book="1-2", chapter=8)
    assert shared.parse_chapter_ref_from_path("crops/2-1/ch-3/字.jpg") == ChapterRef(book="2-1", chapter=3)
    assert shared.parse_chapter_ref_from_path("var/1-1/ch-6/字.jpg") is None
    assert shared.parse_chapter_ref_from_path("var/foo/ch-0/字.jpg") is None


def test_discover_and_ambiguity_resolution(tmp_path: Path) -> None:
    """Chapter discovery merges disk/vocab refs cleanly and rejects ambiguous --book omission."""
    vocab_file = tmp_path / "vocabulary.json"
    scans_dir = tmp_path / "scans"
    notes_dir = tmp_path / "notes"
    crops_dir = tmp_path / "crops"
    (scans_dir / "2-1").mkdir(parents=True)
    (scans_dir / "2-1" / "ch-1.pdf").write_bytes(b"%PDF")
    (notes_dir / "1-2" / "ch-6").mkdir(parents=True)
    _create_dummy_crop(crops_dir / "2-1" / "ch-2" / "字.jpg")
    vocab_file.write_text(json.dumps([_make_vocab("你", book="1-1", chapter=1)]), encoding="utf-8")

    discovered = shared.discover_chapter_refs(
        scans_dir=str(scans_dir),
        notes_dir=str(notes_dir),
        crops_dir=str(crops_dir),
        vocab_path=str(vocab_file),
    )
    assert discovered == [
        ChapterRef(book="1-1", chapter=1),
        ChapterRef(book="1-2", chapter=6),
        ChapterRef(book="2-1", chapter=1),
        ChapterRef(book="2-1", chapter=2),
    ]

    assert shared.resolve_chapter_ref(6, known_refs=discovered) == ChapterRef(book="1-2", chapter=6)
    assert shared.resolve_chapter_ref(1, book="2-1", known_refs=discovered) == ChapterRef(book="2-1", chapter=1)
    assert shared.resolve_cli_chapter_ref(
        "2-1:2",
        scans_dir=str(scans_dir),
        notes_dir=str(notes_dir),
        crops_dir=str(crops_dir),
        vocab_path=str(vocab_file),
    ) == ChapterRef(book="2-1", chapter=2)

    with pytest.raises(ValueError, match="Ambiguous chapter 1"):
        shared.resolve_chapter_ref(1, known_refs=discovered)

    with pytest.raises(ValueError, match="Ambiguous chapter 1"):
        shared.resolve_cli_chapter_ref(
            "1",
            scans_dir=str(scans_dir),
            notes_dir=str(notes_dir),
            crops_dir=str(crops_dir),
            vocab_path=str(vocab_file),
        )

    with pytest.raises(ValueError, match="Cannot infer book for chapter 12"):
        shared.resolve_cli_chapter_ref(
            "12",
            scans_dir=str(scans_dir),
            notes_dir=str(notes_dir),
            crops_dir=str(crops_dir),
            vocab_path=str(vocab_file),
        )

    # Override isolation: passing only crops_dir must not scan real workspace scans/notes/vocab/crops.json.
    assert shared.discover_chapter_refs(crops_dir=str(crops_dir)) == [ChapterRef(book="2-1", chapter=2)]
    # Path-hint resolution adopts path book for bare integer chapter and rejects non-digit strings/conflicts.
    assert shared.resolve_path_hint_chapter_ref("1", hint_path=crops_dir / "2-1" / "ch-1") == ChapterRef(
        book="2-1", chapter=1
    )
    with pytest.raises(ValueError, match="Invalid chapter specification"):
        shared.resolve_path_hint_chapter_ref("abc", hint_path=crops_dir / "2-1" / "ch-1")
    with pytest.raises(ValueError, match="Conflicting book arguments"):
        shared.resolve_path_hint_chapter_ref(None, book="1-2", hint_path=crops_dir / "2-1" / "ch-1")


def test_cross_book_duplicate_merge_and_hierarchical_anki(tmp_path: Path) -> None:
    """Duplicate Hanzi across books merges meanings, preserves earliest anchor, and pre-filters Anki tags."""
    vocab_items = [
        _make_vocab(
            "好",
            book="2-1",
            chapter=1,
            pinyin="hào",
            english="to like",
            timestamp="",
            components=["女", "子"],
        ),
        _make_vocab(
            "好",
            book="1-1",
            chapter=1,
            pinyin="hǎo",
            english="good",
            timestamp="2026-01-05",
            jpg_path="crops/1-1/ch-1/好.jpg",
            components=["女"],
        ),
    ]
    merged = shared.merge_duplicate_entries(vocab_items)
    assert merged["book"] == "1-1"
    assert merged["chapter"] == 1
    assert merged["chapter_refs"] == ["1-1:1", "2-1:1"]
    assert merged["english"] == "good / to like"
    assert merged["pinyin"] == "hǎo / hào"
    assert merged["components"] == ["女", "子"]

    # Unlearned occurrence in 2-1:1 (empty timestamp) must NOT inject Book_2-1::Chapter_01 into Anki tags.
    tsv_path = tmp_path / "anki.tsv"
    exported = shared.export_anki_tsv(vocab_items, output_path=str(tsv_path))
    assert exported == 1
    row = tsv_path.read_text(encoding="utf-8").strip().split("\t")
    assert row[0] == "好"
    assert row[3] == "Book_1-1::Chapter_01"

    # Once both chapters are learned (populated timestamps), hierarchical tags span both books.
    vocab_items[0]["timestamp"] = "2026-10-01"
    vocab_out = tmp_path / "vocabulary.json"
    shared.save_vocabulary(vocab_items, auto_export_anki=True, path=str(vocab_out))
    row_both = tsv_path.read_text(encoding="utf-8").strip().split("\t")
    assert row_both[3] == "Book_1-1::Chapter_01 Book_2-1::Chapter_01"


def test_check_status_isolates_books_sharing_chapter_1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """check_status tracks 1-1:chapter_1 and 2-1:chapter_1 independently and rejects ambiguous --chapter 1."""
    scans_dir = tmp_path / "scans"
    notes_dir = tmp_path / "notes"
    crops_dir = tmp_path / "crops"
    crops_json_file = tmp_path / "crops.json"
    vocab_file = tmp_path / "vocabulary.json"
    comp_file = tmp_path / "components.json"
    anki_file = tmp_path / "anki.tsv"
    status_file = tmp_path / "ingestion_status.json"
    readme_file = tmp_path / "README.md"

    (scans_dir / "1-1").mkdir(parents=True)
    (scans_dir / "1-1" / "ch-1.pdf").write_bytes(b"%PDF")
    (notes_dir / "1-1" / "ch-1").mkdir(parents=True)
    (notes_dir / "1-1" / "ch-1" / "ch1.pdf").write_bytes(b"%PDF")
    _create_dummy_crop(crops_dir / "1-1" / "ch-1" / "你.jpg")
    crops_json_file.write_text(
        json.dumps({"1-1:1": {"你": {"file": "你.jpg", "date": "2026-01-05", "source_pdf": "ch1.pdf"}}}),
        encoding="utf-8",
    )
    (crops_dir / "1-1" / "ch-1" / "contact_sheet.png").write_bytes(b"PNG")

    (scans_dir / "2-1").mkdir(parents=True)
    (scans_dir / "2-1" / "ch-1.pdf").write_bytes(b"%PDF")
    vocab_file.write_text(
        json.dumps(
            [
                _make_vocab(
                    "你",
                    book="1-1",
                    chapter=1,
                    timestamp="2026-01-05",
                    jpg_path="crops/1-1/ch-1/你.jpg",
                ),
                _make_vocab("新", book="2-1", chapter=1),
            ]
        ),
        encoding="utf-8",
    )
    comp_file.write_text("[]", encoding="utf-8")
    anki_file.write_text("你\tni3\tyou\tBook_1-1::Chapter_01\n", encoding="utf-8")
    status_file.write_text(
        json.dumps({"summary": {"notion_synced_chapters": [1]}, "chapters": {}}),
        encoding="utf-8",
    )
    readme_file.write_text("", encoding="utf-8")

    monkeypatch.setattr(check_status, "BOOK_SCANS_DIR", str(scans_dir))
    monkeypatch.setattr(check_status, "CLASS_NOTES_DIR", str(notes_dir))
    monkeypatch.setattr(check_status, "CROPS_DIR", str(crops_dir))
    monkeypatch.setattr(check_status, "CROPS_JSON", str(crops_json_file))
    monkeypatch.setattr(check_status, "VOCABULARY_JSON", str(vocab_file))
    monkeypatch.setattr(check_status, "COMPONENTS_JSON", str(comp_file))
    monkeypatch.setattr(check_status, "ANKI_TSV", str(anki_file))
    monkeypatch.setattr(check_status, "STATUS_JSON_PATH", str(status_file))
    monkeypatch.setattr(check_status, "README_PATH", str(readme_file))

    report = check_status.generate_status_report()
    assert report["chapters"]["1-1:chapter_1"]["overall_status"] == "FULLY_INGESTED"
    assert report["chapters"]["2-1:chapter_1"]["overall_status"] == "BOOK_SCAN_FIRST_PENDING_HANDWRITING"
    assert report["chapters"]["2-1:chapter_1"]["tasks"]["B2_handwriting_grid_extraction"]["crop_count"] == 0

    # CLI ambiguity without --book and conflicting --book vs <book>:<ch>, plus clean --book 2-1.
    for bad_args in (
        ["check_status.py", "--check", "--chapter", "1"],
        ["check_status.py", "--check", "--book", "1-1", "--chapter", "2-1:1"],
    ):
        monkeypatch.setattr(sys, "argv", bad_args)
        with pytest.raises(SystemExit) as exc_info:
            check_status.main()
        assert exc_info.value.code != 0

    monkeypatch.setattr(sys, "argv", ["check_status.py", "--check", "--book", "2-1", "--chapter", "1", "--json"])
    check_status.main()
    payload = json.loads(capsys.readouterr().out)
    assert payload["book"] == "2-1"
    assert payload["chapter"] == 1
    assert payload["state"] == "BOOK_SCAN_FIRST_PENDING_HANDWRITING"


def test_reconcile_and_batch_book_scoping_and_zero_backfill(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Reconciliation scopes crops by (book, chapter) and enforces zero-backfill on clean legacy rows."""
    vocab_file = tmp_path / "vocabulary.json"
    comp_file = tmp_path / "components.json"
    crops_dir = tmp_path / "crops"
    crops_json_file = tmp_path / "crops.json"
    existing_db = tmp_path / "existing_db.json"

    _create_dummy_crop(crops_dir / "1-1" / "ch-1" / "你.jpg")
    _create_dummy_crop(crops_dir / "2-1" / "ch-1" / "新.jpg")
    crops_json_file.write_text(
        json.dumps(
            {
                "1-1:1": {"你": {"file": "你.jpg", "date": "2026-01-05", "source_pdf": "ch1.pdf"}},
                "2-1:1": {"新": {"file": "新.jpg", "date": "2026-10-12", "source_pdf": "b2ch1.pdf"}},
            }
        ),
        encoding="utf-8",
    )

    vocab_data = [
        _make_vocab("你", book="1-1", chapter=1, timestamp="2026-01-05", jpg_path="crops/1-1/ch-1/你.jpg"),
        _make_vocab("新", book="2-1", chapter=1, components=["立"]),
    ]
    vocab_file.write_text(json.dumps(vocab_data), encoding="utf-8")
    comp_file.write_text(
        json.dumps(
            [
                {
                    "character": "立",
                    "category": "Radical",
                    "pinyin": "lì",
                    "english": "stand",
                    "stroke_url": "",
                    "components": [],
                }
            ]
        ),
        encoding="utf-8",
    )
    existing_db.write_text(
        json.dumps(
            [
                {
                    "page_id": "11111111-1111-1111-1111-111111111111",
                    "Character": "你",
                    "Pinyin": "zi4",
                    "English": "word",
                    "Part of Speech": ["N"],
                    "Category": "Vocabulary",
                    "Book": "",
                    "Chapter": "1",
                    "date:Timestamp:start": "2026-01-05",
                    "Components": [],
                    "Handwriting": "uploaded",
                }
            ]
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(reconcile_and_batch, "VOCABULARY_JSON", str(vocab_file))
    monkeypatch.setattr(shared, "COMPONENTS_JSON", str(comp_file))
    summary = reconcile_and_batch.reconcile(
        master_list_path=str(vocab_file),
        handwriting_dir=str(crops_dir),
        chapter=1,
        book="2-1",
        crops_json_path=str(crops_json_file),
        output_prefix=str(tmp_path / "payload"),
        existing_db_path=str(existing_db),
    )
    assert summary["tier3_new"] == 1
    assert summary["tier1_new"] == 1
    assert summary["handwriting_batches"] == 1

    tier3_pages = json.loads((tmp_path / "payload_mcp_create_tier3.json").read_text(encoding="utf-8"))["pages"]
    tier1_pages = json.loads((tmp_path / "payload_mcp_create_tier1.json").read_text(encoding="utf-8"))["pages"]
    assert "Book" not in tier3_pages[0]["properties"]
    assert tier1_pages[0]["properties"]["Book"] == "2-1"
    assert tier1_pages[0]["properties"]["Chapter"] == "1"

    updated_vocab = json.loads(vocab_file.read_text(encoding="utf-8"))
    new_entry = next(x for x in updated_vocab if x["character"] == "新")
    assert new_entry["timestamp"] == "2026-10-12"
    assert new_entry["jpg_path"] == "crops/2-1/ch-1/新.jpg"

    # Zero-backfill check: legacy Notion row without Book emits 0 updates when already clean.
    existing_row = json.loads(existing_db.read_text(encoding="utf-8"))[0]
    assert (
        reconcile_and_batch.build_update_calls_for_existing(
            vocab_data[0], existing_row, [], has_new_crop=False, already_has_hw=True
        )
        == []
    )
    dirty_calls = reconcile_and_batch.build_update_calls_for_existing(
        vocab_data[0], existing_row, [], has_new_crop=False, already_has_hw=True, force_update=True
    )
    assert dirty_calls[0]["properties"]["Book"] == "1-1"


def test_audit_database_book_hygiene_and_filtered_views(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Audit accepts clean legacy Ch 1..10 blank-Book cards but rejects blank-Book 2-1, mismatches, and leaks."""
    vocab_file = tmp_path / "vocabulary.json"
    comp_file = tmp_path / "components.json"
    writing_dir = tmp_path / "writing"
    _create_dummy_crop(writing_dir / "2-1" / "ch-1" / "新.jpg")

    vocab_file.write_text(
        json.dumps(
            [
                _make_vocab("你", book="1-1", chapter=1, timestamp="2026-01-05"),
                _make_vocab("新", book="2-1", chapter=1, timestamp="2026-10-12", components=["立"]),
            ]
        ),
        encoding="utf-8",
    )
    comp_file.write_text(
        json.dumps(
            [
                {
                    "character": "立",
                    "category": "Radical",
                    "pinyin": "lì",
                    "english": "stand",
                    "stroke_url": "https://stroke-order.learningweb.moe.edu.tw/searchW.jsp?ID2=1&WORD=%E7%AB%8B",
                    "components": [],
                }
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(audit_database, "VOCABULARY_JSON", str(vocab_file))
    monkeypatch.setattr(audit_database, "COMPONENTS_JSON", str(comp_file))
    monkeypatch.setattr(audit_database, "CROPS_DIR", str(writing_dir))

    # Clean legacy Ch 1 (blank Book) + properly tagged Book 2-1 Ch 1 + clean derivative -> PASS.
    clean_rows: list[dict[str, Any]] = [
        {
            "id": "11111111-1111-1111-1111-111111111111",
            "Character": "你",
            "Pinyin": "nǐ",
            "English": "you",
            "Category": "Vocabulary",
            "Book": "",
            "Chapter": "1",
            "Timestamp": "2026-01-05",
            "Components": [],
            "Handwriting": "yes",
        },
        {
            "id": "22222222-2222-2222-2222-222222222222",
            "Character": "新",
            "Pinyin": "xīn",
            "English": "new",
            "Category": "Vocabulary",
            "Book": "2-1",
            "Chapter": "1",
            "Timestamp": "2026-10-12",
            "Components": ["33333333-3333-3333-3333-333333333333"],
            "Handwriting": "yes",
        },
        {
            "id": "33333333-3333-3333-3333-333333333333",
            "Character": "立",
            "Pinyin": "lì",
            "English": "stand",
            "Category": "Radical",
            "Book": "",
            "Chapter": None,
            "Stroke Order": "https://stroke-order.learningweb.moe.edu.tw/searchW.jsp?ID2=1&WORD=%E7%AB%8B",
            "Timestamp": None,
            "Components": [],
            "Handwriting": None,
        },
    ]
    clean_report = audit_database.audit_rows(
        clean_rows,
        handwriting_dir=str(writing_dir),
        filtered_rows_data=[clean_rows[1]],
        target_chapter=1,
        target_book="2-1",
    )
    assert clean_report["passed"] is True, f"Unexpected audit failure: {clean_report['failed_reasons']}"

    # Blank-Book Book 2-1 syllabus card, Book mismatch on 你, derivative with Book, and leaked filtered row -> FAIL.
    bad_rows = [
        {**clean_rows[0], "Book": "2-1"},
        {**clean_rows[1], "Book": ""},
        {**clean_rows[2], "Book": "2-1"},
    ]
    bad_report = audit_database.audit_rows(
        bad_rows,
        filtered_rows_data=[bad_rows[0]],
        target_chapter=1,
        target_book="2-1",
    )
    assert bad_report["passed"] is False
    assert bad_report["book_mismatch"] == ["你: notion Book='2-1' vs local='1-1'"]
    assert bad_report["syllabus_missing_book"] == ["新"]
    assert bad_report["derivatives_with_book"] == ["立"]
    assert bad_report["index_desync_missing_from_filtered_view"] is not None


def test_quiz_lookup_contact_sheet_and_pre_notion_audit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Quiz lookup, output PDF rendering, contact sheet resolution, and pre_notion_audit honor composite refs."""
    vocab_file = tmp_path / "vocabulary.json"
    comp_file = tmp_path / "components.json"
    dict_file = tmp_path / "dictionary.jsonl"
    quizes_dir = tmp_path / "quizes"

    _create_dummy_crop(tmp_path / "crops" / "1-1" / "ch-1" / "好.jpg")
    _create_dummy_crop(tmp_path / "crops" / "2-1" / "ch-1" / "好.jpg")
    _create_dummy_crop(tmp_path / "crops" / "2-1" / "ch-2" / "新.jpg")
    crops_dir = tmp_path / "crops"

    vocab_data = [
        _make_vocab(
            "好",
            book="1-1",
            chapter=1,
            pinyin="hǎo",
            english="good",
            timestamp="2026-01-05",
            jpg_path="crops/1-1/ch-1/好.jpg",
        ),
        _make_vocab(
            "好",
            book="2-1",
            chapter=1,
            pinyin="hào",
            english="to like",
            timestamp="2026-10-01",
            jpg_path="crops/2-1/ch-1/好.jpg",
        ),
        _make_vocab(
            "新",
            book="2-1",
            chapter=2,
            pinyin="xīn",
            english="new",
            timestamp="2026-10-08",
            jpg_path="crops/2-1/ch-2/新.jpg",
        ),
    ]
    vocab_file.write_text(json.dumps(vocab_data), encoding="utf-8")
    comp_file.write_text("[]", encoding="utf-8")
    dict_file.write_text(
        "\n".join(
            [
                json.dumps({"character": "好", "matches": [[0]] * 6}),
                json.dumps({"character": "新", "matches": [[0]] * 13}),
            ]
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(lookup_quiz_words, "VOCABULARY_JSON", str(vocab_file))
    monkeypatch.setattr(lookup_quiz_words, "COMPONENTS_JSON", str(comp_file))
    monkeypatch.setattr(lookup_quiz_words, "DICTIONARY_JSONL", str(dict_file))
    monkeypatch.setattr(shared, "MEDIA_ROOT", str(tmp_path))
    monkeypatch.setattr(shared, "WORKSPACE_ROOT", str(tmp_path))
    monkeypatch.setattr(generate_quiz_pdf, "QUIZES_DIR", str(quizes_dir))
    monkeypatch.setattr(generate_quiz_pdf, "WORKSPACE_ROOT", str(tmp_path))

    spec = lookup_quiz_words.lookup_words(chapter=1, book="2-1", words=["好"], known_up_to="2-1:1")
    assert spec["book"] == "2-1"
    assert spec["chapter"] == 1
    assert spec["rows"][0]["eng"] == "to like"
    assert spec["rows"][0]["crop_path"] == "crops/2-1/ch-1/好.jpg"
    assert spec["rows"][0]["crop_exists"] is True
    assert spec["known_vocab_context"]["total_known_words"] == 2
    assert "好" in spec["known_vocab_context"]["known_characters_in_quiz"]
    assert spec["known_vocab_context"]["known_ceiling_book"] == "2-1"

    with pytest.raises(ValueError, match="Ambiguous chapter 1"):
        lookup_quiz_words.lookup_words(chapter=1, words=["好"])

    spec_file = tmp_path / "quiz_spec.json"
    spec["rows"][0]["group"] = "Core"
    spec["rows"][0]["hook"] = "woman child"
    spec_file.write_text(json.dumps(spec), encoding="utf-8")
    monkeypatch.setattr(
        sys,
        "argv",
        ["generate_quiz_pdf.py", "--spec", str(spec_file), "--out", "quizes/2-1 chapter 1 quiz 1.pdf"],
    )
    generate_quiz_pdf.main()
    assert (quizes_dir / "2-1 chapter 1 quiz 1.pdf").exists()

    monkeypatch.setattr(render_contact_sheet, "VOCABULARY_JSON", str(vocab_file))
    monkeypatch.setattr(render_contact_sheet, "CROPS_DIR", str(crops_dir))
    sheet = render_contact_sheet.render_chapter_contact_sheet(
        chapter="2-1:1",
        input_dir=str(crops_dir / "2-1" / "ch-1"),
        output_path=str(crops_dir / "2-1" / "ch-1" / "contact_sheet.png"),
        cols=2,
    )
    assert sheet.exists()

    monkeypatch.setattr(shared, "VOCABULARY_JSON", str(vocab_file))
    monkeypatch.setattr(shared, "CROPS_DIR", str(crops_dir))
    monkeypatch.setattr(shared, "BOOK_SCANS_DIR", str(tmp_path / "scans"))
    monkeypatch.setattr(shared, "CLASS_NOTES_DIR", str(tmp_path / "notes"))
    with pytest.raises(ValueError, match="Ambiguous chapter 1"):
        pre_notion_audit.run_pre_notion_audit(1, verify_golden=False, generate_contact_sheet=False)


def test_notion_status_page_and_extract_book_vocab_multi_book(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Notion status payloads key by (Book, Chapter) across books and extract_book_vocab honors book."""
    vocab_file = tmp_path / "vocabulary.json"
    comp_file = tmp_path / "components.json"
    writing_dir = tmp_path / "crops"
    status_file = tmp_path / "ingestion_status.json"
    anki_file = tmp_path / "anki.tsv"

    _create_dummy_crop(writing_dir / "1-1" / "ch-1" / "好.jpg")
    _create_dummy_crop(writing_dir / "2-1" / "ch-1" / "好.jpg")
    _create_dummy_crop(writing_dir / "2-1" / "ch-2" / "新.jpg")
    vocab_file.write_text(
        json.dumps(
            [
                _make_vocab("好", book="1-1", chapter=1, timestamp="2026-01-05"),
                _make_vocab("好", book="2-1", chapter=1, timestamp="2026-10-01"),
                _make_vocab("新", book="2-1", chapter=2, timestamp="2026-10-08"),
            ]
        ),
        encoding="utf-8",
    )
    comp_file.write_text("[]", encoding="utf-8")
    anki_file.write_text("好\thao3\tgood\tBook_1-1::Chapter_01\n", encoding="utf-8")

    monkeypatch.setattr(update_notion_status_page, "VOCABULARY_JSON", str(vocab_file))
    monkeypatch.setattr(update_notion_status_page, "COMPONENTS_JSON", str(comp_file))
    monkeypatch.setattr(update_notion_status_page, "CROPS_DIR", str(writing_dir))
    monkeypatch.setattr(update_notion_status_page, "STATUS_JSON_PATH", str(status_file))
    monkeypatch.setattr(update_notion_status_page, "ANKI_TSV", str(anki_file))
    status_file.write_text(
        json.dumps(
            {
                "version": "2.0.0",
                "last_updated": "2026-10-12T00:00:00Z",
                "summary": {
                    "total_chapters_tracked": 2,
                    "chapters": [{"book": "1-1", "chapter": 1}, {"book": "2-1", "chapter": 1}],
                    "notion_synced_chapters": [{"book": "1-1", "chapter": 1}],
                    "total_vocabulary_items": 3,
                    "syllabus_vocabulary_items": 3,
                    "unlearned_derivatives_items": 0,
                    "anki_export_present": True,
                },
                "chapters": {
                    "1-1:chapter_1": {
                        "book": "1-1",
                        "chapter": 1,
                        "overall_status": "FULLY_INGESTED",
                        "tasks": {
                            "A1_book_scan_deposit": {"status": "COMPLETED", "details": "ok"},
                            "A2_book_vocab_extraction": {"status": "COMPLETED", "details": "ok", "count": 1},
                            "B1_class_notes_deposit": {"status": "COMPLETED", "details": "ok"},
                            "B2_handwriting_grid_extraction": {"status": "COMPLETED", "details": "ok", "crop_count": 1},
                            "C1_reconciliation_and_timestamps": {
                                "status": "COMPLETED",
                                "details": "ok",
                                "timestamps_populated": 1,
                                "total_vocab": 1,
                            },
                            "D1_notion_sync": {"status": "COMPLETED", "details": "ok"},
                            "C2_anki_export": {"status": "COMPLETED", "details": "ok"},
                        },
                    },
                    "2-1:chapter_1": {
                        "book": "2-1",
                        "chapter": 1,
                        "overall_status": "READY_FOR_SYNC",
                        "tasks": {
                            "A1_book_scan_deposit": {"status": "COMPLETED", "details": "ok"},
                            "A2_book_vocab_extraction": {"status": "COMPLETED", "details": "ok", "count": 1},
                            "B1_class_notes_deposit": {"status": "COMPLETED", "details": "ok"},
                            "B2_handwriting_grid_extraction": {"status": "COMPLETED", "details": "ok", "crop_count": 1},
                            "C1_reconciliation_and_timestamps": {
                                "status": "COMPLETED",
                                "details": "ok",
                                "timestamps_populated": 1,
                                "total_vocab": 1,
                            },
                            "D1_notion_sync": {"status": "READY", "details": "ok"},
                            "C2_anki_export": {"status": "COMPLETED", "details": "ok"},
                        },
                    },
                },
            }
        ),
        encoding="utf-8",
    )

    metrics = update_notion_status_page.collect_metrics()
    assert metrics["total_crops"] == 3
    db_payloads = update_notion_status_page.build_status_db_payloads(
        metrics["chapters_data"],
        existing_rows=[{"id": "row-1-1-ch1", "Chapter": "Chapter 1", "Book": "1-1"}],
    )
    assert len(db_payloads["updates"]) == 1
    assert db_payloads["create"] is not None
    assert len(db_payloads["create"]["pages"]) == 1
    assert db_payloads["updates"][0]["page_id"] == "row-1-1-ch1"
    assert db_payloads["create"]["pages"][0]["properties"]["Book"] == "2-1"

    md_text = update_notion_status_page.build_notion_markdown(metrics)
    assert "Book 2-1" in md_text

    item = extract_book_vocab.format_vocab_item(
        chapter=1, category="Vocabulary", character="新", pinyin="xīn", english="new", book="2-1"
    )
    assert item["book"] == "2-1"
    with pytest.raises(ValueError, match="Explicit book is required"):
        extract_book_vocab.format_vocab_item(
            chapter=15, category="Vocabulary", character="超", pinyin="chāo", english="exceed"
        )


def test_pipeline_paths_isolation_and_dynamic_status_fallback(tmp_path: Path) -> None:
    """PipelinePaths isolates discovery/status/lookup/metrics from live workspace and avoids stale Ch 1-9 counts."""
    paths = shared.PipelinePaths.from_roots(tmp_path)
    shared.write_json(
        paths.vocabulary_json,
        [
            _make_vocab(
                "好",
                book="2-1",
                chapter=1,
                pinyin="hǎo",
                english="good",
                timestamp="2026-10-01",
                jpg_path="crops/2-1/ch-1/好.jpg",
            ),
        ],
    )
    shared.write_json(
        paths.components_json,
        [
            {
                "character": "女",
                "category": "Radical",
                "pinyin": "nǚ",
                "english": "woman",
                "stroke_url": "https://example.com",
                "components": [],
            }
        ],
    )
    _create_dummy_crop(paths.crops_dir / "2-1" / "ch-1" / "好.jpg")
    paths.anki_tsv.write_text("好\thao3\tgood\tBook_2-1::Chapter_01\n", encoding="utf-8")

    assert shared.discover_chapter_refs(paths=paths) == [ChapterRef(book="2-1", chapter=1)]
    with pytest.raises(ValueError, match="Cannot infer book for chapter 12"):
        shared.resolve_cli_chapter_ref("12", paths=paths)

    report = check_status.generate_status_report(paths=paths)
    assert list(report["chapters"].keys()) == ["2-1:chapter_1"]
    assert report["summary"]["syllabus_vocabulary_items"] == 1

    spec = lookup_quiz_words.lookup_words(chapter=1, book="2-1", words=["好"], paths=paths)
    assert spec["rows"][0]["crop_exists"] is True

    metrics = update_notion_status_page.collect_metrics(paths=paths)
    assert metrics["total_live_cards"] == 2
    assert metrics["syllabus_cards"] == 1
    assert metrics["derivative_cards"] == 1
    assert metrics["cards_with_hw"] == 1
