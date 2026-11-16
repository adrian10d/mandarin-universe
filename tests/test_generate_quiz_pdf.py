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
    _load_font_bundle,
    _render_english_zone,
    render_continuous_sheet,
    trim_handwriting_crop,
)

if TYPE_CHECKING:
    from pathlib import Path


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

    # Single horizontal border variants and empty fallback
    assert _find_horizontal_bounds([(199, 201, 200)], 380) == (0, 203)
    assert _find_horizontal_bounds([(103, 105, 104)], 380) == (102, 330)
    assert _find_horizontal_bounds([], 380) == (45, 334)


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
