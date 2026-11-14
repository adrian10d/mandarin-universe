"""Extracts and normalizes handwritten character boxes from 600 DPI scanned class notes PDFs."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.models import ManifestEntry
from src.render_contact_sheet import discover_crop_files, render_chapter_contact_sheet
from src.shared import WORKSHEET_PAD_PX

PAD = WORKSHEET_PAD_PX
DEFAULT_TARGET_HEIGHT = 380

LAYOUTS: dict[str, dict[str, float]] = {
    "15_ROW": {
        "canvas_w": 5100,
        "canvas_h": 7216,
        "y_offset": 80,
        "row_step": 445.68,
        "x_offset": 1820,
        "box_stride": 380,
        "box_height": 440,
        "box_width_base": 400,
    },
    "16_ROW": {
        "canvas_w": 6301,
        "canvas_h": 8416,
        "y_offset": 680,
        "row_step": 445.68,
        "x_offset": 2420,
        "box_stride": 380,
        "box_height": 440,
        "box_width_base": 400,
    },
}


def crop_and_resize(
    img_path: str,
    out_path: str,
    y: float,
    x: float,
    h: float,
    w: float,
    target_height: int = DEFAULT_TARGET_HEIGHT,
) -> None:
    """Crops a character box with 70px padding and resamples height to target_height."""
    new_y = max(0, int(y - PAD))
    new_x = max(0, int(x - PAD))
    new_h = int(h + 2 * PAD)
    new_w = int(w + 2 * PAD)

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    sips_bin = shutil.which("sips")
    if sips_bin:
        cmd_crop = [
            sips_bin,
            "--cropToHeightWidth",
            str(new_h),
            str(new_w),
            "--cropOffset",
            str(new_y),
            str(new_x),
            img_path,
            "--out",
            out_path,
        ]
        subprocess.run(cmd_crop, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        cmd_resize = [sips_bin, "--resampleHeight", str(target_height), out_path]
        subprocess.run(cmd_resize, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        return

    from PIL import Image

    with Image.open(img_path) as im:
        cropped = im.crop((new_x, new_y, new_x + new_w, new_y + new_h))
        scale = target_height / float(cropped.height)
        target_width = max(1, round(cropped.width * scale))
        resample_filter = getattr(Image, "Resampling", Image).LANCZOS
        resized = cropped.resize((target_width, target_height), resample_filter)
        resized.convert("RGB").save(out_path, format="JPEG", quality=92)


def extract_date_from_filename(filename: str) -> str | None:
    """Extracts YYYY-MM-DD session date from a class note PDF filename."""
    match = re.search(r"Note\s+([A-Za-z]{3}\s+\d{1,2},\s+\d{4})", filename)
    if not match:
        return None
    try:
        return datetime.strptime(match.group(1), "%b %d, %Y").replace(tzinfo=UTC).strftime("%Y-%m-%d")
    except ValueError:
        return None


def _rasterize_pdf_page(pdf_path: str, page: int, scratch_dir: str = "scratch") -> str:
    """Rasterizes a single PDF page to a 600 DPI temporary JPEG image."""
    Path(scratch_dir).mkdir(parents=True, exist_ok=True)
    pdf_base = Path(pdf_path).stem.replace(" ", "_")
    tmp_prefix = os.path.join(scratch_dir, f"tmp_extract_{pdf_base}_p{page}")
    img_path = f"{tmp_prefix}-{page}.jpg"

    pdftoppm_bin = shutil.which("pdftoppm")
    if pdftoppm_bin:
        cmd_ppm = [pdftoppm_bin, "-jpeg", "-r", "600", "-f", str(page), "-l", str(page), pdf_path, tmp_prefix]
        subprocess.run(cmd_ppm, check=True)
        if not Path(img_path).exists():
            prefix_name = Path(tmp_prefix).name
            for fname in os.listdir(scratch_dir):
                if fname.startswith(prefix_name) and fname.endswith(".jpg"):
                    return os.path.join(scratch_dir, fname)
        return img_path

    try:
        import pypdfium2 as pdfium

        doc = pdfium.PdfDocument(pdf_path)
        bmp = doc[page - 1].render(scale=600 / 72.0)
        bmp.to_pil().convert("RGB").save(img_path, format="JPEG", quality=95)
    except ImportError:
        import fitz

        doc = fitz.open(pdf_path)
        pix = doc[page - 1].get_pixmap(dpi=600)
        pix.save(img_path)
    return img_path


def _load_manifest(manifest_path: Path) -> dict[str, Any]:
    """Loads existing manifest.json if present and valid."""
    if not manifest_path.exists():
        return {}
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def process_pdf(
    pdf_path: str,
    layout_name: str,
    words: list[tuple[str, int] | list[Any]],
    out_dir: str,
    target_height: int = DEFAULT_TARGET_HEIGHT,
    date_str: str | None = None,
    *,
    write_manifest: bool = True,
    page: int = 1,
    render_contact_sheet: bool = True,
) -> None:
    """Rasterizes a PDF worksheet page and crops each row's character boxes."""
    if layout_name not in LAYOUTS:
        msg = f"Unknown layout: {layout_name}. Must be 15_ROW or 16_ROW."
        raise ValueError(msg)

    layout = LAYOUTS[layout_name]
    img_path = _rasterize_pdf_page(pdf_path, page)
    resolved_date = date_str if date_str is not None else extract_date_from_filename(Path(pdf_path).name)
    manifest_path = Path(out_dir) / "manifest.json"
    manifest = _load_manifest(manifest_path)

    try:
        for idx, item in enumerate(words):
            if not item or not item[0]:
                continue
            name = str(item[0])
            char_count = int(item[1])
            y = layout["y_offset"] + idx * layout["row_step"]
            x = layout["x_offset"]
            h = layout["box_height"]
            w = layout["box_width_base"] + (char_count - 1) * layout["box_stride"]
            out_file = os.path.join(out_dir, f"{name}.jpg")
            crop_and_resize(img_path, out_file, y, x, h, w, target_height)
            print(f"  [+] Cropped: {name}.jpg (chars: {char_count})")

            if write_manifest:
                entry = ManifestEntry(
                    file=f"{name}.jpg",
                    date=resolved_date,
                    source_pdf=Path(pdf_path).name,
                    char_count=char_count,
                )
                manifest[name] = {
                    "file": entry.file,
                    "date": entry.date,
                    "source_pdf": entry.source_pdf,
                    "char_count": entry.char_count,
                }

        if write_manifest:
            manifest_path.parent.mkdir(parents=True, exist_ok=True)
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"  [+] Manifest updated: {manifest_path}")
    finally:
        img_file = Path(img_path)
        if img_file.exists():
            img_file.unlink()

    out_dir_path = Path(out_dir)
    if render_contact_sheet and discover_crop_files(out_dir_path):
        contact_path = render_chapter_contact_sheet(input_dir=out_dir_path)
        print(f"  [+] Contact sheet rendered: {contact_path}")


