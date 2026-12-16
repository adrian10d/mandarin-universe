"""Tests for handwriting crop trimming and adaptive English gloss layout in quiz PDF generation."""

from __future__ import annotations

from typing import TYPE_CHECKING

import matplotlib.pyplot as plt
import numpy as np
from PIL import Image, ImageDraw

from src.generate_quiz_pdf import (
    PT_SCALE,
    ROW_H,
    _find_horizontal_bounds,
    _group_header_indices,
    _load_font_bundle,
    _render_english_zone,
    build_widget_html,
    render_continuous_sheet,
    trim_handwriting_crop,
)

if TYPE_CHECKING:
    from pathlib import Path
    from typing import Any


def test_find_horizontal_bounds_handles_standard_and_edge_geometries() -> None:
    # Standard 224px box bounded by previous-row footer and own footer
    lines_std = [(11, 13, 12), (69, 71, 70), (293, 295, 294), (353, 355, 354)]
    assert _find_horizontal_bounds(lines_std, 380) == (68, 297)

    # Combined box + footer span (~283px) when divider border is faint
    lines_combined = [(69, 71, 70), (352, 354, 353)]
    assert _find_horizontal_bounds(lines_combined, 380) == (68, 296)

    # Top-clipped row: top border above y=0, box bottom + 59px footer visible at y=209..268
    lines_top_clipped = [(208, 210, 209), (267, 269, 268)]
    assert _find_horizontal_bounds(lines_top_clipped, 380) == (0, 212)

    # Prev-row footer at top when bottom border is missing
    lines_top_strip = [(11, 13, 12), (69, 71, 70)]
    assert _find_horizontal_bounds(lines_top_strip, 380) == (68, 296)

    # Legacy 580px-tall crop geometry (box span ~342px)
    lines_legacy = [(68, 71, 70), (410, 414, 412), (500, 504, 502)]
    assert _find_horizontal_bounds(lines_legacy, 580) == (67, 416)

    # Un-footered 16x9 270px square geometry (e.g., Book 1-2 Ch 10) must not match combined_pair (-58px)
    lines_270 = [(53, 56, 54), (324, 326, 325)]
    assert _find_horizontal_bounds(lines_270, 380) == (52, 328)

    # Single horizontal border variants and empty fallback
    assert _find_horizontal_bounds([(199, 201, 200)], 380) == (0, 203)
    assert _find_horizontal_bounds([(103, 105, 104)], 380) == (102, 330)
    assert _find_horizontal_bounds([], 380) == (45, 334)


def test_trim_handwriting_crop_preserves_270px_boxes_with_tall_strokes(tmp_path: Path) -> None:
    # 1-char 270px box with a tall internal stroke at x=270 (e.g., 甜)
    one_char = tmp_path / "one_char_270.jpg"
    im1 = Image.new("RGB", (381, 380), (255, 255, 255))
    d1 = ImageDraw.Draw(im1)
    d1.rectangle((55, 53, 329, 55), fill=(20, 20, 20))
    d1.rectangle((55, 324, 329, 326), fill=(20, 20, 20))
    d1.rectangle((55, 53, 57, 326), fill=(20, 20, 20))
    d1.rectangle((326, 53, 329, 326), fill=(20, 20, 20))
    d1.rectangle((269, 95, 271, 290), fill=(10, 10, 10))
    d1.rectangle((160, 286, 295, 290), fill=(10, 10, 10))
    im1.save(one_char, quality=98)

    trimmed1 = trim_handwriting_crop(str(one_char), char_count=1)
    assert 272 <= trimmed1.height <= 280
    assert 272 <= trimmed1.width <= 282

    # 2-char 270px box with a tall left-side internal stroke at x=122 (e.g., 機會)
    two_char = tmp_path / "two_char_270.jpg"
    im2 = Image.new("RGB", (654, 380), (255, 255, 255))
    d2 = ImageDraw.Draw(im2)
    d2.rectangle((55, 53, 602, 55), fill=(20, 20, 20))
    d2.rectangle((55, 324, 602, 326), fill=(20, 20, 20))
    for vx in (56, 328, 600):
        d2.rectangle((vx - 1, 53, vx + 1, 326), fill=(20, 20, 20))
    d2.rectangle((121, 90, 123, 290), fill=(10, 10, 10))
    im2.save(two_char, quality=98)

    trimmed2 = trim_handwriting_crop(str(two_char), char_count=2)
    assert 272 <= trimmed2.height <= 280
    assert 544 <= trimmed2.width <= 558


