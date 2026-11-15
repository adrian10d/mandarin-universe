"""Renders per-chapter handwriting visual QA contact-sheet montages (PNG)."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from src.generate_quiz_pdf import resolve_cjk_ttf
from src.models import ChapterRef
from src.shared import (
    MY_WRITING_DIR,
    VOCABULARY_JSON,
    WORKSHEET_BOX_HEIGHT_PX,
    WORKSHEET_PAD_PX,
    clean_character_name,
    entry_chapter_ref,
    parse_chapter_ref_from_path,
    resolve_chapter_ref,
    resolve_cli_chapter_ref,
    resolve_writing_dir,
)

TILE_PAD = 14
HEADER_H = 38
OUTER_BORDER_COLOR = (220, 38, 38)
INNER_GUIDE_COLOR = (37, 99, 235)
HEADER_TEXT_COLOR = (17, 24, 39)
BG_COLOR = (255, 255, 255)


def discover_crop_files(chapter_dir: Path) -> list[Path]:
    """Returns sorted crop JPEG files in chapter_dir excluding temporary page/test scans."""
    if not chapter_dir.is_dir():
        return []
    return sorted(
        p
        for p in chapter_dir.iterdir()
        if p.is_file() and p.suffix.lower() == ".jpg" and not p.name.startswith(("page_", "test_"))
    )


def _infer_chapter_ref(
    book: str | None,
    chapter: int | str | ChapterRef | None,
    chapter_dir: Path,
) -> ChapterRef | None:
    """Infers composite ChapterRef from explicit args or chapter_dir path."""
    path_ref = parse_chapter_ref_from_path(chapter_dir)
    if chapter is None:
        return path_ref
    if isinstance(chapter, ChapterRef):
        return resolve_chapter_ref(chapter, book=book)
    if book is not None or ":" in str(chapter):
        return resolve_chapter_ref(chapter, book=book)
    if path_ref is not None and path_ref.chapter == int(chapter):
        return path_ref
    return resolve_chapter_ref(chapter)


def _load_pinyin_lookup(vocab_path: Path, target_ref: ChapterRef | None) -> dict[str, str]:
    """Builds a character -> pinyin lookup table prioritizing items in target (book, chapter)."""
    if not vocab_path.is_file():
        return {}
    try:
        items: Any = json.loads(vocab_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(items, list):
        return {}

    fallback: dict[str, str] = {}
    chapter_exact: dict[str, str] = {}
    for entry in items:
        if not isinstance(entry, dict):
            continue
        char = str(entry.get("character", "")).strip()
        pinyin = str(entry.get("pinyin", "")).strip()
        if not char or not pinyin:
            continue
        cleaned = clean_character_name(char)
        if target_ref is not None and entry_chapter_ref(entry) == target_ref:
            chapter_exact.setdefault(char, pinyin)
            chapter_exact.setdefault(cleaned, pinyin)
        fallback.setdefault(char, pinyin)
        fallback.setdefault(cleaned, pinyin)
    return {**fallback, **chapter_exact}


def _load_label_font(size: int = 16) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.truetype(resolve_cjk_ttf(), size=size)
    except OSError:
        return ImageFont.load_default()


def compute_inner_inset(
    img_height: int,
    *,
    raw_box_height: int = WORKSHEET_BOX_HEIGHT_PX,
    pad_px: int = WORKSHEET_PAD_PX,
) -> int:
    """Computes the post-scaling padding inset (approx 55px at 380px height)."""
    denominator = raw_box_height + 2 * pad_px
    if denominator <= 0:
        return 0
    return max(1, round(img_height * pad_px / denominator))


def _draw_dashed_segment(
    draw: ImageDraw.ImageDraw,
    start: tuple[int, int],
    end: tuple[int, int],
    *,
    color: tuple[int, int, int],
    width: int,
    dash: int = 8,
    gap: int = 6,
) -> None:
    x0, y0 = start
    x1, y1 = end
    step = dash + gap
    if x0 == x1:
        y = y0
        while y <= y1:
            draw.line([(x0, y), (x0, min(y + dash, y1))], fill=color, width=width)
            y += step
        return
    x = x0
    while x <= x1:
        draw.line([(x, y0), (min(x + dash, x1), y0)], fill=color, width=width)
        x += step


def _draw_dashed_rect(
    draw: ImageDraw.ImageDraw,
    bounds: tuple[int, int, int, int],
    *,
    color: tuple[int, int, int],
    width: int = 2,
) -> None:
    x0, y0, x1, y1 = bounds
    _draw_dashed_segment(draw, (x0, y0), (x1, y0), color=color, width=width)
    _draw_dashed_segment(draw, (x0, y1), (x1, y1), color=color, width=width)
    _draw_dashed_segment(draw, (x0, y0), (x0, y1), color=color, width=width)
    _draw_dashed_segment(draw, (x1, y0), (x1, y1), color=color, width=width)


def _format_tile_label(idx: int, stem: str, size: tuple[int, int], pinyin_map: dict[str, str]) -> str:
    lookup_key = clean_character_name(stem)
    pinyin = pinyin_map.get(stem) or pinyin_map.get(lookup_key)
    dim = f"{size[0]}x{size[1]}"
    if pinyin:
        return f"[#{idx}] {stem} ({pinyin}) {dim}"
    return f"[#{idx}] {stem} {dim}"


def _render_tile(
    canvas: Image.Image,
    draw: ImageDraw.ImageDraw,
    *,
    crop: Image.Image,
    label: str,
    origin: tuple[int, int],
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
) -> None:
    ox, oy = origin
    draw.text((ox, oy + 4), label, fill=HEADER_TEXT_COLOR, font=font)
    img_y = oy + HEADER_H
    canvas.paste(crop, (ox, img_y))

    x1 = ox + crop.width - 1
    y1 = img_y + crop.height - 1
    draw.rectangle([ox, img_y, x1, y1], outline=OUTER_BORDER_COLOR, width=2)

    inset = compute_inner_inset(crop.height)
    if crop.width > 2 * inset + 6 and crop.height > 2 * inset + 6:
        _draw_dashed_rect(
            draw,
            (ox + inset, img_y + inset, x1 - inset, y1 - inset),
            color=INNER_GUIDE_COLOR,
            width=2,
        )


def _load_crop_images(crop_paths: list[Path]) -> list[tuple[Path, Image.Image]]:
    loaded: list[tuple[Path, Image.Image]] = []
    for path in crop_paths:
        with Image.open(path) as raw_img:
            loaded.append((path, raw_img.convert("RGB")))
    return loaded


def render_chapter_contact_sheet(
    chapter: int | str | ChapterRef | None = None,
    *,
    book: str | None = None,
    input_dir: str | Path | None = None,
    output_path: str | Path | None = None,
    cols: int = 5,
    vocab_path: str | Path | None = None,
) -> Path:
    """Renders a per-chapter contact_sheet.png montage with border guides and CJK labels."""
    if cols < 1:
        msg = f"cols must be >= 1, got {cols}"
        raise ValueError(msg)
    if chapter is None and input_dir is None:
        msg = "Either chapter or input_dir must be provided."
        raise ValueError(msg)

    vocab_file = Path(vocab_path) if vocab_path is not None else Path(VOCABULARY_JSON)
    if input_dir is not None:
        chapter_dir = Path(input_dir)
        inferred_ref = _infer_chapter_ref(book, chapter, chapter_dir)
    else:
        assert chapter is not None
        inferred_ref = resolve_cli_chapter_ref(
            chapter,
            book=book,
            writing_dir=MY_WRITING_DIR,
            vocab_path=str(vocab_file),
        )
        chapter_dir = resolve_writing_dir(inferred_ref, base_dir=MY_WRITING_DIR)

    out_path = Path(output_path) if output_path is not None else chapter_dir / "contact_sheet.png"
    if out_path.suffix.lower() != ".png":
        msg = f"Contact sheet must use a .png extension to avoid polluting .jpg crop globs: {out_path}"
        raise ValueError(msg)

    crop_paths = discover_crop_files(chapter_dir)
    if not crop_paths:
        msg = f"No handwriting crops found in {chapter_dir}"
        raise FileNotFoundError(msg)

    loaded = _load_crop_images(crop_paths)
    pinyin_map = _load_pinyin_lookup(vocab_file, inferred_ref)
    font = _load_label_font()

    max_w = max(img.width for _, img in loaded)
    max_h = max(img.height for _, img in loaded)
    cell_w = max_w + 2 * TILE_PAD
    cell_h = HEADER_H + max_h + TILE_PAD
    rows = math.ceil(len(loaded) / cols)

    canvas = Image.new("RGB", (cols * cell_w + TILE_PAD, rows * cell_h + TILE_PAD), color=BG_COLOR)
    draw = ImageDraw.Draw(canvas)

    for idx, (crop_path, crop_img) in enumerate(loaded, start=1):
        row = (idx - 1) // cols
        col = (idx - 1) % cols
        ox = TILE_PAD + col * cell_w
        oy = TILE_PAD + row * cell_h
        label = _format_tile_label(idx, crop_path.stem, crop_img.size, pinyin_map)
        _render_tile(canvas, draw, crop=crop_img, label=label, origin=(ox, oy), font=font)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG")
    return out_path


def main() -> None:
    """CLI entry point for rendering a chapter handwriting visual QA contact sheet."""
    parser = argparse.ArgumentParser(description="Render per-chapter handwriting contact_sheet.png for visual QA")
    parser.add_argument("--book", default=None, help="Book ID (e.g. '1-2', '2-1'); required when chapter is ambiguous")
    parser.add_argument("--chapter", default=None, help="Target chapter number or '<book>:<chapter>'")
    parser.add_argument("--input-dir", default=None, help="Override handwriting crop directory")
    parser.add_argument("--out", default=None, help="Override output .png contact sheet path")
    parser.add_argument("--cols", type=int, default=5, help="Number of grid columns (default: 5)")
    args = parser.parse_args()

    if args.chapter is None and args.input_dir is None:
        parser.error("One of --chapter or --input-dir is required.")

    try:
        out_path = render_chapter_contact_sheet(
            args.chapter,
            book=args.book,
            input_dir=args.input_dir,
            output_path=args.out,
            cols=args.cols,
        )
    except ValueError as exc:
        parser.error(str(exc))
    print(f"Rendered contact sheet: {out_path}")


if __name__ == "__main__":
    main()