def main() -> None:
    """CLI entry point for extracting handwriting boxes from a class notes PDF."""
    parser = argparse.ArgumentParser(description="Extract handwriting boxes from class notes PDF")
    parser.add_argument("--pdf", required=True, help="Path to scanned PDF")
    parser.add_argument("--layout", choices=["15_ROW", "16_ROW"], default="16_ROW", help="Grid layout")
    parser.add_argument("--words-json", required=True, help="JSON list of [name, char_count] pairs")
    parser.add_argument("--out-dir", required=True, help="Directory to save output JPGs")
    parser.add_argument("--height", type=int, default=380, help="Target height for crops (default: 380)")
    parser.add_argument("--date", default=None, help="Explicit date (YYYY-MM-DD) if not parsed from filename")
    parser.add_argument("--page", type=int, default=1, help="PDF page number to extract (default: 1)")
    parser.add_argument("--no-manifest", action="store_true", help="Do not write/update manifest.json")
    parser.add_argument(
        "--no-contact-sheet",
        action="store_true",
        help="Do not automatically render contact_sheet.png after extraction",
    )

    args = parser.parse_args()
    words = json.loads(Path(args.words_json).read_text(encoding="utf-8"))
    process_pdf(
        args.pdf,
        args.layout,
        words,
        args.out_dir,
        args.height,
        args.date,
        write_manifest=not args.no_manifest,
        page=args.page,
        render_contact_sheet=not args.no_contact_sheet,
    )
    print("Done extracting handwriting.")


if __name__ == "__main__":
    main()
