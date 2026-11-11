#!/usr/bin/env python3
"""
generate_quiz_pdf.py
Generates the 100% True Vector Handwriting Quiz Practice Sheet PDF (Track F)
and optionally emits the interactive inline HTML hook-editor widget.

Usage (requires Pillow, numpy, fontTools, matplotlib):
  python3 .agents/skills/quiz-prep/scripts/generate_quiz_pdf.py \
    --spec scratch/quiz_spec.json \
    --out "quizes/chapter 7 quiz 2.pdf"
"""

import os
import sys
import json
import html
import tempfile
import argparse
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from fontTools.ttLib import TTFont
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import Rectangle
from matplotlib.backends.backend_pdf import PdfPages

# Enforce TrueType vector font outlines (Type 42) and native-resolution crop embedding
matplotlib.rcParams["pdf.fonttype"] = 42
matplotlib.rcParams["ps.fonttype"] = 42
matplotlib.rcParams["image.composite_image"] = False

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "scripts")))
from shared import WORKSPACE_ROOT, resolve_media_path  # noqa: E402

TONE_COLORS = {
    1: (25/255, 110/255, 230/255),   # Tone 1: Blue
    2: (225/255, 55/255, 65/255),    # Tone 2: Red
    3: (225/255, 145/255, 0/255),    # Tone 3: Orange / Gold
    4: (40/255, 155/255, 70/255),    # Tone 4: Green
    5: (30/255, 150/255, 160/255),   # Tone 5 (Neutral): Teal
}

def resolve_cjk_ttf():
    """Resolves a Traditional Chinese TrueType font across macOS, Windows, and Linux."""
    env_font = os.environ.get("MANDARIN_CJK_FONT")
    if env_font and os.path.exists(env_font):
        return env_font

    # macOS Songti TC Bold (extracted from TTC to standalone TTF for Type 42 PDF embedding)
    mac_ttc = "/System/Library/Fonts/Supplemental/Songti.ttc"
    if os.path.exists(mac_ttc):
        ttf_path = os.path.join(tempfile.gettempdir(), "Songti_TC_Bold.ttf")
        if not os.path.exists(ttf_path):
            f = TTFont(mac_ttc, fontNumber=1)
            f.save(ttf_path)
        return ttf_path

    # Windows & Linux CJK candidates
    candidates = [
        ("C:/Windows/Fonts/msjhbd.ttc", 0, "MSJhengHei_Bold.ttf"),
        ("C:/Windows/Fonts/mingliub.ttc", 0, "MingLiU_TC.ttf"),
        ("C:/Windows/Fonts/kaiu.ttf", None, None),
        ("/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc", 0, "NotoSerifCJK_Bold.ttf"),
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 0, "NotoSansCJK_Bold.ttf"),
    ]
    for path, font_idx, out_name in candidates:
        if os.path.exists(path):
            if font_idx is None:
                return path
            ttf_path = os.path.join(tempfile.gettempdir(), out_name)
            if not os.path.exists(ttf_path):
                f = TTFont(path, fontNumber=font_idx)
                f.save(ttf_path)
            return ttf_path

    return font_manager.findfont(font_manager.FontProperties(family=["Songti TC", "PMingLiU", "Microsoft JhengHei", "Noto Serif CJK TC", "sans-serif"]))


