"""Mathematical documentation parity tests between README.md, status/README.md, and local data stores."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from src.models import Ledger
from src.shared import ANKI_TSV, COMPONENTS_JSON, LEDGER_JSON, STATUS_DIR, VOCABULARY_JSON, WORKSPACE_ROOT

ROOT = Path(WORKSPACE_ROOT)


def _load_ground_truth() -> tuple[list[dict[str, Any]], list[dict[str, Any]], int, list[int]]:
    vocab: list[dict[str, Any]] = json.loads(Path(VOCABULARY_JSON).read_text(encoding="utf-8"))
    comps: list[dict[str, Any]] = json.loads(Path(COMPONENTS_JSON).read_text(encoding="utf-8"))
    anki_rows = [line for line in Path(ANKI_TSV).read_text(encoding="utf-8").splitlines() if line.strip()]
    ledger = Ledger.model_validate_json(Path(LEDGER_JSON).read_text(encoding="utf-8"))
    return vocab, comps, len(anki_rows), ledger.notion_synced_chapters


def test_root_readme_badges_and_layout_comment_counts() -> None:
    vocab, comps, anki_count, synced_chapters = _load_ground_truth()
    readme_text = (ROOT / "README.md").read_text(encoding="utf-8")

    chap_badge = re.search(r"Chapters-(\d+)%20%2F%20\d+%20Ingested", readme_text)
    assert chap_badge is not None, "Missing Ingested Chapters badge in README.md"
    assert int(chap_badge.group(1)) == len(synced_chapters)

    anki_badge = re.search(r"Anki_Deck-(\d+)%20Cards", readme_text)
    assert anki_badge is not None, "Missing Active Flashcards badge in README.md"
    assert int(anki_badge.group(1)) == anki_count

    vocab_badge = re.search(r"Vocabulary-(\d+)%20Words", readme_text)
    assert vocab_badge is not None, "Missing Syllabus Vocabulary badge in README.md"
    assert int(vocab_badge.group(1)) == len(vocab)

    vocab_comment = re.search(r"vocabulary\.json\s+#\s+(\d+)\s+syllabus items", readme_text)
    assert vocab_comment is not None, "Missing vocabulary.json comment count in README.md"
    assert int(vocab_comment.group(1)) == len(vocab)

    comp_comment = re.search(r"components\.json\s+#\s+(\d+)\s+unlearned building blocks", readme_text)
    assert comp_comment is not None, "Missing components.json comment count in README.md"
    assert int(comp_comment.group(1)) == len(comps)


def test_root_readme_chapter_matrix_parity() -> None:
    vocab, _, _, synced_chapters = _load_ground_truth()
    readme_text = (ROOT / "README.md").read_text(encoding="utf-8")

    row_pattern = re.compile(
        r"\|\s*\*\*Chapter\s+(\d+)\*\*\s*\|\s*`([^`]+)`\s*\|\s*✅\s+(\d+)\s*\|"
        r"[^|]+\|[^|]+\|\s*✅\s+(\d+)/(\d+)\s*\|\s*✅\s*\|\s*✅\s+(\d+)\s*\|"
    )
    found_chapters: dict[int, tuple[str, int, int, int, int]] = {}
    for match in row_pattern.finditer(readme_text):
        ch = int(match.group(1))
        found_chapters[ch] = (
            match.group(2),
            int(match.group(3)),
            int(match.group(4)),
            int(match.group(5)),
            int(match.group(6)),
        )

    assert sorted(found_chapters.keys()) == sorted(synced_chapters)
    for ch in synced_chapters:
        ch_vocab = [it for it in vocab if it.get("chapter") == ch]
        expected_cnt = len(ch_vocab)
        expected_dated = len([it for it in ch_vocab if str(it.get("timestamp") or "").strip()])
        state, v_cnt, dated_cnt, total_cnt, anki_cnt = found_chapters[ch]
        assert state == "FULLY_INGESTED"
        assert v_cnt == expected_cnt
        assert dated_cnt == expected_dated
        assert total_cnt == expected_cnt
        assert anki_cnt == expected_cnt


def test_status_readme_matrix_and_narrative_parity() -> None:
    vocab, _, anki_count, synced_chapters = _load_ground_truth()
    status_readme = (Path(STATUS_DIR) / "README.md").read_text(encoding="utf-8")

    row_pattern = re.compile(
        r"\|\s*\*\*Chapter\s+(\d+)\*\*\s*\|\s*`FULLY_INGESTED`\s*\|\s*✅\s*\|\s*✅\s*\((\d+)\s+words\)\s*\|"
        r"[^|]+\|[^|]+\|\s*✅\s*\((\d+)/(\d+)\s+dates\)\s*\|\s*✅\s*\|\s*✅\s*\((\d+)\s+exported\)\s*\|"
    )
    found_chapters: dict[int, tuple[int, int, int, int]] = {}
    for match in row_pattern.finditer(status_readme):
        ch = int(match.group(1))
        found_chapters[ch] = (
            int(match.group(2)),
            int(match.group(3)),
            int(match.group(4)),
            int(match.group(5)),
        )

    assert sorted(found_chapters.keys()) == sorted(synced_chapters)
    for ch in synced_chapters:
        expected_cnt = len([it for it in vocab if it.get("chapter") == ch])
        v_cnt, d_cnt, t_cnt, a_cnt = found_chapters[ch]
        assert v_cnt == expected_cnt
        assert d_cnt == expected_cnt
        assert t_cnt == expected_cnt
        assert a_cnt == expected_cnt

    max_synced = max(synced_chapters)
    header_match = re.search(r"Chapters 1–(\d+) Fully Ingested", status_readme)
    assert header_match is not None
    assert int(header_match.group(1)) == max_synced

    anki_note_match = re.search(r"\((\d+) total active cards across Ch 1–(\d+)", status_readme)
    assert anki_note_match is not None
    assert int(anki_note_match.group(1)) == anki_count
    assert int(anki_note_match.group(2)) == max_synced
