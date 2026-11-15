"""Tests for contact-sheet visual QA, Builder/Breaker verdict schemas, and pre-Notion audit."""

from __future__ import annotations

import ast
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from pydantic import ValidationError

from src import check_status, extract_handwriting, render_contact_sheet, verify_harness
from src.models import BreakerVerdict, VisualAuditVerdict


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

    # Contact sheet PNG never leaks into JPEG crop globs.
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

    # Headless fallback when FreeType font path is missing.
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


def test_breaker_and_visual_verdict_schemas_and_reproducers() -> None:
    with pytest.raises(ValidationError):
        BreakerVerdict.model_validate({"status": "FAIL", "summary": "missing findings", "findings": []})
    with pytest.raises(ValidationError):
        BreakerVerdict.model_validate(
            {
                "status": "PASS",
                "summary": "extra finding",
                "findings": [
                    {
                        "severity": "LOW",
                        "file_path": "src/a.py",
                        "description": "bad",
                        "reproducer_cmd": "pytest",
                    },
                ],
            },
        )
    with pytest.raises(ValidationError):
        VisualAuditVerdict.model_validate(
            {"status": "FAIL", "chapter": 8, "checked_count": 1, "summary": "bad", "issues": []}
        )
    with pytest.raises(ValidationError):
        VisualAuditVerdict.model_validate(
            {
                "status": "PASS",
                "chapter": 8,
                "checked_count": 1,
                "summary": "bad",
                "issues": [{"index": 1, "character": "學", "issue_type": "other", "details": "x"}],
            },
        )

    pass_verdict = verify_harness.validate_breaker_verdict({"status": "PASS", "summary": "clean", "findings": []})
    assert pass_verdict.status == "PASS"

    false_alarm = {
        "status": "FAIL",
        "summary": "claimed failure",
        "findings": [
            {
                "severity": "HIGH",
                "file_path": "src/models.py",
                "line_number": 10,
                "description": "false positive",
                "reproducer_cmd": 'python3 -c "print(42)"',
            },
        ],
    }
    downgraded = verify_harness.validate_breaker_verdict(false_alarm, run_reproducers=True)
    assert downgraded.status == "PASS"
    assert downgraded.findings == []

    real_and_fake = {
        "status": "FAIL",
        "summary": "mixed findings",
        "findings": [
            false_alarm["findings"][0],
            {
                "severity": "CRITICAL",
                "file_path": "src/verify_harness.py",
                "description": "reproduces non-zero exit",
                "reproducer_cmd": 'python3 -c "raise SystemExit(2)"',
            },
        ],
    }
    confirmed = verify_harness.validate_breaker_verdict(real_and_fake, run_reproducers=True)
    assert confirmed.status == "FAIL"
    assert len(confirmed.findings) == 1
    assert confirmed.findings[0].severity == "CRITICAL"

    for bad_cmd in ["pytest && echo pwned", "/bin/sh -c 'exit 1'", "echo nope"]:
        with pytest.raises(ValueError, match="Disallowed"):
            verify_harness.validate_breaker_verdict(
                {
                    "status": "FAIL",
                    "summary": "unsafe",
                    "findings": [
                        {
                            "severity": "CRITICAL",
                            "file_path": "src/a.py",
                            "description": "unsafe",
                            "reproducer_cmd": bad_cmd,
                        },
                    ],
                },
                run_reproducers=True,
            )

    vis = verify_harness.validate_visual_audit_verdict(
        {
            "status": "FAIL",
            "book": "1-2",
            "chapter": 8,
            "checked_count": 3,
            "summary": "1 clipped stroke",
            "issues": [
                {"index": 2, "character": "學", "issue_type": "clipped_stroke", "details": "top hook touches guide"},
            ],
        },
    )
    assert len(vis.issues) == 1


def test_verify_golden_oracle_counts_and_mismatches(tmp_path: Path) -> None:
    vocab_path = tmp_path / "vocab.json"
    vocab_path.write_text(json.dumps([{"book": "1-1", "chapter": 1, "character": "你"}]), encoding="utf-8")
    comps_path = tmp_path / "comps.json"
    comps_path.write_text(json.dumps([{"character": "亻"}]), encoding="utf-8")
    anki_path = tmp_path / "anki.tsv"
    anki_bytes = b"no\tni3\tyou\tBook_1-1::Chapter_01\n"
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

    ok_res = verify_harness.verify_golden_oracle(
        golden_path=golden_path,
        vocab_path=vocab_path,
        components_path=comps_path,
        anki_path=anki_path,
        status_path=status_path,
        run_pytest=False,
    )
    assert ok_res == {"ok": True, "graduated_chapters": ["1-1:1"], "errors": []}
    assert not verify_harness.verify_golden_oracle(golden_path=tmp_path / "missing.json", run_pytest=False)["ok"]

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
    mismatch_res = verify_harness.verify_golden_oracle(
        golden_path=golden_path,
        vocab_path=vocab_path,
        components_path=comps_path,
        anki_path=anki_path,
        status_path=status_path,
        run_pytest=False,
    )
    assert mismatch_res["ok"] is False
    assert len(mismatch_res["errors"]) >= 4