def resolve_latin_ttf(bold=False, italic=False):
    """Resolves a clean Latin sans-serif TTF across macOS, Windows, and Linux."""
    if bold and italic:
        candidates = [
            "/System/Library/Fonts/Supplemental/Arial Bold Italic.ttf",
            "C:/Windows/Fonts/arialbi.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-BoldItalic.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-BoldOblique.ttf",
        ]
    elif bold:
        candidates = [
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
    elif italic:
        candidates = [
            "/System/Library/Fonts/Supplemental/Arial Italic.ttf",
            "C:/Windows/Fonts/ariali.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Italic.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf",
        ]
    else:
        candidates = [
            "/System/Library/Fonts/Supplemental/Arial.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    for p in candidates:
        if os.path.exists(p):
            return p
    weight = "bold" if bold else "normal"
    style = "italic" if italic else "normal"
    return font_manager.findfont(font_manager.FontProperties(family="sans-serif", weight=weight, style=style))

def trim_handwriting_crop(jpg_path, char_count):
    """
    Detects the actual black outer box borders of the target row and character boxes
    using row/column darkness projections, removing any neighboring row fragments,
    left info-box borders, or extra empty grid cells on the right.
    """
    img = Image.open(jpg_path).convert("RGB")
    gray = np.array(img.convert("L"))
    H, W = gray.shape

    dark = (gray < 140).astype(np.float32)
    row_proj = dark.mean(axis=1)

    h_peaks = np.where(row_proj > 0.45)[0]
    def group_lines(idxs, gap=8):
        if len(idxs) == 0:
            return []
        groups = [[idxs[0]]]
        for i in idxs[1:]:
            if i - groups[-1][-1] <= gap:
                groups[-1].append(i)
            else:
                groups.append([i])
        return [(g[0], g[-1], int(round(np.mean(g)))) for g in groups]

    h_lines = group_lines(h_peaks)
    best_top, best_bot = int(H * 0.12), int(H * 0.88)
    for i in range(len(h_lines)):
        for j in range(i + 1, len(h_lines)):
            span = h_lines[j][2] - h_lines[i][2]
            if 210 <= span <= 245:
                best_top = max(0, h_lines[i][0] - 1)
                best_bot = min(H, h_lines[j][1] + 2)
                break

    sub_dark = (gray[best_top:best_bot, :] < 140).astype(np.float32)
    v_proj = sub_dark.mean(axis=0)
    v_peaks = np.where(v_proj > 0.65)[0]
    v_lines = group_lines(v_peaks)

    left_candidates = [vl for vl in v_lines if vl[2] < W * 0.35]
    if left_candidates:
        best_left_line = left_candidates[0]
        if len(left_candidates) >= 2 and 30 <= (left_candidates[1][2] - left_candidates[0][2]) <= 95:
            best_left_line = left_candidates[1]
        best_left = max(0, best_left_line[0] - 1)
        box_w_est = 240.0
        for vl in v_lines:
            d = vl[2] - best_left_line[2]
            if 205 <= d <= 275:
                box_w_est = float(d)
                break
        target_right_x = best_left_line[2] + char_count * box_w_est
        closest_vl = min(v_lines, key=lambda vl: abs(vl[2] - target_right_x))
        if abs(closest_vl[2] - target_right_x) <= 35:
            best_right = min(W, closest_vl[1] + 2)
        else:
            best_right = min(W, int(round(target_right_x)) + 2)
    else:
        best_left, best_right = int(W * 0.08), int(W * 0.92)

    return img.crop((best_left, best_top, best_right, best_bot))

def wrap_text_pil(text, pil_font, max_width):
    dummy = ImageDraw.Draw(Image.new("L", (10, 10)))
    words = text.split()
    lines = []
    cur = ""
    for w in words:
        test = (cur + " " + w).strip()
        bbox = dummy.textbbox((0, 0), test, font=pil_font)
        if bbox[2] - bbox[0] <= max_width or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines

def measure_pil_width(text, pil_font):
    dummy = ImageDraw.Draw(Image.new("L", (10, 10)))
    bbox = dummy.textbbox((0, 0), text, font=pil_font)
    return bbox[2] - bbox[0]

def render_pinyin_zone(ax, syllables, x_start, ymid, max_w, fp_pinyin, pt_scale, latin_bold_ttf=None):
    """
    Auto-fits color-coded Pinyin syllables inside max_w:
    - 1-3 syllables that fit at 36px -> single line at 36px (or scaled 31px / 27px)
    - 4+ syllables or very wide -> wraps into 2 balanced lines at 28px
    """
    if not syllables:
        return
    bold_ttf = latin_bold_ttf or resolve_latin_ttf(bold=True)
    for px_size, syl_gap in [(36, 12.0), (31, 10.0), (27, 9.0)]:
        pil_f = ImageFont.truetype(bold_ttf, px_size)
        widths = [measure_pil_width(s, pil_f) for s, _ in syllables]
        total_w = sum(widths) + syl_gap * max(0, len(syllables) - 1)
        if total_w <= max_w and len(syllables) <= 3:
            px_cur = x_start
            for (syl, tone), w in zip(syllables, widths):
                color = TONE_COLORS.get(int(tone), TONE_COLORS[5])
                ax.text(px_cur, ymid, syl, fontproperties=fp_pinyin, fontsize=px_size * pt_scale, color=color, ha="left", va="center")
                px_cur += w + syl_gap
            return

    px_size = 28
    syl_gap = 10.0
    pil_f = ImageFont.truetype(bold_ttf, px_size)
    mid_idx = (len(syllables) + 1) // 2
    lines = [syllables[:mid_idx], syllables[mid_idx:]]
    line_h = 33.0
    start_y = ymid - 0.5 * line_h
    for line_i, line_syls in enumerate(lines):
        px_cur = x_start
        ly = start_y + line_i * line_h
        for syl, tone in line_syls:
            color = TONE_COLORS.get(int(tone), TONE_COLORS[5])
            ax.text(px_cur, ly, syl, fontproperties=fp_pinyin, fontsize=px_size * pt_scale, color=color, ha="left", va="center")
            px_cur += measure_pil_width(syl, pil_f) + syl_gap

def render_continuous_sheet(rows, fonts):
    PAGE_W = 2400.0
    ROW_H = 136.0
    ROW_GAP = 36.0
    GROUP_EXTRA_GAP = 10.0
    TOP_START_Y = 118.0
    BOTTOM_MARGIN = 80.0
    PT_SCALE = 72.0 / 100.0

    n_rows = len(rows)
    extra_group_gaps = sum(1 for idx, r in enumerate(rows) if idx > 0 and r.get("group"))
    PAGE_H = TOP_START_Y + n_rows * ROW_H + max(0, n_rows - 1) * ROW_GAP + extra_group_gaps * GROUP_EXTRA_GAP + BOTTOM_MARGIN

    fig = plt.figure(figsize=(PAGE_W / 100.0, PAGE_H / 100.0), facecolor="white")
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, PAGE_W)
    ax.set_ylim(PAGE_H, 0)
    ax.axis("off")

    songti_ttf = fonts["songti_ttf"]
    fp_hanzi = fonts["fp_hanzi"]
    fp_pinyin = fonts["fp_pinyin"]
    fp_hook = fonts["fp_hook"]
    fp_eng = fonts["fp_eng"]
    fp_group = fonts["fp_group"]
    fp_header = fonts["fp_header"]
    fp_no = fonts["fp_no"]
    pil_hook = fonts["pil_hook"]
    pil_eng = fonts["pil_eng"]

    NO_X0, NO_X1 = 45.0, 115.0
    LEFT_X0, LEFT_X1 = 120.0, 1445.0
    PRACTICE_X0 = 1475.0
    PINYIN_BOX_W = 220.0
    GRID_X0 = PRACTICE_X0 + PINYIN_BOX_W  # 1695
    NUM_SQUARES = 5
    SQUARE_W = 130.0

    header_y = 82.0
    hdr_color = (0.62, 0.62, 0.62)
    hdr_size = 19 * PT_SCALE
    ax.text((NO_X0 + NO_X1) / 2, header_y, "NO.", fontproperties=fp_header, fontsize=hdr_size, color=hdr_color, ha="center", va="center")
    ax.text(135, header_y, "PRINTED  +  MY WRITING", fontproperties=fp_header, fontsize=hdr_size, color=hdr_color, ha="left", va="center")
    ax.text(630, header_y, "MENTAL HOOK", fontproperties=fp_header, fontsize=hdr_size, color=hdr_color, ha="left", va="center")
    ax.text(985, header_y, "PINYIN", fontproperties=fp_header, fontsize=hdr_size, color=hdr_color, ha="left", va="center")
    ax.text(LEFT_X1 - 15, header_y, "ENGLISH", fontproperties=fp_header, fontsize=hdr_size, color=hdr_color, ha="right", va="center")
    ax.text(PRACTICE_X0 + PINYIN_BOX_W / 2, header_y, "PINYIN", fontproperties=fp_header, fontsize=hdr_size, color=hdr_color, ha="center", va="center")
    ax.text(GRID_X0 + (NUM_SQUARES * SQUARE_W) / 2, header_y, "CHARACTERS", fontproperties=fp_header, fontsize=hdr_size, color=hdr_color, ha="center", va="center")

    cur_y = TOP_START_Y
    border_dark = (0.15, 0.15, 0.15)
    divider_light = (0.90, 0.90, 0.90)
    crosshair_grey = (0.74, 0.74, 0.74)

    for idx, item in enumerate(rows):
        global_no = idx + 1

        if item and item.get("group"):
            if idx > 0:
                cur_y += GROUP_EXTRA_GAP
            ax.text(LEFT_X0 + 4, cur_y - 10, item["group"], fontproperties=fp_group, fontsize=18 * PT_SCALE, color=(0.58, 0.58, 0.58), ha="left", va="center")

        y0 = cur_y
        y1 = y0 + ROW_H
        ymid = 0.5 * (y0 + y1)

        # 0. "No." Enumeration on the very left (1., 2., 3., ...)
        ax.text((NO_X0 + NO_X1) / 2, ymid, f"{global_no}.", fontproperties=fp_no, fontsize=26 * PT_SCALE, color=(0.50, 0.50, 0.50), ha="center", va="center")

        # 1. Left Info Box outline
        ax.add_patch(Rectangle((LEFT_X0, y0), LEFT_X1 - LEFT_X0, ROW_H, fill=False, edgecolor=border_dark, linewidth=1.4))
        for div_x in (618.0, 972.0, 1215.0):
            ax.plot([div_x, div_x], [y0 + 12, y1 - 12], color=divider_light, linewidth=1.2)

        if item:
            char_str = item["char"]
            n_chars = len(char_str)

            # Zone 1A: Adaptive Printed Font (1-2 chars: 68px, 3 chars: 52px, 4+ chars: 2 stacked lines at 46px)
            px = LEFT_X0 + 18.0
            if n_chars <= 3:
                hanzi_px_size = 68 if n_chars <= 2 else 52
                pil_h = ImageFont.truetype(songti_ttf, hanzi_px_size)
                pw = measure_pil_width(char_str, pil_h)
                ax.text(px, ymid, char_str, fontproperties=fp_hanzi, fontsize=hanzi_px_size * PT_SCALE, color=(0.08, 0.08, 0.08), ha="left", va="center")
            else:
                hanzi_px_size = 46
                pil_h = ImageFont.truetype(songti_ttf, hanzi_px_size)
                mid_c = (n_chars + 1) // 2
                c_line1, c_line2 = char_str[:mid_c], char_str[mid_c:]
                pw = max(measure_pil_width(c_line1, pil_h), measure_pil_width(c_line2, pil_h))
                ax.text(px, ymid - 26.0, c_line1, fontproperties=fp_hanzi, fontsize=hanzi_px_size * PT_SCALE, color=(0.08, 0.08, 0.08), ha="left", va="center")
                ax.text(px, ymid + 26.0, c_line2, fontproperties=fp_hanzi, fontsize=hanzi_px_size * PT_SCALE, color=(0.08, 0.08, 0.08), ha="left", va="center")

            # Zone 1B: User's Handwriting Crop from my-writing/
            rel_crop = item.get("crop_path", "")
            crop_path = resolve_media_path(rel_crop) if rel_crop else ""
            if rel_crop and os.path.exists(crop_path):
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

            # Zone 2: Mental Hook (Vector text, No Hanzi!)
            hook_str = item.get("hook", "")
            if hook_str:
                hook_lines = wrap_text_pil(hook_str, pil_hook, 320)
                if len(hook_lines) >= 4:
                    pil_hook_sm = fonts["pil_hook_sm"]
                    hook_lines = wrap_text_pil(hook_str, pil_hook_sm, 320)
                    line_h = 24.0
                    hk_fsize = 21 * PT_SCALE
                else:
                    line_h = 29.0
                    hk_fsize = 25 * PT_SCALE
                start_hy = ymid - (len(hook_lines) - 1) * line_h / 2.0
                for i_line, hl in enumerate(hook_lines):
                    ax.text(630.0, start_hy + i_line * line_h, hl, fontproperties=fp_hook, fontsize=hk_fsize, color=(0.28, 0.28, 0.28), ha="left", va="center")

            # Zone 3: Adaptive Color-coded Pinyin
            render_pinyin_zone(ax, item.get("pinyin", []), 985.0, ymid, 205.0, fp_pinyin, PT_SCALE, fonts.get("latin_bold_ttf"))

            # Zone 4: English (Right-aligned against LEFT_X1 - 15)
            eng_str = item.get("eng", "")
            if eng_str:
                eng_lines = wrap_text_pil(eng_str, pil_eng, 200)
                eng_line_h = 30.0
                start_ey = ymid - (len(eng_lines) - 1) * eng_line_h / 2.0
                for i_line, el in enumerate(eng_lines):
                    ax.text(LEFT_X1 - 14.0, start_ey + i_line * eng_line_h, el, fontproperties=fp_eng, fontsize=26 * PT_SCALE, color=(0.08, 0.08, 0.08), ha="right", va="center")

        # 2. Right Practice Area:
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

        cur_y = y1 + ROW_GAP

    return fig

def build_widget_html(spec_data, title="Edit Mental Hooks"):
    items_js = []
    for idx, row in enumerate(spec_data.get("rows", []), 1):
        pinyin_disp = " ".join(s for s, _ in row.get("pinyin", [])) or row.get("pinyin_raw", "")
        items_js.append({
            "no": idx,
            "char": row.get("char", ""),
            "pinyin": pinyin_disp,
            "eng": row.get("eng", ""),
            "hook": row.get("hook", ""),
        })
    items_json = json.dumps(items_js, ensure_ascii=False)
    safe_title = html.escape(title)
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
        <p class="text-[var(--muted-foreground)] text-xs">Trim or write your own hook, then click <b>Copy for Chat</b> and paste into your reply.</p>
      </div>
      <button id="copyBtn" onclick="copyHooks()" class="px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-[var(--primary)] text-[var(--primary-foreground)] hover:opacity-90 transition cursor-pointer shrink-0">
        Copy for Chat
      </button>
    </div>

    <div id="fallbackBox" class="hidden mb-2.5">
      <p class="text-xs text-[var(--muted-foreground)] mb-1">Press <b>Cmd/Ctrl+C</b> to copy the selected text below:</p>
      <textarea id="fallbackTextarea" readonly class="w-full h-20 bg-[var(--background)] text-[var(--foreground)] border border-[var(--primary)] rounded-md p-2 text-xs font-mono"></textarea>
    </div>

    <div id="rowsContainer" class="space-y-2 max-h-[380px] overflow-y-auto pr-1"></div>
  </div>

  <script>
    const items = {items_json};

    const container = document.getElementById("rowsContainer");
    items.forEach((item, idx) => {{
      const row = document.createElement("div");
      row.className = "flex items-center gap-3 py-1 border-b border-[var(--border)]/40 last:border-none";
      row.innerHTML = `
        <span class="w-5 text-[var(--muted-foreground)] text-xs text-right shrink-0">${{item.no}}.</span>
        <div class="w-28 shrink-0 flex items-center justify-start">
          <span class="text-2xl font-serif tracking-wide leading-none select-all">${{item.char}}</span>
        </div>
        <div class="w-28 shrink-0 leading-tight">
          <div class="text-xs font-semibold text-[var(--foreground)]">${{item.pinyin}}</div>
          <div class="text-xs text-[var(--muted-foreground)] truncate" title="${{item.eng.replace(/"/g, '&quot;')}}">${{item.eng}}</div>
        </div>
        <input
          type="text"
          id="hook-${{idx}}"
          value="${{item.hook.replace(/"/g, '&quot;')}}"
          class="flex-1 bg-[var(--background)] text-[var(--foreground)] border border-[var(--border)] rounded-md px-2.5 py-1.5 text-xs focus:outline-none focus:ring-1 focus:ring-[var(--primary)]"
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
      try {{
        copied = document.execCommand("copy");
      }} catch (e) {{
        copied = false;
      }}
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

def apply_hooks_override(spec_data, hooks_raw_text):
    """
    Updates row hooks in spec_data from lines formatted as:
      Character | Hook text
    """
    hook_map = {}
    for line in hooks_raw_text.splitlines():
        line = line.strip()
        if not line or "|" not in line:
            continue
        ch, hk = line.split("|", 1)
        hook_map[ch.strip()] = hk.strip()

    for row in spec_data.get("rows", []):
        c = row.get("char", "")
        if c in hook_map:
            row["hook"] = hook_map[c]

def main():
    parser = argparse.ArgumentParser(description="Generate vector quiz practice sheet PDF or inline hook editor HTML.")
    parser.add_argument("--spec", required=True, help="Path to quiz_spec.json")
    parser.add_argument("--out", default="", help="Output PDF path (e.g. 'quizes/chapter 7 quiz 2.pdf')")
    parser.add_argument("--png", default="", help="Optional output PNG path (e.g. 'quizes/chapter 7 quiz 2.png')")
    parser.add_argument("--emit-widget-html", default="", help="Output path for the inline HTML hook editor widget")
    parser.add_argument("--widget-title", default="Edit Mental Hooks", help="Header title for the inline HTML widget")
    parser.add_argument("--hooks-text", default="", help="Newline-separated 'Char | Hook' lines pasted by the user")
    parser.add_argument("--hooks-file", default="", help="Path to text file containing 'Char | Hook' lines")
    args = parser.parse_args()

    with open(args.spec, "r", encoding="utf-8") as f:
        spec_data = json.load(f)

    if args.hooks_file and os.path.exists(args.hooks_file):
        with open(args.hooks_file, "r", encoding="utf-8") as hf:
            apply_hooks_override(spec_data, hf.read())
        with open(args.spec, "w", encoding="utf-8") as f:
            json.dump(spec_data, f, ensure_ascii=False, indent=2)

    if args.hooks_text:
        apply_hooks_override(spec_data, args.hooks_text)
        with open(args.spec, "w", encoding="utf-8") as f:
            json.dump(spec_data, f, ensure_ascii=False, indent=2)

    if args.emit_widget_html:
        html_content = build_widget_html(spec_data, title=args.widget_title)
        os.makedirs(os.path.dirname(os.path.abspath(args.emit_widget_html)), exist_ok=True)
        with open(args.emit_widget_html, "w", encoding="utf-8") as wf:
            wf.write(html_content)
        print(f"Emitted widget HTML to {args.emit_widget_html}")

    if args.out:
        songti_ttf = resolve_cjk_ttf()
        latin_reg_ttf = resolve_latin_ttf(bold=False, italic=False)
        latin_bold_ttf = resolve_latin_ttf(bold=True, italic=False)
        latin_italic_ttf = resolve_latin_ttf(bold=False, italic=True)
        fonts = {
            "songti_ttf": songti_ttf,
            "latin_bold_ttf": latin_bold_ttf,
            "fp_hanzi": font_manager.FontProperties(fname=songti_ttf),
            "fp_pinyin": font_manager.FontProperties(fname=latin_bold_ttf),
            "fp_hook": font_manager.FontProperties(fname=latin_italic_ttf),
            "fp_eng": font_manager.FontProperties(fname=latin_reg_ttf),
            "fp_group": font_manager.FontProperties(fname=latin_reg_ttf),
            "fp_header": font_manager.FontProperties(fname=latin_bold_ttf),
            "fp_no": font_manager.FontProperties(fname=latin_reg_ttf),
            "pil_hook": ImageFont.truetype(latin_italic_ttf, 25),
            "pil_hook_sm": ImageFont.truetype(latin_italic_ttf, 21),
            "pil_eng": ImageFont.truetype(latin_reg_ttf, 26),
        }

        rows = spec_data.get("rows", [])
        out_abs = args.out if os.path.isabs(args.out) else os.path.join(WORKSPACE_ROOT, args.out)
        os.makedirs(os.path.dirname(out_abs), exist_ok=True)

        fig = render_continuous_sheet(rows, fonts)
        fig.savefig(out_abs, format="pdf", dpi=300)
        if args.png:
            png_abs = args.png if os.path.isabs(args.png) else os.path.join(WORKSPACE_ROOT, args.png)
            os.makedirs(os.path.dirname(png_abs), exist_ok=True)
            fig.savefig(png_abs, format="png", dpi=150)
            print(f"Saved PNG to {png_abs}")
        plt.close(fig)

        print(f"Saved continuous {len(rows)}-row true vector PDF to {out_abs}")

if __name__ == "__main__":
    main()
