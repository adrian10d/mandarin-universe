"""Generates the 100% True Vector Handwriting Quiz Practice Sheet PDF (Track F) and HTML hook editor."""

from __future__ import annotations

import argparse
import html
import json
import os
from pathlib import Path
from typing import Any, Literal

import matplotlib as mpl
import numpy as np
from PIL import Image, ImageDraw, ImageFont

mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import Rectangle

from src.shared import QUIZES_DIR, WORKSPACE_ROOT, resolve_cjk_ttf, resolve_media_path

mpl.rcParams["pdf.fonttype"] = 42
mpl.rcParams["ps.fonttype"] = 42
mpl.rcParams["image.composite_image"] = False

TONE_COLORS: dict[int, tuple[float, float, float]] = {
    1: (25 / 255, 110 / 255, 230 / 255),
    2: (225 / 255, 55 / 255, 65 / 255),
    3: (225 / 255, 145 / 255, 0 / 255),
    4: (40 / 255, 155 / 255, 70 / 255),
    5: (30 / 255, 150 / 255, 160 / 255),
}

PAGE_W = 2400.0
ROW_H = 136.0
ROW_GAP = 36.0
GROUP_EXTRA_GAP = 10.0
TOP_START_Y = 118.0
BOTTOM_MARGIN = 80.0
PT_SCALE = 72.0 / 100.0
NO_X0, NO_X1 = 45.0, 115.0
LEFT_X0, LEFT_X1 = 120.0, 1445.0
PRACTICE_X0 = 1475.0
PINYIN_BOX_W = 220.0
GRID_X0 = PRACTICE_X0 + PINYIN_BOX_W
NUM_SQUARES = 5
SQUARE_W = 130.0
MAX_SINGLE_LINE_CHARS = 3
MAX_SINGLE_LINE_SYLLABLES = 3


