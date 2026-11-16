"""Mathematical documentation parity tests between root README.md, status JSON, and local data stores."""

from __future__ import annotations

import json
import re
from pathlib import Path

from src.models import ChapterRef, IngestionStatusReport
from src.shared import ANKI_TSV, COMPONENTS_JSON, STATUS_JSON_PATH, VOCABULARY_JSON, WORKSPACE_ROOT

ROOT = Path(WORKSPACE_ROOT)


def _load_ground_truth() -> tuple[list[dict[str, object]], list[dict[str, object]], int, list[ChapterRef]]:
    vocab = json.loads(Path(VOCABULARY_JSON).read_text(encoding="utf-8"))
    comps = json.loads(Path(COMPONENTS_JSON).read_text(encoding="utf-8"))
    report = IngestionStatusReport.model_validate(json.loads(Path(STATUS_JSON_PATH).read_text(encoding="utf-8")))
    anki_rows = [line for line in Path(ANKI_TSV).read_text(encoding="utf-8").splitlines() if line.strip()]
    return vocab, comps, len(anki_rows), report.summary.notion_synced_chapters


def test_root_readme_badges_and_verified_totals() -> None:
    vocab, comps, anki_count, synced_chapters = _load_ground_truth()
    readme_text = (ROOT / "README.md").read_text(encoding="utf-8")

    ingested_badge = re.search(r"Chapters-(\d+)%20%2F%20(\d+)%20Ingested", readme_text)
    assert ingested_badge is not None, "Missing Chapters Ingested badge in README.md"
    assert int(ingested_badge.group(1)) == len(synced_chapters)

    anki_badge = re.search(r"Anki_Deck-(\d+)%20Cards", readme_text)
    assert anki_badge is not None, "Missing Active Flashcards badge in README.md"
    assert int(anki_badge.group(1)) == anki_count

    vocab_badge = re.search(r"Vocabulary-(\d+)%20Words", readme_text)
    assert vocab_badge is not None, "Missing Vocabulary Master badge in README.md"
    assert int(vocab_badge.group(1)) == len(vocab)

    comp_badge = re.search(r"Building_Blocks-(\d+)%20Items", readme_text)
    assert comp_badge is not None, "Missing Building Blocks badge in README.md"
    assert int(comp_badge.group(1)) == len(comps)

    totals_match = re.search(
        r"\*\*(\d+)\s*/\s*\d+\*\*\s+chapters fully ingested,\s+\*\*(\d+)\*\*\s+syllabus vocabulary items.*?"
        r"\*\*(\d+)\*\*\s+building-block derivatives.*?\*\*(\d+)\*\*\s+unique Anki flashcards",
        readme_text,
    )
    assert totals_match is not None, "Missing Verified Totals bullet in README.md"
    assert int(totals_match.group(1)) == len(synced_chapters)
    assert int(totals_match.group(2)) == len(vocab)
    assert int(totals_match.group(3)) == len(comps)
    assert int(totals_match.group(4)) == anki_count


def test_root_readme_chapter_matrix_parity() -> None:
    vocab, _, anki_count, synced_chapters = _load_ground_truth()
    readme_text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "Track E" not in readme_text

    row_pattern = re.compile(
        r"^\|\s*([^|\s]+)\s*\|\s*\*\*Chapter\s+(\d+)\*\*\s*\|\s*`([^`]+)`\s*\|\s*✅\s*\|\s*"
        r"✅\s*\((\d+)\s+words\)\s*\|\s*✅\s*\((\d+)\s+notes\)\s*\|\s*"
        r"✅\s*\((\d+)\s+crops\)\s*\|\s*✅\s*\((\d+)/(\d+)\s+dates\)\s*\|\s*"
        r"✅\s*\((\d+)\s+exported\)\s*\|\s*✅\s*\|$",
        re.MULTILINE,
    )
    found_chapters: dict[ChapterRef, tuple[str, int, int, int, int, int]] = {}
    for match in row_pattern.finditer(readme_text):
        ref = ChapterRef(book=match.group(1), chapter=int(match.group(2)))
        found_chapters[ref] = (
            match.group(3),
            int(match.group(4)),
            int(match.group(5)),
            int(match.group(7)),
            int(match.group(8)),
            int(match.group(9)),
        )

    assert sorted(found_chapters.keys()) == sorted(synced_chapters)
    for ref in synced_chapters:
        expected_cnt = sum(
            1 for it in vocab if it.get("book") == ref.book and it.get("chapter") == ref.chapter and it.get("timestamp")
        )
        state, v_cnt, n_cnt, dated_cnt, total_cnt, anki_cnt = found_chapters[ref]
        assert state == "FULLY_INGESTED"
        assert v_cnt == expected_cnt
        assert n_cnt >= 1
        assert dated_cnt == expected_cnt
        assert total_cnt == expected_cnt
        assert anki_cnt == expected_cnt

    note_match = re.search(
        r"`data/anki\.tsv` exports \*\*(\d+)\*\* unique Hanzi cards from \*\*(\d+)\*\* syllabus items",
        readme_text,
    )
    assert note_match is not None, "Missing Data Integrity Notes in README.md"
    assert int(note_match.group(1)) == anki_count
    assert int(note_match.group(2)) == len(vocab)


def test_retired_docs_absent_and_status_json_synced() -> None:
    vocab, comps, _, _ = _load_ground_truth()
    assert not (ROOT / "status" / "README.md").exists()
    assert not (ROOT / "status" / "ledger.json").exists()
    assert not (ROOT / "status").exists()
    assert (ROOT / "ingestion_status.json").exists()
    assert not (ROOT / "TODO.md").exists()
    assert not (ROOT / "requirements.txt").exists()

    readme_text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "status/ledger.json" not in readme_text
    assert "status/ingestion_status.json" not in readme_text
    assert not re.search(r"components\.json\s+#\s+\d+\s+unlearned building blocks", readme_text)

    status_data = json.loads(Path(STATUS_JSON_PATH).read_text(encoding="utf-8"))
    for ch_data in status_data["chapters"].values():
        ch_book = re.escape(str(ch_data["book"]))
        ch_num = int(ch_data["chapter"])
        ch_state = re.escape(str(ch_data["overall_status"]))
        assert re.search(
            rf"^\|\s*{ch_book}\s*\|\s*\*\*Chapter\s+{ch_num}\*\*\s*\|\s*`{ch_state}`",
            readme_text,
            re.MULTILINE,
        )
    summary = status_data["summary"]
    assert summary["syllabus_vocabulary_items"] == len(vocab)
    assert summary["unlearned_derivatives_items"] == len(comps)
    for ch_data in status_data["chapters"].values():
        tasks = ch_data["tasks"]
        assert "C2_anki_export" in tasks
        assert "E1_anki_export" not in tasks