def test_trim_handwriting_crop_preserves_top_strokes_on_top_clipped_crop(tmp_path: Path) -> None:
    crop_file = tmp_path / "top_clipped.jpg"
    im = Image.new("RGB", (353, 380), (255, 255, 255))
    draw = ImageDraw.Draw(im)
    # Draw left and right box borders (x=46 and x=272) down through footer (y=0..269)
    draw.rectangle((45, 0, 47, 269), fill=(20, 20, 20))
    draw.rectangle((271, 0, 273, 269), fill=(20, 20, 20))
    # Draw box bottom (y=209) and footer bottom (y=268)
    draw.rectangle((45, 208, 273, 210), fill=(20, 20, 20))
    draw.rectangle((45, 267, 273, 269), fill=(20, 20, 20))
    # Draw dark blue ink near the top edge (y=15..40) that the old 12% fallback clipped
    draw.rectangle((140, 15, 175, 40), fill=(10, 20, 180))
    im.save(crop_file, quality=98)

    trimmed = trim_handwriting_crop(str(crop_file), char_count=1)
    assert 208 <= trimmed.height <= 215
    assert 225 <= trimmed.width <= 235

    arr = np.array(trimmed)
    # Top ink stroke (y=15) must remain intact inside the trimmed crop
    top_blue_mask = (arr[:45, :, 2] > 120) & (arr[:45, :, 0] < 60)
    assert int(top_blue_mask.sum()) > 100


def test_render_english_zone_scales_down_long_gloss_to_fit_row_height() -> None:
    fonts = _load_font_bundle()
    fig, ax = plt.subplots(figsize=(10, 4))

    _render_english_zone(ax, "night market", 100.0, fonts)
    short_texts = list(ax.texts)
    assert len(short_texts) == 1
    assert abs(float(short_texts[0].get_fontsize()) - 26 * PT_SCALE) < 0.01

    ax.clear()
    long_gloss = "Maokong, name of a must-see place in Taipei to visit for fine tea and scenery"
    _render_english_zone(ax, long_gloss, 100.0, fonts)
    long_texts = list(ax.texts)
    assert len(long_texts) >= 2
    assert float(long_texts[0].get_fontsize()) < 26 * PT_SCALE
    y_coords = [float(t.get_position()[1]) for t in long_texts]
    assert (max(y_coords) - min(y_coords)) < ROW_H - 20.0
    plt.close(fig)


def test_render_continuous_sheet_with_long_gloss_and_group(tmp_path: Path) -> None:
    fonts = _load_font_bundle()
    rows = [
        {
            "char": "貓空",
            "pinyin": [["Māo", 1], ["kōng", 1]],
            "eng": "Maokong, name of a must-see place in Taipei to visit for fine tea and scenery",
            "hook": "beast sprout + cave work",
            "group": "Sightseeing & Leisure",
            "crop_path": "",
        }
    ]
    fig = render_continuous_sheet(rows, fonts)
    out_pdf = tmp_path / "quiz.pdf"
    fig.savefig(str(out_pdf), format="pdf")
    plt.close(fig)
    assert out_pdf.exists()
    assert out_pdf.stat().st_size > 1000


def test_group_header_indices_and_render_emit_header_once_per_contiguous_group() -> None:
    rows: list[dict[str, Any]] = [
        {
            "char": "男",
            "pinyin": [["nán", 2]],
            "eng": "male",
            "hook": "field + muscle",
            "group": "People",
            "crop_path": "",
        },
        {
            "char": "太太",
            "pinyin": [["tài", 4], ["tai", 5]],
            "eng": "wife",
            "hook": "double big dot",
            "group": "People",
            "crop_path": "",
        },
        {
            "char": "住",
            "pinyin": [["zhù", 4]],
            "eng": "live",
            "hook": "person + king dot",
            "group": "Places",
            "crop_path": "",
        },
        {
            "char": "往",
            "pinyin": [["wǎng", 3]],
            "eng": "toward",
            "hook": "step + king dot",
            "group": None,
            "crop_path": "",
        },
    ]
    assert _group_header_indices(rows) == {0: "People", 2: "Places"}

    fonts = _load_font_bundle()
    fig = render_continuous_sheet(rows, fonts)
    text_values = [t.get_text() for t in fig.axes[0].texts]
    plt.close(fig)
    assert text_values.count("People") == 1
    assert text_values.count("Places") == 1


def test_build_widget_html_uses_template_and_font_bundle_reuses_properties() -> None:
    html_out = build_widget_html(
        {
            "rows": [
                {
                    "char": "發現",
                    "pinyin": [["fā", 1], ["xiàn", 4]],
                    "eng": "discover",
                    "hook": "launch + appear",
                }
            ]
        },
        title="Hooks <Ch 12>",
    )
    assert "Hooks &lt;Ch 12&gt;" in html_out
    assert "發現" in html_out
    assert "fā xiàn" in html_out
    assert "__SAFE_TITLE__" not in html_out
    assert "__ITEMS_JSON__" not in html_out

    fonts = _load_font_bundle()
    assert fonts["fp_eng"] is fonts["fp_group"]
    assert fonts["fp_eng"] is fonts["fp_no"]
    assert fonts["fp_pinyin"] is fonts["fp_header"]
