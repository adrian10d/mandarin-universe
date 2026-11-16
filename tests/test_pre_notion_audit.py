"""Tests for contact-sheet rendering, lazy CJK font lookup, golden oracle checks, and pre-Notion audits."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from src import check_status, extract_handwriting, pre_notion_audit, render_contact_sheet, shared


def _make_synthetic_chapter(
    tmp_path: Path,
    chapter: int = 8,
    chars: list[tuple[str, int, int]] | None = None,
) -> tuple[Path, Path]:
    book = "1-1" if chapter <= 5 else "1-2"
    chapter_dir = tmp_path / "crops" / book / f"ch-{chapter}"
    chapter_dir.mkdir(parents=True, exist_ok=True)
    specs = chars or [("學", 295, 380), ("甜點", 550, 380), ("我_1", 295, 380)]
    manifest: dict[str, Any] = {}
    for name, width, height in specs:
        img = Image.new("RGB", (width, height), color=(245, 245, 245))
        img.save(chapter_dir / f"{name}.jpg", format="JPEG")
        manifest[name] = {
            "file": f"{name}.jpg",
            "date": "2026-10-13",
            "source_pdf": "Note Oct 13, 2026.pdf",
            "char_count": max(1, len(name.split("_", maxsplit=1)[0])),
        }
    (chapter_dir / "page_1.jpg").write_bytes(b"ignored")
    (chapter_dir / "test_scratch.jpg").write_bytes(b"ignored")
    (tmp_path / "crops.json").write_text(
        json.dumps({f"{book}:{chapter}": manifest}, ensure_ascii=False),
        encoding="utf-8",
    )

    vocab_path = tmp_path / "vocabulary.json"
    vocab_path.write_text(
        json.dumps(
            [
                {"character": "學", "pinyin": "xué", "english": "study", "chapter": chapter, "category": "Vocabulary"},
                {
                    "character": "甜點",
                    "pinyin": "tiándiǎn",
                    "english": "dessert",
                    "chapter": 1,
                    "category": "Vocabulary",
                },
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return chapter_dir, vocab_path


def test_compute_inner_inset_and_discover_crops(tmp_path: Path) -> None:
    assert render_contact_sheet.compute_inner_inset(380) == 55
    assert render_contact_sheet.compute_inner_inset(380, raw_box_height=440) == 46
    assert render_contact_sheet.compute_inner_inset(380, raw_box_height=-140, pad_px=70) == 0

    missing_dir = tmp_path / "does-not-exist"
    assert render_contact_sheet.discover_crop_files(missing_dir) == []

    chapter_dir, _ = _make_synthetic_chapter(tmp_path)
    crops = render_contact_sheet.discover_crop_files(chapter_dir)
    assert [c.name for c in crops] == ["學.jpg", "我_1.jpg", "甜點.jpg"]


def test_render_contact_sheet_guides_labels_and_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    chapter_dir, vocab_path = _make_synthetic_chapter(tmp_path, chapter=8)
    out_png = render_contact_sheet.render_chapter_contact_sheet(
        input_dir=chapter_dir,
        vocab_path=vocab_path,
        cols=2,
    )
    assert out_png == chapter_dir / "contact_sheet.png"
    assert out_png.is_file()

    with Image.open(out_png) as img:
        assert img.format == "PNG"
        ox = render_contact_sheet.TILE_PAD
        oy = render_contact_sheet.TILE_PAD + render_contact_sheet.HEADER_H
        assert img.getpixel((ox, oy)) == render_contact_sheet.OUTER_BORDER_COLOR
        inset = render_contact_sheet.compute_inner_inset(380)
        assert img.getpixel((ox + inset, oy + inset)) == render_contact_sheet.INNER_GUIDE_COLOR

    assert len(render_contact_sheet.discover_crop_files(chapter_dir)) == 3

    with pytest.raises(ValueError, match="cols"):
        render_contact_sheet.render_chapter_contact_sheet(input_dir=chapter_dir, cols=0)
    with pytest.raises(ValueError, match="Either chapter"):
        render_contact_sheet.render_chapter_contact_sheet()
    with pytest.raises(ValueError, match=r"\.png"):
        render_contact_sheet.render_chapter_contact_sheet(
            input_dir=chapter_dir,
            output_path=chapter_dir / "bad.jpg",
        )
    empty_dir = tmp_path / "empty_ch"
    empty_dir.mkdir()
    with pytest.raises(FileNotFoundError):
        render_contact_sheet.render_chapter_contact_sheet(input_dir=empty_dir)

    monkeypatch.setattr(render_contact_sheet, "resolve_cjk_ttf", lambda: "/nonexistent/missing_font.ttf")
    fallback_sheet = render_contact_sheet.render_chapter_contact_sheet(
        input_dir=chapter_dir,
        vocab_path=tmp_path / "none.json",
    )
    assert fallback_sheet.is_file()


def test_render_contact_sheet_cli_and_extract_hook(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    chapter_dir, _ = _make_synthetic_chapter(tmp_path, chapter=9)
    out_custom = tmp_path / "custom_sheet.png"
    monkeypatch.setattr(
        sys,
        "argv",
        ["render_contact_sheet", "--input-dir", str(chapter_dir), "--out", str(out_custom), "--cols", "3"],
    )
    render_contact_sheet.main()
    assert out_custom.is_file()
    assert "Rendered contact sheet:" in capsys.readouterr().out

    monkeypatch.setattr(sys, "argv", ["render_contact_sheet"])
    with pytest.raises(SystemExit):
        render_contact_sheet.main()

    assert hasattr(extract_handwriting, "process_pdf")


def test_resolve_cjk_ttf_branches_and_lazy_matplotlib(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    custom_ttf = tmp_path / "custom_cjk.ttf"
    custom_ttf.write_bytes(b"ttf-bytes")
    monkeypatch.setenv("MANDARIN_CJK_FONT", str(custom_ttf))
    assert shared.resolve_cjk_ttf() == str(custom_ttf)

    monkeypatch.setenv("MANDARIN_CJK_FONT", str(tmp_path / "missing.ttf"))
    direct_ttf = tmp_path / "direct.ttf"
    direct_ttf.write_bytes(b"ttf-bytes")
    monkeypatch.setattr(shared, "_CJK_FONT_CANDIDATES", ((str(direct_ttf), None, None),))
    assert shared.resolve_cjk_ttf() == str(direct_ttf)

    ttc_dummy = tmp_path / "dummy.ttc"
    ttc_dummy.write_bytes(b"dummy")
    cached_ttf = tmp_path / "cached_out.ttf"
    cached_ttf.write_bytes(b"cached")
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(shared, "_CJK_FONT_CANDIDATES", ((str(ttc_dummy), 0, "cached_out.ttf"),))
    assert shared.resolve_cjk_ttf() == str(cached_ttf)

    monkeypatch.setattr(shared, "_CJK_FONT_CANDIDATES", ())
    fallback_path = shared.resolve_cjk_ttf()
    assert fallback_path.endswith((".ttf", ".ttc", ".otf"))

    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys, src.pre_notion_audit, src.render_contact_sheet; assert 'matplotlib' not in sys.modules",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_verify_golden_oracle_counts_and_mismatches(tmp_path: Path) -> None:
    vocab_path = tmp_path / "vocab.json"
    vocab_path.write_text(
        json.dumps(
            [
                {
                    "book": "1-1",
                    "chapter": 1,
                    "character": "你",
                    "pinyin": "nǐ",
                    "english": "you",
                    "category": "Vocabulary",
                    "timestamp": "2026-09-10",
                }
            ]
        ),
        encoding="utf-8",
    )
    comps_path = tmp_path / "comps.json"
    comps_path.write_text(json.dumps([{"character": "亻"}]), encoding="utf-8")
    anki_path = tmp_path / "anki.tsv"
    anki_bytes = "你\tni3\tyou\tBook_1-1::Chapter_01\n".encode()
    anki_path.write_bytes(anki_bytes)
    status_path = tmp_path / "ingestion_status.json"
    summary_base = {
        "total_chapters_tracked": 1,
        "chapters": [{"book": "1-1", "chapter": 1}],
        "notion_synced_chapters": [{"book": "1-1", "chapter": 1}],
        "total_vocabulary_items": 1,
        "syllabus_vocabulary_items": 1,
        "unlearned_derivatives_items": 0,
        "anki_export_present": True,
    }
    status_path.write_text(
        json.dumps({"version": "2.0.0", "last_updated": "now", "summary": summary_base, "chapters": {}}),
        encoding="utf-8",
    )
    golden_path = tmp_path / "golden.json"
    golden_path.write_text(
        json.dumps(
            {
                "graduated_chapters": ["1-1:1"],
                "chapter_vocabulary_counts": {"1-1:chapter_1": 1},
                "components_count": 1,
                "anki_tsv_row_count": 1,
                "anki_tsv_sha256": hashlib.sha256(anki_bytes).hexdigest(),
            },
        ),
        encoding="utf-8",
    )

    ok_res = pre_notion_audit.verify_golden_oracle(
        golden_path=golden_path,
        vocab_path=vocab_path,
        components_path=comps_path,
        anki_path=anki_path,
        status_path=status_path,
        run_pytest=False,
    )
    assert ok_res == {"ok": True, "graduated_chapters": ["1-1:1"], "errors": []}
    assert not pre_notion_audit.verify_golden_oracle(golden_path=tmp_path / "missing.json", run_pytest=False)["ok"]

    vocab_path.write_text(json.dumps([]), encoding="utf-8")
    comps_path.write_text(json.dumps([]), encoding="utf-8")
    anki_path.write_bytes(b"bad\trows\there\tChapter_1\n\n\n")
    status_path.write_text(
        json.dumps(
            {
                "version": "2.0.0",
                "last_updated": "now",
                "summary": {**summary_base, "notion_synced_chapters": []},
                "chapters": {},
            }
        ),
        encoding="utf-8",
    )
    mismatch_res = pre_notion_audit.verify_golden_oracle(
        golden_path=golden_path,
        vocab_path=vocab_path,
        components_path=comps_path,
        anki_path=anki_path,
        status_path=status_path,
        run_pytest=False,
    )
    assert mismatch_res["ok"] is False
    assert len(mismatch_res["errors"]) >= 4


def test_pre_notion_audit_manifest_and_crop_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    chapter_dir, _ = _make_synthetic_chapter(tmp_path, chapter=8)
    crops_json = tmp_path / "crops.json"
    monkeypatch.setattr(pre_notion_audit, "CROPS_JSON", str(crops_json))

    # Missing contact sheet when generate_contact_sheet=False.
    no_sheet_res = pre_notion_audit.run_pre_notion_audit(
        8,
        handwriting_dir=chapter_dir,
        verify_golden=False,
        generate_contact_sheet=False,
    )
    assert no_sheet_res["ok"] is False
    assert any("Missing visual QA contact sheet" in err for err in no_sheet_res["errors"])

    # Valid generation + clean audit.
    audit_res = pre_notion_audit.run_pre_notion_audit(8, handwriting_dir=chapter_dir, verify_golden=False)
    assert audit_res["ok"] is True
    assert audit_res["crop_count"] == 3
    assert Path(audit_res["contact_sheet"]).is_file()

    # Corrupt contact sheet fails Image.verify().
    (chapter_dir / "contact_sheet.png").write_bytes(b"not-a-valid-png")
    corrupt_sheet_res = pre_notion_audit.run_pre_notion_audit(8, handwriting_dir=chapter_dir, verify_golden=False)
    assert corrupt_sheet_res["ok"] is False
    assert any("Corrupted contact_sheet.png" in err for err in corrupt_sheet_res["errors"])

    # Restore valid contact sheet, then corrupt crop height and manifest entries.
    render_contact_sheet.render_chapter_contact_sheet(8, book="1-2", input_dir=chapter_dir)
    Image.new("RGB", (200, 300)).save(chapter_dir / "bad_height.jpg", format="JPEG")
    bad_audit = pre_notion_audit.run_pre_notion_audit(8, handwriting_dir=chapter_dir, verify_golden=False)
    assert bad_audit["ok"] is False
    assert any("height 300px != expected 380px" in err for err in bad_audit["errors"])
    assert any("missing from crops.json" in err for err in bad_audit["errors"])
    (chapter_dir / "bad_height.jpg").unlink()

    # Manifest loading edge cases: invalid entry, missing chapter key, non-dict JSON, invalid JSON, missing file.
    crops_json.write_text(json.dumps({"1-2:8": {"學": {"bad": 1}}}), encoding="utf-8")
    invalid_entry_res = pre_notion_audit.run_pre_notion_audit(8, handwriting_dir=chapter_dir, verify_golden=False)
    assert invalid_entry_res["ok"] is False
    assert any("Invalid manifest entry" in err for err in invalid_entry_res["errors"])

    crops_json.write_text(json.dumps({"1-1:1": {}}), encoding="utf-8")
    missing_ch_res = pre_notion_audit.run_pre_notion_audit(8, handwriting_dir=chapter_dir, verify_golden=False)
    assert any("Missing entries for '1-2:8'" in err for err in missing_ch_res["errors"])

    crops_json.write_text(json.dumps(["not", "a", "dict"]), encoding="utf-8")
    non_dict_res = pre_notion_audit.run_pre_notion_audit(8, handwriting_dir=chapter_dir, verify_golden=False)
    assert any("must be a JSON object" in err for err in non_dict_res["errors"])

    crops_json.write_text("{broken-json", encoding="utf-8")
    bad_json_res = pre_notion_audit.run_pre_notion_audit(8, handwriting_dir=chapter_dir, verify_golden=False)
    assert any("Invalid JSON" in err for err in bad_json_res["errors"])

    crops_json.unlink()
    missing_file_res = pre_notion_audit.run_pre_notion_audit(8, handwriting_dir=chapter_dir, verify_golden=False)
    assert any("Missing crops.json" in err for err in missing_file_res["errors"])


def test_pre_notion_audit_cli_success_and_error_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    chapter_dir, _ = _make_synthetic_chapter(tmp_path, chapter=8)
    crops_json = tmp_path / "crops.json"

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "pre_notion_audit",
            "--chapter",
            "8",
            "--handwriting-dir",
            str(chapter_dir),
            "--crops-manifest",
            str(crops_json),
            "--skip-golden",
        ],
    )
    pre_notion_audit.main()
    assert "[PASS]" in capsys.readouterr().out

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "pre_notion_audit",
            "--chapter",
            "8",
            "--handwriting-dir",
            str(chapter_dir),
            "--crops-manifest",
            str(crops_json),
            "--skip-golden",
            "--json",
        ],
    )
    pre_notion_audit.main()
    assert '"ok": true' in capsys.readouterr().out

    monkeypatch.setattr(sys, "argv", ["pre_notion_audit"])
    with pytest.raises(SystemExit):
        pre_notion_audit.main()

    monkeypatch.setattr(sys, "argv", ["pre_notion_audit", "--chapter", "bad_ref"])
    with pytest.raises(SystemExit):
        pre_notion_audit.main()

    empty_dir = tmp_path / "empty_chapter"
    empty_dir.mkdir()
    monkeypatch.setattr(
        sys,
        "argv",
        ["pre_notion_audit", "--chapter", "8", "--handwriting-dir", str(empty_dir), "--skip-golden", "--json"],
    )
    with pytest.raises(SystemExit):
        pre_notion_audit.main()
    assert '"ok": false' in capsys.readouterr().out


def test_check_status_has_contact_sheet_and_live_golden_oracle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    crops_root = tmp_path / "crops"
    ch_dir = crops_root / "1-2" / "ch-8"
    ch_dir.mkdir(parents=True)
    monkeypatch.setattr(check_status, "CROPS_DIR", str(crops_root))
    assert check_status.has_chapter_contact_sheet(8) is False

    (ch_dir / "contact_sheet.png").write_bytes(b"png")
    assert check_status.has_chapter_contact_sheet(8) is True

    golden_res = pre_notion_audit.verify_golden_oracle(run_pytest=False)
    assert golden_res["ok"] is True
    assert golden_res["errors"] == []
    assert len(golden_res["graduated_chapters"]) == 9