def test_pre_notion_audit_and_cli_schemas(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    chapter_dir, _ = _make_synthetic_chapter(tmp_path, chapter=8)
    crops_json = tmp_path / "crops.json"
    monkeypatch.setattr(verify_harness, "CROPS_JSON", str(crops_json))
    audit_res = verify_harness.run_pre_notion_audit(8, handwriting_dir=chapter_dir, verify_golden=False)
    assert audit_res["ok"] is True
    assert audit_res["crop_count"] == 3
    assert Path(audit_res["contact_sheet"]).is_file()

    # Corrupt height on one crop and remove manifest entry.
    Image.new("RGB", (200, 300)).save(chapter_dir / "bad_height.jpg", format="JPEG")
    bad_audit = verify_harness.run_pre_notion_audit(8, handwriting_dir=chapter_dir, verify_golden=False)
    assert bad_audit["ok"] is False
    assert any("height 300px != expected 380px" in err for err in bad_audit["errors"])
    assert any("missing from crops.json" in err for err in bad_audit["errors"])

    (chapter_dir / "bad_height.jpg").unlink()
    monkeypatch.setattr(sys, "argv", ["verify_harness", "--print-breaker-schema"])
    verify_harness.main()
    assert "reproducer_cmd" in capsys.readouterr().out

    monkeypatch.setattr(sys, "argv", ["verify_harness", "--print-visual-schema"])
    verify_harness.main()
    assert "checked_count" in capsys.readouterr().out

    verdict_json = tmp_path / "verdict.json"
    verdict_json.write_text(json.dumps({"status": "PASS", "summary": "all green", "findings": []}), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["verify_harness", "--validate-verdict", str(verdict_json), "--json"])
    verify_harness.main()
    assert '"status": "PASS"' in capsys.readouterr().out

    monkeypatch.setattr(
        sys,
        "argv",
        ["verify_harness", "--chapter", "8", "--handwriting-dir", str(chapter_dir), "--skip-golden"],
    )
    verify_harness.main()
    assert "[PASS]" in capsys.readouterr().out


def test_verify_cli_fail_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    verdict_fail_json = tmp_path / "verdict_fail.json"
    verdict_fail_json.write_text(
        json.dumps(
            {
                "status": "FAIL",
                "summary": "repro failure",
                "findings": [
                    {
                        "severity": "HIGH",
                        "file_path": "src/verify_harness.py",
                        "line_number": 5,
                        "description": "non-zero exit",
                        "reproducer_cmd": 'python3 -c "raise SystemExit(1)"',
                    },
                ],
            },
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        sys, "argv", ["verify_harness", "--validate-verdict", str(verdict_fail_json), "--run-reproducers"]
    )
    with pytest.raises(SystemExit):
        verify_harness.main()
    assert "BreakerVerdict [FAIL]:" in capsys.readouterr().out

    visual_fail_json = tmp_path / "visual_fail.json"
    visual_fail_json.write_text(
        json.dumps(
            {
                "status": "FAIL",
                "book": "1-2",
                "chapter": 8,
                "checked_count": 3,
                "summary": "clipped stroke",
                "issues": [{"index": 1, "character": "學", "issue_type": "clipped_stroke", "details": "top"}],
            },
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(sys, "argv", ["verify_harness", "--validate-visual-verdict", str(visual_fail_json)])
    with pytest.raises(SystemExit):
        verify_harness.main()
    assert "VisualAuditVerdict [FAIL]" in capsys.readouterr().out

    empty_dir = tmp_path / "empty_chapter"
    empty_dir.mkdir()
    monkeypatch.setattr(
        sys,
        "argv",
        ["verify_harness", "--chapter", "8", "--handwriting-dir", str(empty_dir), "--skip-golden", "--json"],
    )
    with pytest.raises(SystemExit):
        verify_harness.main()
    assert '"ok": false' in capsys.readouterr().out


def test_check_status_has_contact_sheet_and_workflow_syntax(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    crops_root = tmp_path / "crops"
    ch_dir = crops_root / "1-2" / "ch-8"
    ch_dir.mkdir(parents=True)
    monkeypatch.setattr(check_status, "CROPS_DIR", str(crops_root))
    assert check_status.has_chapter_contact_sheet(8) is False

    (ch_dir / "contact_sheet.png").write_bytes(b"png")
    assert check_status.has_chapter_contact_sheet(8) is True

    wf_path = Path("workflows/builder_breaker.py")
    wf_src = wf_path.read_text(encoding="utf-8")
    compiled = compile(wf_src, str(wf_path), "exec", flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)
    assert compiled is not None
    assert "src.verify_harness" in wf_src
