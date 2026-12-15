"""Tests for automatic 16x9 template grid detection and edge-case worksheet extraction."""

from __future__ import annotations

import json
import sys
from typing import TYPE_CHECKING, Any

import numpy as np
import pytest
from PIL import Image, ImageDraw
from pydantic import ValidationError

from src import extract_handwriting
from src.models import ManifestEntry
from src.render_contact_sheet import compute_inner_inset

if TYPE_CHECKING:
    from pathlib import Path


def _draw_worksheet_image(
    width: int,
    height: int,
    *,
    x0: int,
    y0: int,
    box_w: int,
    box_h: int,
    col_stride: int,
    row_step: int,
    cell_marks: dict[tuple[int, int], tuple[int, int, int]] | None = None,
    erase_row0_top: bool = False,
    erase_col_line: int | None = None,
) -> Image.Image:
    """Synthesizes a 16x9 Notability-style worksheet image with optional crosshairs and marks."""
    im = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(im)
    line_w = max(1, round(width / 1275))

    # Draw left page border & divider vertical rules to mimic Notability templates.
    draw.rectangle((round(width * 0.03), 0, round(width * 0.03) + line_w, height), fill=(25, 25, 25))
    draw.rectangle(
        (max(0, x0 - round(width * 0.015)), 0, max(1, x0 - round(width * 0.015)) + line_w, height), fill=(25, 25, 25)
    )

    for row in range(16):
        ry = y0 + row * row_step
        for col in range(9):
            cx = x0 + col * col_stride
            # Faint interior crosshairs (<110 threshold ignores these ~155-gray lines).
            mid_x = cx + box_w // 2
            mid_y = ry + box_h // 2
            draw.line((mid_x, ry + 2, mid_x, ry + box_h - 2), fill=(155, 155, 155), width=max(1, line_w // 2))
            draw.line((cx + 2, mid_y, cx + box_w - 2, mid_y), fill=(155, 155, 155), width=max(1, line_w // 2))

            draw.rectangle((cx, ry, cx + box_w, ry + box_h), outline=(25, 25, 25), width=line_w)

            if cell_marks and (row, col) in cell_marks:
                pad = max(4, box_w // 4)
                draw.rectangle((cx + pad, ry + pad, cx + box_w - pad, ry + box_h - pad), fill=cell_marks[(row, col)])

    if cell_marks:
        pad = max(4, box_w // 4)
        for (row, col), color in cell_marks.items():
            if col >= 9:
                ry = y0 + row * row_step
                cx = x0 + col * col_stride
                x_hi = min(width - 1, cx + box_w - pad)
                if cx + pad < x_hi:
                    draw.rectangle((cx + pad, ry + pad, x_hi, ry + box_h - pad), fill=color)

    if erase_row0_top:
        draw.rectangle((x0 - 4, y0 - line_w - 2, x0 + 9 * col_stride + 4, y0 + line_w + 2), fill=(255, 255, 255))

    if erase_col_line is not None:
        vx = x0 + erase_col_line * col_stride
        draw.rectangle((vx - line_w - 4, y0 - 4, vx + line_w + 4, y0 + 16 * row_step), fill=(255, 255, 255))

    return im


def test_detect_template_grid_handles_marginless_and_ios_margins() -> None:
    marginless = _draw_worksheet_image(1275, 1804, x0=456, y0=42, box_w=86, box_h=86, col_stride=87, row_step=108)
    grid_ml = extract_handwriting.detect_template_grid(marginless)
    assert abs(grid_ml.x0 - 456.0) <= 2.0
    assert abs(grid_ml.y0 - 42.0) <= 2.0
    assert abs(grid_ml.col_stride - 87.0) <= 1.5
    assert abs(grid_ml.row_step - 108.0) <= 1.5
    assert abs(grid_ml.box_height - 86.0) <= 2.0
    assert grid_ml.num_rows == 16

    margined = _draw_worksheet_image(1575, 2104, x0=605, y0=192, box_w=86, box_h=86, col_stride=87, row_step=108)
    grid_mg = extract_handwriting.detect_template_grid(margined)
    assert abs(grid_mg.x0 - 605.0) <= 2.0
    assert abs(grid_mg.y0 - 192.0) <= 2.0
    assert abs(grid_mg.box_height - 86.0) <= 2.0
    assert abs(grid_mg.col_stride - 87.0) <= 1.5


def test_detect_template_grid_survives_erased_borders() -> None:
    erased = _draw_worksheet_image(
        1275,
        1804,
        x0=456,
        y0=42,
        box_w=86,
        box_h=86,
        col_stride=87,
        row_step=108,
        erase_row0_top=True,
        erase_col_line=3,
    )
    grid = extract_handwriting.detect_template_grid(erased)
    assert abs(grid.x0 - 456.0) <= 2.5
    assert abs(grid.y0 - 42.0) <= 2.5
    assert abs(grid.box_height - 86.0) <= 2.5
    assert abs(grid.row_step - 108.0) <= 1.5


def test_detect_template_grid_rejects_invalid_images() -> None:
    with pytest.raises(ValueError, match="too small"):
        extract_handwriting.detect_template_grid(Image.new("RGB", (50, 50), "white"))

    with pytest.raises(ValueError, match="Insufficient grid line clusters"):
        extract_handwriting.detect_template_grid(Image.new("RGB", (1200, 1600), "white"))

    two_lines = Image.new("RGB", (1200, 1600), "white")
    draw = ImageDraw.Draw(two_lines)
    draw.rectangle((400, 0, 405, 1600), fill=(0, 0, 0))
    draw.rectangle((450, 0, 455, 1600), fill=(0, 0, 0))
    with pytest.raises(ValueError, match="Unable to detect"):
        extract_handwriting.detect_template_grid(two_lines)


def test_parse_words_spec_handles_all_edge_cases() -> None:
    raw: list[Any] = [
        None,
        "",
        [""],
        ["決定", 2],
        {"name": "dec_alias_test", "char_count": 1, "row": 1, "col": 0},
        ["台南", 2],
        {"name": "比", "char_count": 1, "row": 2, "col": 0},
        {"name": "較", "char_count": 1, "row": 2, "col": 1},
        ["姐姐 (=姊姊)", 2],
        ["一", 1, 0],
        {"name": None, "page": 2},
        {"name": "台東", "char_count": 2, "page": 2},
    ]
    parsed = extract_handwriting.parse_words_spec(raw, default_page=1)
    by_name = {spec.name: (page, spec) for page, spec in parsed}

    assert by_name["決定"] == (1, by_name["決定"][1])
    assert by_name["決定"][1].row == 3
    assert by_name["dec_alias_test"][1].row == 1
    assert by_name["臺南"][1].row == 4
    assert by_name["比"][1].row == 2
    assert by_name["較"][1].row == 2
    assert by_name["較"][1].col == 1
    assert by_name["姐姐"][1].row == 5
    assert by_name["一"][1].row == 6
    assert by_name["一"][1].col == 0
    assert by_name["臺東"] == (2, by_name["臺東"][1])
    assert by_name["臺東"][1].row == 1

    with pytest.raises(ValueError, match="at least"):
        extract_handwriting.parse_words_spec([["only_name"]])
    with pytest.raises(TypeError, match="Unsupported words-json"):
        extract_handwriting.parse_words_spec([123])
    with pytest.raises(ValidationError):
        extract_handwriting.parse_words_spec([{"name": "bad", "char_count": 0}])


def test_extract_date_from_filename_cases() -> None:
    assert extract_handwriting.extract_date_from_filename("Note Nov 13, 2026 14_23_20.pdf") == "2026-11-13"
    assert extract_handwriting.extract_date_from_filename("Note Feb 31, 2026.pdf") is None
    assert extract_handwriting.extract_date_from_filename("worksheet.pdf") is None


def test_crop_and_resize_clamping_and_validation(tmp_path: Path) -> None:
    img_path = tmp_path / "sheet.png"
    out_path = tmp_path / "crop.jpg"
    Image.new("RGB", (400, 400), (240, 240, 240)).save(img_path)

    extract_handwriting.crop_and_resize(img_path, out_path, y=5, x=5, h=80, w=80, target_height=190, pad_px=20)
    with Image.open(out_path) as cropped:
        assert cropped.height == 190

    with pytest.raises(ValueError, match="out of image bounds"):
        extract_handwriting.crop_and_resize(img_path, tmp_path / "bad.jpg", y=450, x=10, h=50, w=50, pad_px=10)


def test_process_pdf_multipage_subcrops_clamping_and_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Render 150 DPI images whose PDF physical dimensions match 600 DPI 5100x7216 and 6300x8416.
    p1_marks = {
        (0, 0): (220, 30, 30),  # red inside row 0, col 0
        (0, 1): (30, 180, 30),  # green inside row 0, col 1
        (2, 0): (30, 30, 220),  # blue inside row 2, col 0
        (2, 1): (30, 30, 180),  # dark blue inside row 2, col 1
        (3, 9): (20, 20, 20),  # black overflow ink inside row 3, col 9
    }
    p2_marks = {
        (0, 0): (230, 140, 20),  # orange inside p2 row 0, col 0
        (0, 1): (200, 100, 20),  # dark orange inside p2 row 0, col 1
    }
    p1_img = _draw_worksheet_image(
        1275,
        1804,
        x0=456,
        y0=42,
        box_w=86,
        box_h=86,
        col_stride=87,
        row_step=108,
        cell_marks=p1_marks,
    )
    p2_img = _draw_worksheet_image(
        1575,
        2104,
        x0=605,
        y0=192,
        box_w=86,
        box_h=86,
        col_stride=87,
        row_step=108,
        cell_marks=p2_marks,
    )

    pdf_path = tmp_path / "Note Nov 15, 2026 10_00_00.pdf"
    p1_img.save(pdf_path, save_all=True, append_images=[p2_img], resolution=150.0)

    out_dir = tmp_path / "crops" / "1-2" / "ch-10"
    out_dir.mkdir(parents=True)
    crops_manifest_path = tmp_path / "crops.json"
    crops_manifest_path.write_text("{corrupt", encoding="utf-8")

    words_file = tmp_path / "words.json"
    words_spec = [
        ["比較", 2],
        {"name": "比", "char_count": 1, "row": 0, "col": 0},
        {"name": "較", "char_count": 1, "row": 0, "col": 1},
        None,
        ["台南", 2],
        {"name": "十", "char_count": 1, "row": 3, "col": 9},
        {"name": "上課", "char_count": 2, "page": 2},
    ]
    words_file.write_text(json.dumps(words_spec, ensure_ascii=False), encoding="utf-8")

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "extract_handwriting",
            "--pdf",
            str(pdf_path),
            "--words-json",
            str(words_file),
            "--out-dir",
            str(out_dir),
            "--manifest",
            str(crops_manifest_path),
        ],
    )
    extract_handwriting.main()

    # Deprecated --layout flag is rejected by CLI parser.
    monkeypatch.setattr(sys, "argv", ["extract_handwriting", "--layout", "16_ROW"])
    with pytest.raises(SystemExit):
        extract_handwriting.main()

    # Check crops exist, standardized to 380px, aliases normalized, and contact_sheet.png created.
    for fname in ("比較.jpg", "比.jpg", "較.jpg", "臺南.jpg", "十.jpg", "上課.jpg"):
        assert (out_dir / fname).exists()
        with Image.open(out_dir / fname) as crop:
            assert crop.height == 380
    assert (out_dir / "contact_sheet.png").exists()

    # Verify sub-crop separation: 比 is red-dominant, 較 is green-dominant, 上課 is orange-dominant.
    with Image.open(out_dir / "比.jpg") as im_bi:
        center = np.asarray(im_bi)[
            im_bi.height // 2 - 20 : im_bi.height // 2 + 20, im_bi.width // 2 - 20 : im_bi.width // 2 + 20
        ]
        assert center[:, :, 0].mean() > 180
        assert center[:, :, 1].mean() < 80
    with Image.open(out_dir / "較.jpg") as im_jiao:
        center = np.asarray(im_jiao)[
            im_jiao.height // 2 - 20 : im_jiao.height // 2 + 20, im_jiao.width // 2 - 20 : im_jiao.width // 2 + 20
        ]
        assert center[:, :, 1].mean() > 140
        assert center[:, :, 0].mean() < 80
    with Image.open(out_dir / "上課.jpg") as im_sk:
        # Left box half contains orange mark from page 2.
        left_box = np.asarray(im_sk)[
            im_sk.height // 2 - 20 : im_sk.height // 2 + 20, im_sk.width // 4 - 10 : im_sk.width // 4 + 10
        ]
        assert left_box[:, :, 0].mean() > 180
        assert left_box[:, :, 1].mean() > 100

    # Verify symmetric dark border sits near compute_inner_inset(380) == 55.
    with Image.open(out_dir / "比.jpg").convert("L") as im_gray:
        arr = np.asarray(im_gray)
        top_dark = np.where((arr < 110).mean(axis=1)[:90] > 0.3)[0]
        assert len(top_dark) > 0
        assert abs(float(top_dark.mean()) - compute_inner_inset(380)) <= 3.0

    # Verify manifest entries validate against strict ManifestEntry model under unified data/crops.json schema.
    manifest_root = json.loads(crops_manifest_path.read_text(encoding="utf-8"))
    assert list(manifest_root.keys()) == ["1-2:10"]
    manifest_data = manifest_root["1-2:10"]
    assert "臺南" in manifest_data
    assert manifest_data["臺南"]["row"] == 2
    assert manifest_data["上課"]["page"] == 2
    for val in manifest_data.values():
        ManifestEntry.model_validate(val)

    _assert_process_pdf_error_bounds(pdf_path, out_dir, tmp_path, crops_manifest_path)


def _assert_process_pdf_error_bounds(pdf_path: Path, out_dir: Path, tmp_path: Path, crops_manifest_path: Path) -> None:
    # Out-dir <book>/ch-<n> disambiguates bare --chapter and rejects conflicting --book.
    out_2_1 = tmp_path / "crops" / "2-1" / "ch-1"
    extract_handwriting.process_pdf(
        str(pdf_path),
        [["錯", 1]],
        str(out_2_1),
        chapter=1,
        manifest_path=crops_manifest_path,
        render_contact_sheet=False,
    )
    assert "2-1:1" in json.loads(crops_manifest_path.read_text(encoding="utf-8"))
    with pytest.raises(ValueError, match="Conflicting book arguments"):
        extract_handwriting.process_pdf(
            str(pdf_path), [["錯", 1]], str(out_2_1), book="1-2", render_contact_sheet=False
        )

    # Rejects write_manifest=True when chapter ref cannot be inferred and no --chapter is supplied.
    with pytest.raises(ValueError, match="Cannot infer '<book>:<chapter>'"):
        extract_handwriting.process_pdf(
            str(pdf_path), [["錯", 1]], str(tmp_path / "flat_out"), manifest_path=crops_manifest_path
        )

    # Error bounds: invalid page and invalid row.
    with pytest.raises(ValueError, match="out of range"):
        extract_handwriting.process_pdf(
            str(pdf_path), [["錯", 1]], str(out_dir), page=9, write_manifest=False, render_contact_sheet=False
        )
    with pytest.raises(ValueError, match="exceeds detected"):
        extract_handwriting.process_pdf(
            str(pdf_path),
            [{"name": "錯", "char_count": 1, "row": 20}],
            str(out_dir),
            write_manifest=False,
            render_contact_sheet=False,
        )


def test_process_pdf_hard_errors_on_missing_character_and_partial_vocab(tmp_path: Path) -> None:
    p1_img = _draw_worksheet_image(
        1275,
        1804,
        x0=456,
        y0=42,
        box_w=86,
        box_h=86,
        col_stride=87,
        row_step=108,
        cell_marks={
            (0, 0): (20, 20, 20),  # 計
            (0, 1): (20, 20, 20),  # 畫
            (3, 0): (20, 20, 20),  # 時 (col 1 for 間 is intentionally blank!)
        },
    )
    pdf_path = tmp_path / "Note Dec 11, 2026 20_10_56.pdf"
    p1_img.save(pdf_path, resolution=150.0)

    vocab_file = tmp_path / "vocabulary.json"
    vocab_file.write_text(
        json.dumps(
            [
                {
                    "character": "計畫",
                    "pinyin": "jìhuà",
                    "english": "plan",
                    "book": "1-3",
                    "chapter": 12,
                    "category": "Vocabulary",
                },
                {
                    "character": "時間",
                    "pinyin": "shíjiān",
                    "english": "time",
                    "book": "1-3",
                    "chapter": 12,
                    "category": "Vocabulary",
                },
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    out_dir = tmp_path / "crops" / "1-3" / "ch-12"
    manifest_file = tmp_path / "crops.json"

    # 1. Passing the full word '時間' (2 boxes) when col 1 is blank triggers a hard error atomically.
    with pytest.raises(ValueError, match=r"Missing handwritten character '間'.*slot 2/2.*p1 r3 c1"):
        extract_handwriting.process_pdf(
            str(pdf_path),
            [
                {"name": "計畫", "char_count": 2, "row": 0, "col": 0, "page": 1},
                {"name": "時間", "char_count": 2, "row": 3, "col": 0, "page": 1},
            ],
            str(out_dir),
            manifest_path=manifest_file,
            vocab_path=vocab_file,
        )
    # Atomic guarantee: neither '計畫.jpg' nor crops.json was written when validation failed.
    assert not out_dir.exists()
    assert not manifest_file.exists()

    # 2. Silently downgrading '時間' to partial substring '時' (1 box) also triggers a hard error.
    with pytest.raises(ValueError, match=r"Incomplete word '時'.*partial substring of '時間'"):
        extract_handwriting.process_pdf(
            str(pdf_path),
            [
                {"name": "計畫", "char_count": 2, "row": 0, "col": 0, "page": 1},
                {"name": "時", "char_count": 1, "row": 3, "col": 0, "page": 1},
            ],
            str(out_dir),
            manifest_path=manifest_file,
            vocab_path=vocab_file,
        )
    assert not out_dir.exists()
    assert not manifest_file.exists()

    # 3. Mismatched len(name) != char_count triggers a hard error.
    with pytest.raises(ValueError, match=r"Character count mismatch for '時間'.*2 character\(s\).*char_count=1"):
        extract_handwriting.process_pdf(
            str(pdf_path),
            [{"name": "時間", "char_count": 1, "row": 3, "col": 0, "page": 1}],
            str(out_dir),
            manifest_path=manifest_file,
            vocab_path=vocab_file,
        )

    # 4. Intentional sub-crop alongside full word on the same row is allowed when all boxes have ink.
    extract_handwriting.process_pdf(
        str(pdf_path),
        [
            {"name": "計畫", "char_count": 2, "row": 0, "col": 0, "page": 1},
            {"name": "計", "char_count": 1, "row": 0, "col": 0, "page": 1},
            {"name": "畫", "char_count": 1, "row": 0, "col": 1, "page": 1},
        ],
        str(out_dir),
        manifest_path=manifest_file,
        vocab_path=vocab_file,
        render_contact_sheet=False,
    )
    assert (out_dir / "計畫.jpg").is_file()
    assert (out_dir / "計.jpg").is_file()
    assert (out_dir / "畫.jpg").is_file()