def resolve_latin_ttf(*, bold: bool = False, italic: bool = False) -> str:
    """Resolves a clean Latin sans-serif TTF across macOS, Windows, and Linux."""
    font_table: dict[tuple[bool, bool], list[str]] = {
        (True, True): [
            "/System/Library/Fonts/Supplemental/Arial Bold Italic.ttf",
            "C:/Windows/Fonts/arialbi.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-BoldItalic.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-BoldOblique.ttf",
        ],
        (True, False): [
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ],
        (False, True): [
            "/System/Library/Fonts/Supplemental/Arial Italic.ttf",
            "C:/Windows/Fonts/ariali.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Italic.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf",
        ],
        (False, False): [
            "/System/Library/Fonts/Supplemental/Arial.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ],
    }
    for candidate in font_table[(bold, italic)]:
        if Path(candidate).exists():
            return candidate
    weight = "bold" if bold else "normal"
    style: Literal["normal", "italic", "oblique"] = "italic" if italic else "normal"
    return str(font_manager.findfont(font_manager.FontProperties(family="sans-serif", weight=weight, style=style)))


def _group_peak_lines(idxs: np.ndarray[Any, Any], gap: int = 8) -> list[tuple[int, int, int]]:
    """Groups adjacent peak indices into (start, end, mean) line tuples."""
    if len(idxs) == 0:
        return []
    groups: list[list[int]] = [[int(idxs[0])]]
    for raw_idx in idxs[1:]:
        idx = int(raw_idx)
        if idx - groups[-1][-1] <= gap:
            groups[-1].append(idx)
        else:
            groups.append([idx])
    return [(g[0], g[-1], round(float(np.mean(g)))) for g in groups]


def _find_vertical_bounds(
    v_lines: list[tuple[int, int, int]],
    width: int,
    char_count: int,
    box_height: int | None = None,
) -> tuple[int, int]:
    """Finds (best_left, best_right) pixel bounds from vertical grid lines via lattice matching."""
    left_candidates = [vl for vl in v_lines if vl[2] < width * 0.35]
    if not left_candidates:
        return int(width * 0.08), int(width * 0.92)

    prior_h = float(box_height) if box_height is not None else 240.0
    min_bw, max_bw = (300, 450) if prior_h > 300 else (205, 290)
    fallback_bw = prior_h if min_bw <= prior_h <= max_bw else 240.0

    best_score: tuple[int, float] = (-1, float("-inf"))
    best_left_line = left_candidates[0]
    box_w_est = fallback_bw

    for lc in left_candidates:
        steps = [float(vl[2] - lc[2]) for vl in v_lines if min_bw <= (vl[2] - lc[2]) <= max_bw]
        if not steps:
            steps = [fallback_bw]
        for step in steps:
            hits = sum(
                1 for k in range(1, char_count + 1) if any(abs(vl[2] - (lc[2] + k * step)) <= 10 for vl in v_lines)
            )
            score = (hits, -abs(step - prior_h) - 0.01 * lc[2])
            if score > best_score:
                best_score = score
                best_left_line = lc
                box_w_est = step

    best_left = max(0, best_left_line[0] - 1)
    target_right_x = best_left_line[2] + char_count * box_w_est
    closest_vl = min(v_lines, key=lambda vl: abs(vl[2] - target_right_x))
    if abs(closest_vl[2] - target_right_x) <= 35:
        best_right = min(width, closest_vl[1] + 2)
    else:
        best_right = min(width, round(target_right_x) + 2)
    return best_left, best_right


def _find_line_pair(
    lines: list[tuple[int, int, int]],
    min_span: int,
    max_span: int,
) -> tuple[tuple[int, int, int], tuple[int, int, int]] | None:
    """Returns the first line pair whose center-to-center span falls within [min_span, max_span]."""
    for i, line_i in enumerate(lines):
        for line_j in lines[i + 1 :]:
            if min_span <= (line_j[2] - line_i[2]) <= max_span:
                return line_i, line_j
    return None


def _find_horizontal_bounds(h_lines: list[tuple[int, int, int]], height: int) -> tuple[int, int]:
    """Finds (best_top, best_bot) pixel bounds from horizontal grid lines."""
    box_ranges = [(310, 370)] if height > 450 else [(205, 248), (262, 276)]
    for min_span, max_span in box_ranges:
        if box_pair := _find_line_pair(h_lines, min_span, max_span):
            return max(0, box_pair[0][0] - 1), min(height, box_pair[1][1] + 2)

    if combined_pair := _find_line_pair(h_lines, 278, 298):
        return max(0, combined_pair[0][0] - 1), min(height, combined_pair[1][1] - 58)

    if strip_pair := _find_line_pair(h_lines, 45, 75):
        if strip_pair[0][2] >= height * 0.40:
            return 0, min(height, strip_pair[0][1] + 2)
        if strip_pair[1][2] <= height * 0.40:
            return max(0, strip_pair[1][0] - 1), min(height, strip_pair[1][2] + 226)

    single_bounds: tuple[int, int] | None = None
    for line in h_lines:
        if 140 <= line[2] <= int(height * 0.72):
            single_bounds = (0, min(height, line[1] + 2))
            break
        if line[2] <= int(height * 0.35):
            single_bounds = (max(0, line[0] - 1), min(height, line[2] + 226))
            break

    return single_bounds or (int(height * 0.12), int(height * 0.88))


def trim_handwriting_crop(jpg_path: str, char_count: int) -> Image.Image:
    """Detects the black outer box borders of a handwriting crop and trims border bleed."""
    img = Image.open(jpg_path).convert("RGB")
    gray = np.array(img.convert("L"))
    height, width = gray.shape

    row_proj = (gray < 140).astype(np.float32).mean(axis=1)
    h_lines = _group_peak_lines(np.where(row_proj > 0.45)[0])
    best_top, best_bot = _find_horizontal_bounds(h_lines, height)

    v_proj = (gray[best_top:best_bot, :] < 140).astype(np.float32).mean(axis=0)
    v_lines = _group_peak_lines(np.where(v_proj > 0.65)[0])
    best_left, best_right = _find_vertical_bounds(v_lines, width, char_count, box_height=best_bot - best_top)
    return img.crop((best_left, best_top, best_right, best_bot))


def is_cjk(ch: str) -> bool:
    """Returns True if ch is in a Unicode CJK Ideograph block."""
    cp = ord(ch)
    return (
        (0x4E00 <= cp <= 0x9FFF) or (0x3400 <= cp <= 0x4DBF) or (0x20000 <= cp <= 0x2A6DF) or (0xF900 <= cp <= 0xFAFF)
    )


def split_cjk_runs(text: str) -> list[tuple[bool, str]]:
    """Splits text into contiguous runs of (is_cjk, substring)."""
    runs: list[tuple[bool, str]] = []
    cur_cjk: bool | None = None
    cur_chars: list[str] = []
    for ch in text:
        flag = is_cjk(ch)
        if cur_cjk is None or flag == cur_cjk:
            cur_cjk = flag
            cur_chars.append(ch)
        else:
            runs.append((cur_cjk, "".join(cur_chars)))
            cur_cjk = flag
            cur_chars = [ch]
    if cur_chars and cur_cjk is not None:
        runs.append((cur_cjk, "".join(cur_chars)))
    return runs


def measure_pil_width(text: str, pil_font: Any) -> float:
    """Measures pixel width of text rendered with pil_font."""
    dummy = ImageDraw.Draw(Image.new("L", (10, 10)))
    bbox = dummy.textbbox((0, 0), text, font=pil_font)
    return float(bbox[2] - bbox[0])


def measure_mixed_width(text: str, pil_latin: Any, pil_cjk: Any) -> float:
    """Measures total pixel width of mixed Latin/CJK text."""
    return sum(
        measure_pil_width(run_text, pil_cjk if cjk_flag else pil_latin) for cjk_flag, run_text in split_cjk_runs(text)
    )


def wrap_mixed_text(text: str, pil_latin: Any, pil_cjk: Any, max_width: float) -> list[str]:
    """Greedy word wrapper for mixed Latin/CJK strings."""
    lines: list[str] = []
    cur = ""
    for tok in text.split():
        test = f"{cur} {tok}".strip() if cur else tok
        if measure_mixed_width(test, pil_latin, pil_cjk) <= max_width or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = tok
    if cur:
        lines.append(cur)
    return lines


def wrap_text_pil(text: str, pil_font: Any, max_width: float) -> list[str]:
    """Greedy word wrapper for single-font strings."""
    lines: list[str] = []
    cur = ""
    for word in text.split():
        test = f"{cur} {word}".strip()
        if measure_pil_width(test, pil_font) <= max_width or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def render_mixed_hook_line(
    ax: Any,
    x0: float,
    y: float,
    line_text: str,
    fonts: dict[str, Any],
    pil_latin: Any,
    pil_cjk: Any,
    fsize: float,
) -> None:
    """Renders a single line of mixed Latin/CJK mental hook text onto ax."""
    cur_x = x0
    for cjk_flag, run_text in split_cjk_runs(line_text):
        f_prop = fonts["fp_hanzi"] if cjk_flag else fonts["fp_hook"]
        f_pil = pil_cjk if cjk_flag else pil_latin
        ax.text(
            cur_x,
            y,
            run_text,
            fontproperties=f_prop,
            fontsize=fsize,
            color=(0.28, 0.28, 0.28),
            ha="left",
            va="center",
        )
        cur_x += measure_pil_width(run_text, f_pil)


def render_pinyin_zone(
    ax: Any,
    syllables: list[list[Any]],
    x_start: float,
    ymid: float,
    max_w: float,
    fp_pinyin: Any,
    latin_bold_ttf: str | None = None,
) -> None:
    """Renders tone-colored Pinyin syllables inside the Pinyin column."""
    if not syllables:
        return
    bold_ttf = latin_bold_ttf or resolve_latin_ttf(bold=True)
    for px_size, syl_gap in [(36, 12.0), (31, 10.0), (27, 9.0)]:
        pil_f = ImageFont.truetype(bold_ttf, px_size)
        widths = [measure_pil_width(str(s), pil_f) for s, _ in syllables]
        total_w = sum(widths) + syl_gap * max(0, len(syllables) - 1)
        if total_w <= max_w and len(syllables) <= MAX_SINGLE_LINE_SYLLABLES:
            px_cur = x_start
            for (syl, tone), width in zip(syllables, widths, strict=True):
                color = TONE_COLORS.get(int(tone), TONE_COLORS[5])
                ax.text(
                    px_cur,
                    ymid,
                    str(syl),
                    fontproperties=fp_pinyin,
                    fontsize=px_size * PT_SCALE,
                    color=color,
                    ha="left",
                    va="center",
                )
                px_cur += width + syl_gap
            return

    px_size = 28
    syl_gap = 10.0
    pil_f = ImageFont.truetype(bold_ttf, px_size)
    mid_idx = (len(syllables) + 1) // 2
    line_groups = [syllables[:mid_idx], syllables[mid_idx:]]
    line_h = 33.0
    start_y = ymid - 0.5 * line_h
    for line_i, line_syls in enumerate(line_groups):
        px_cur = x_start
        ly = start_y + line_i * line_h
        for syl, tone in line_syls:
            color = TONE_COLORS.get(int(tone), TONE_COLORS[5])
            ax.text(
                px_cur,
                ly,
                str(syl),
                fontproperties=fp_pinyin,
                fontsize=px_size * PT_SCALE,
                color=color,
                ha="left",
                va="center",
            )
            px_cur += measure_pil_width(str(syl), pil_f) + syl_gap


def _render_printed_and_crop(ax: Any, item: dict[str, Any], ymid: float, fonts: dict[str, Any]) -> None:
    """Renders Zone 1A (Printed Traditional Hanzi) and Zone 1B (Trimmed Student Handwriting Crop)."""
    char_str = str(item["char"])
    n_chars = len(char_str)
    songti_ttf = fonts["songti_ttf"]
    fp_hanzi = fonts["fp_hanzi"]
    px = LEFT_X0 + 18.0

    if n_chars <= MAX_SINGLE_LINE_CHARS:
        hanzi_px_size = 68 if n_chars <= 2 else 52
        pil_h = ImageFont.truetype(songti_ttf, hanzi_px_size)
        pw = measure_pil_width(char_str, pil_h)
        ax.text(
            px,
            ymid,
            char_str,
            fontproperties=fp_hanzi,
            fontsize=hanzi_px_size * PT_SCALE,
            color=(0.08, 0.08, 0.08),
            ha="left",
            va="center",
        )
    else:
        hanzi_px_size = 46
        pil_h = ImageFont.truetype(songti_ttf, hanzi_px_size)
        mid_c = (n_chars + 1) // 2
        c_line1, c_line2 = char_str[:mid_c], char_str[mid_c:]
        pw = max(measure_pil_width(c_line1, pil_h), measure_pil_width(c_line2, pil_h))
        ax.text(
            px,
            ymid - 26.0,
            c_line1,
            fontproperties=fp_hanzi,
            fontsize=hanzi_px_size * PT_SCALE,
            color=(0.08, 0.08, 0.08),
            ha="left",
            va="center",
        )
        ax.text(
            px,
            ymid + 26.0,
            c_line2,
            fontproperties=fp_hanzi,
            fontsize=hanzi_px_size * PT_SCALE,
            color=(0.08, 0.08, 0.08),
            ha="left",
            va="center",
        )

    rel_crop = str(item.get("crop_path") or "")
    crop_path = resolve_media_path(rel_crop) if rel_crop else ""
    if rel_crop and Path(crop_path).exists():
        cropped = trim_handwriting_crop(crop_path, n_chars)
        max_crop_h = ROW_H - 18.0
        max_crop_w = 606.0 - (px + pw + 18.0)
        scale = min(max_crop_h / cropped.height, max_crop_w / cropped.width)
        new_w = cropped.width * scale
        new_h = cropped.height * scale
        crop_x0 = px + pw + 16.0
        crop_y0 = ymid - new_h / 2.0
        ax.imshow(
            np.asarray(cropped),
            extent=[crop_x0, crop_x0 + new_w, crop_y0 + new_h, crop_y0],
            interpolation="none",
            zorder=2,
        )


def _render_mental_hook(ax: Any, hook_str: str, ymid: float, fonts: dict[str, Any]) -> None:
    """Renders Zone 2 (Mental Hook) with adaptive font sizing."""
    if not hook_str:
        return
    max_hook_w = 330.0
    max_hook_h = ROW_H - 14.0
    chosen_lines: list[str] = []
    chosen_line_h = 29.0
    chosen_fsize = 25 * PT_SCALE
    chosen_pil_latin = fonts["pil_hook"]
    chosen_pil_cjk = ImageFont.truetype(fonts["songti_ttf"], 25)

    for px_sz, lh in [(25, 29.0), (21, 23.5), (17, 18.5), (14, 15.0), (12, 13.0), (11, 11.5)]:
        pil_l = ImageFont.truetype(fonts["latin_italic_ttf"], px_sz)
        pil_c = ImageFont.truetype(fonts["songti_ttf"], px_sz)
        lines = wrap_mixed_text(hook_str, pil_l, pil_c, max_hook_w)
        if len(lines) * lh <= max_hook_h or px_sz == 11:
            chosen_lines = lines
            chosen_line_h = lh
            chosen_fsize = px_sz * PT_SCALE
            chosen_pil_latin = pil_l
            chosen_pil_cjk = pil_c
            break

    start_hy = ymid - (len(chosen_lines) - 1) * chosen_line_h / 2.0
    for i_line, hl in enumerate(chosen_lines):
        render_mixed_hook_line(
            ax,
            630.0,
            start_hy + i_line * chosen_line_h,
            hl,
            fonts,
            chosen_pil_latin,
            chosen_pil_cjk,
            chosen_fsize,
        )


def _render_english_zone(ax: Any, eng_str: str, ymid: float, fonts: dict[str, Any]) -> None:
    """Renders right-aligned English gloss with adaptive font sizing so long glosses fit ROW_H."""
    if not eng_str:
        return
    max_eng_w = 200.0
    max_eng_h = ROW_H - 14.0
    latin_reg_ttf = fonts["latin_reg_ttf"]
    chosen_lines: list[str] = []
    chosen_lh = 30.0
    chosen_fsize = 26 * PT_SCALE

    for px_sz, lh in [(26, 30.0), (22, 25.0), (19, 21.5), (16, 18.0), (14, 15.5)]:
        pil_e = ImageFont.truetype(latin_reg_ttf, px_sz)
        lines = wrap_text_pil(eng_str, pil_e, max_eng_w)
        if len(lines) * lh <= max_eng_h or px_sz == 14:
            chosen_lines = lines
            chosen_lh = lh
            chosen_fsize = px_sz * PT_SCALE
            break

    start_ey = ymid - (len(chosen_lines) - 1) * chosen_lh / 2.0
    for i_line, el in enumerate(chosen_lines):
        ax.text(
            LEFT_X1 - 14.0,
            start_ey + i_line * chosen_lh,
            el,
            fontproperties=fonts["fp_eng"],
            fontsize=chosen_fsize,
            color=(0.08, 0.08, 0.08),
            ha="right",
            va="center",
        )


def _render_practice_grid(ax: Any, y0: float, y1: float, ymid: float) -> None:
    """Renders the right-side Pinyin box and 5 2x2 character practice squares."""
    border_dark = (0.15, 0.15, 0.15)
    crosshair_grey = (0.74, 0.74, 0.74)
    ax.add_patch(Rectangle((PRACTICE_X0, y0), PINYIN_BOX_W, ROW_H, fill=False, edgecolor=border_dark, linewidth=1.4))
    baseline_y = y0 + ROW_H * 0.68
    ax.plot([PRACTICE_X0 + 18, GRID_X0 - 18], [baseline_y, baseline_y], color=crosshair_grey, linewidth=1.2)

    for sq in range(NUM_SQUARES):
        sx0 = GRID_X0 + sq * SQUARE_W
        sx1 = sx0 + SQUARE_W
        sxmid = 0.5 * (sx0 + sx1)
        ax.plot([sx0, sx1], [ymid, ymid], color=crosshair_grey, linewidth=1.1, zorder=1)
        ax.plot([sxmid, sxmid], [y0, y1], color=crosshair_grey, linewidth=1.1, zorder=1)
        ax.add_patch(Rectangle((sx0, y0), SQUARE_W, ROW_H, fill=False, edgecolor=border_dark, linewidth=1.8, zorder=3))


def _render_sheet_headers(ax: Any, fp_header: Any) -> None:
    """Renders column headers across the top of the practice sheet."""
    header_y = 82.0
    hdr_color = (0.62, 0.62, 0.62)
    hdr_size = 19 * PT_SCALE
    headers: list[tuple[float, str, str]] = [
        ((NO_X0 + NO_X1) / 2, "NO.", "center"),
        (135.0, "PRINTED  +  MY WRITING", "left"),
        (630.0, "MENTAL HOOK", "left"),
        (985.0, "PINYIN", "left"),
        (LEFT_X1 - 15.0, "ENGLISH", "right"),
        (PRACTICE_X0 + PINYIN_BOX_W / 2, "PINYIN", "center"),
        (GRID_X0 + (NUM_SQUARES * SQUARE_W) / 2, "CHARACTERS", "center"),
    ]
    for x_pos, text, align in headers:
        ax.text(
            x_pos,
            header_y,
            text,
            fontproperties=fp_header,
            fontsize=hdr_size,
            color=hdr_color,
            ha=align,
            va="center",
        )


def _group_header_indices(rows: list[dict[str, Any]]) -> dict[int, str]:
    """Maps the starting row index of each contiguous non-empty group to its header label."""
    headers: dict[int, str] = {}
    last_group: str | None = None
    for idx, row in enumerate(rows):
        group_name = str(row.get("group") or "").strip() if row else ""
        if group_name and group_name != last_group:
            headers[idx] = group_name
            last_group = group_name
    return headers


def render_continuous_sheet(rows: list[dict[str, Any]], fonts: dict[str, Any]) -> Any:
    """Renders a continuous N-row vector practice sheet figure."""
    n_rows = len(rows)
    group_headers = _group_header_indices(rows)
    extra_group_gaps = sum(1 for idx in group_headers if idx > 0)
    page_h = (
        TOP_START_Y + n_rows * ROW_H + max(0, n_rows - 1) * ROW_GAP + extra_group_gaps * GROUP_EXTRA_GAP + BOTTOM_MARGIN
    )

    fig = plt.figure(figsize=(PAGE_W / 100.0, page_h / 100.0), facecolor="white")
    ax = fig.add_axes((0.0, 0.0, 1.0, 1.0))
    ax.set_xlim(0, PAGE_W)
    ax.set_ylim(page_h, 0)
    ax.axis("off")

    _render_sheet_headers(ax, fonts["fp_header"])
    cur_y = TOP_START_Y
    border_dark = (0.15, 0.15, 0.15)
    divider_light = (0.90, 0.90, 0.90)

    for idx, item in enumerate(rows):
        if idx in group_headers:
            if idx > 0:
                cur_y += GROUP_EXTRA_GAP
            ax.text(
                LEFT_X0 + 4,
                cur_y - 10,
                group_headers[idx],
                fontproperties=fonts["fp_group"],
                fontsize=18 * PT_SCALE,
                color=(0.58, 0.58, 0.58),
                ha="left",
                va="center",
            )

        y0 = cur_y
        y1 = y0 + ROW_H
        ymid = 0.5 * (y0 + y1)

        ax.text(
            (NO_X0 + NO_X1) / 2,
            ymid,
            f"{idx + 1}.",
            fontproperties=fonts["fp_no"],
            fontsize=26 * PT_SCALE,
            color=(0.50, 0.50, 0.50),
            ha="center",
            va="center",
        )
        ax.add_patch(
            Rectangle((LEFT_X0, y0), LEFT_X1 - LEFT_X0, ROW_H, fill=False, edgecolor=border_dark, linewidth=1.4)
        )
        for div_x in (618.0, 972.0, 1215.0):
            ax.plot([div_x, div_x], [y0 + 12, y1 - 12], color=divider_light, linewidth=1.2)

        if item:
            _render_printed_and_crop(ax, item, ymid, fonts)
            _render_mental_hook(ax, str(item.get("hook") or ""), ymid, fonts)
            render_pinyin_zone(
                ax,
                list(item.get("pinyin") or []),
                985.0,
                ymid,
                205.0,
                fonts["fp_pinyin"],
                fonts.get("latin_bold_ttf"),
            )
            _render_english_zone(ax, str(item.get("eng") or ""), ymid, fonts)

        _render_practice_grid(ax, y0, y1, ymid)
        cur_y = y1 + ROW_GAP

    return fig


def build_widget_html(spec_data: dict[str, Any], title: str = "Edit Mental Hooks") -> str:
    """Builds the self-contained interactive HTML mental hook editor widget."""
    items_js = []
    for idx, row in enumerate(spec_data.get("rows", []), 1):
        pinyin_disp = " ".join(str(s) for s, _ in row.get("pinyin", [])) or str(row.get("pinyin_raw", ""))
        items_js.append(
            {
                "no": idx,
                "char": row.get("char", ""),
                "pinyin": pinyin_disp,
                "eng": row.get("eng", ""),
                "hook": row.get("hook", ""),
            }
        )
    items_json = json.dumps(items_js, ensure_ascii=False)
    safe_title = html.escape(title)
    btn_cls = (
        "px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-[var(--primary)] "
        "text-[var(--primary-foreground)] hover:opacity-90 transition cursor-pointer shrink-0"
    )
    ta_cls = (
        "w-full h-20 bg-[var(--background)] text-[var(--foreground)] "
        "border border-[var(--primary)] rounded-md p-2 text-xs font-mono"
    )
    inp_cls = (
        "flex-1 bg-[var(--background)] text-[var(--foreground)] border border-[var(--border)] "
        "rounded-md px-2.5 py-1.5 text-xs focus:outline-none focus:ring-1 focus:ring-[var(--primary)]"
    )
    return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8" />
  <script src="https://www.gstatic.com/antigravity/web/dev/tailwindcss.min.js"></script>
</head>
<body class="bg-transparent text-[var(--foreground)] antialiased p-2">
  <div class="bg-[var(--card)] text-[var(--foreground)] border border-[var(--border)] rounded-xl p-3.5 shadow-sm">
    <div class="flex items-center justify-between mb-2.5 pb-2 border-b border-[var(--border)]">
      <div>
        <h3 class="text-[var(--foreground)] font-semibold text-sm">{safe_title}</h3>
        <p class="text-[var(--muted-foreground)] text-xs">
          Trim or write your own hook, then click <b>Copy for Chat</b> and paste into your reply.
        </p>
      </div>
      <button id="copyBtn" onclick="copyHooks()" class="{btn_cls}">
        Copy for Chat
      </button>
    </div>
    <div id="fallbackBox" class="hidden mb-2.5">
      <p class="text-xs text-[var(--muted-foreground)] mb-1">
        Press <b>Cmd/Ctrl+C</b> to copy the selected text below:
      </p>
      <textarea id="fallbackTextarea" readonly class="{ta_cls}"></textarea>
    </div>
    <div id="rowsContainer" class="space-y-2 max-h-[380px] overflow-y-auto pr-1"></div>
  </div>
  <script>
    const items = {items_json};
    const container = document.getElementById("rowsContainer");
    items.forEach((item, idx) => {{
      const row = document.createElement("div");
      row.className = "flex items-center gap-3 py-1 border-b border-[var(--border)]/40 last:border-none";
      const safeEng = item.eng.replace(/"/g, '&quot;');
      const safeHook = item.hook.replace(/"/g, '&quot;');
      row.innerHTML = `
        <span class="w-5 text-[var(--muted-foreground)] text-xs text-right shrink-0">${{item.no}}.</span>
        <div class="w-28 shrink-0 flex items-center justify-start">
          <span class="text-2xl font-serif tracking-wide leading-none select-all">${{item.char}}</span>
        </div>
        <div class="w-28 shrink-0 leading-tight">
          <div class="text-xs font-semibold text-[var(--foreground)]">${{item.pinyin}}</div>
          <div class="text-xs text-[var(--muted-foreground)] truncate" title="${{safeEng}}">${{item.eng}}</div>
        </div>
        <input
          type="text"
          id="hook-${{idx}}"
          value="${{safeHook}}"
          class="{inp_cls}"
        />
      `;
      container.appendChild(row);
    }});
    function copyHooks() {{
      const lines = items.map((item, idx) => {{
        const val = document.getElementById(`hook-${{idx}}`).value.trim();
        return `${{item.char}} | ${{val}}`;
      }});
      const out = lines.join("\\n");
      const tempTa = document.createElement("textarea");
      tempTa.value = out;
      tempTa.style.position = "fixed";
      tempTa.style.left = "-9999px";
      document.body.appendChild(tempTa);
      tempTa.focus();
      tempTa.select();
      let copied = false;
      try {{ copied = document.execCommand("copy"); }} catch (e) {{ copied = false; }}
      document.body.removeChild(tempTa);
      const btn = document.getElementById("copyBtn");
      if (copied) {{
        btn.textContent = "Copied! Paste in chat";
        setTimeout(() => {{ btn.textContent = "Copy for Chat"; }}, 2200);
      }} else {{
        const fbBox = document.getElementById("fallbackBox");
        const fbTa = document.getElementById("fallbackTextarea");
        fbBox.classList.remove("hidden");
        fbTa.value = out;
        fbTa.focus();
        fbTa.select();
        btn.textContent = "Press Cmd/Ctrl+C below";
      }}
    }}
  </script>
</body>
</html>
"""


def apply_hooks_override(spec_data: dict[str, Any], hooks_raw_text: str) -> None:
    """Updates row hooks in spec_data from lines formatted as 'Character | Hook text'."""
    hook_map: dict[str, str] = {}
    for line in hooks_raw_text.splitlines():
        stripped = line.strip()
        if not stripped or "|" not in stripped:
            continue
        ch, hk = stripped.split("|", 1)
        hook_map[ch.strip()] = hk.strip()

    for row in spec_data.get("rows", []):
        char_key = str(row.get("char") or "")
        if char_key in hook_map:
            row["hook"] = hook_map[char_key]


def _load_font_bundle() -> dict[str, Any]:
    """Loads CJK and Latin font properties and PIL font instances for PDF rendering."""
    songti_ttf = resolve_cjk_ttf()
    latin_reg_ttf = resolve_latin_ttf(bold=False, italic=False)
    latin_bold_ttf = resolve_latin_ttf(bold=True, italic=False)
    latin_italic_ttf = resolve_latin_ttf(bold=False, italic=True)
    return {
        "songti_ttf": songti_ttf,
        "latin_reg_ttf": latin_reg_ttf,
        "latin_bold_ttf": latin_bold_ttf,
        "latin_italic_ttf": latin_italic_ttf,
        "fp_hanzi": font_manager.FontProperties(fname=songti_ttf),
        "fp_pinyin": font_manager.FontProperties(fname=latin_bold_ttf),
        "fp_hook": font_manager.FontProperties(fname=latin_italic_ttf),
        "fp_eng": font_manager.FontProperties(fname=latin_reg_ttf),
        "fp_group": font_manager.FontProperties(fname=latin_reg_ttf),
        "fp_header": font_manager.FontProperties(fname=latin_bold_ttf),
        "fp_no": font_manager.FontProperties(fname=latin_reg_ttf),
        "pil_hook": ImageFont.truetype(latin_italic_ttf, 25),
    }


def _resolve_quiz_output_path(out_arg: str) -> Path:
    """Resolves a quiz output path relative to QUIZES_DIR (bare or quizes/*) or WORKSPACE_ROOT."""
    if os.path.isabs(out_arg):
        return Path(out_arg)
    normalized = out_arg.replace("\\", "/")
    if normalized.startswith("quizes/"):
        return Path(QUIZES_DIR) / normalized.removeprefix("quizes/")
    if "/" not in normalized:
        return Path(QUIZES_DIR) / normalized
    return Path(WORKSPACE_ROOT) / out_arg


def main() -> None:
    """CLI entry point for generating vector quiz practice PDFs or inline HTML hook widgets."""
    parser = argparse.ArgumentParser(description="Generate vector quiz practice sheet PDF or inline hook editor HTML.")
    parser.add_argument("--spec", required=True, help="Path to quiz_spec.json")
    parser.add_argument("--out", default="", help="Output PDF path (e.g. 'quizes/chapter 7 quiz 2.pdf')")
    parser.add_argument("--png", default="", help="Optional output PNG path")
    parser.add_argument("--emit-widget-html", default="", help="Output path for inline HTML hook editor widget")
    parser.add_argument("--widget-title", default="Edit Mental Hooks", help="Header title for inline HTML widget")
    parser.add_argument("--hooks-text", default="", help="Newline-separated 'Char | Hook' lines")
    parser.add_argument("--hooks-file", default="", help="Path to text file containing 'Char | Hook' lines")
    args = parser.parse_args()

    spec_path = Path(args.spec)
    spec_data = json.loads(spec_path.read_text(encoding="utf-8"))

    if args.hooks_file and Path(args.hooks_file).exists():
        apply_hooks_override(spec_data, Path(args.hooks_file).read_text(encoding="utf-8"))
        spec_path.write_text(json.dumps(spec_data, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.hooks_text:
        apply_hooks_override(spec_data, args.hooks_text)
        spec_path.write_text(json.dumps(spec_data, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.emit_widget_html:
        html_content = build_widget_html(spec_data, title=args.widget_title)
        widget_path = Path(args.emit_widget_html)
        widget_path.parent.mkdir(parents=True, exist_ok=True)
        widget_path.write_text(html_content, encoding="utf-8")
        print(f"Emitted widget HTML to {args.emit_widget_html}")

    if args.out:
        fonts = _load_font_bundle()
        rows = spec_data.get("rows", [])
        out_abs = _resolve_quiz_output_path(args.out)
        out_abs.parent.mkdir(parents=True, exist_ok=True)

        fig = render_continuous_sheet(rows, fonts)
        fig.savefig(str(out_abs), format="pdf", dpi=300)
        if args.png:
            png_abs = _resolve_quiz_output_path(args.png)
            png_abs.parent.mkdir(parents=True, exist_ok=True)
            fig.savefig(str(png_abs), format="png", dpi=150)
            print(f"Saved PNG to {png_abs}")
        plt.close(fig)
        print(f"Saved continuous {len(rows)}-row true vector PDF to {out_abs}")


if __name__ == "__main__":
    main()
