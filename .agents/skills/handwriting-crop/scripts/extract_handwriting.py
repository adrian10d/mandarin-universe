#!/usr/bin/env python3
"""
extract_handwriting.py
Extracts handwritten character boxes from 600 DPI scanned class notes PDFs.
Follows the padded grid cropping formula and resizes to 380px height using
macOS sips (when available) or cross-platform Pillow (PIL) on Windows/Linux.
"""

import os
import sys
import shutil
import argparse
import subprocess
import json

PAD = 70
DEFAULT_TARGET_HEIGHT = 380

LAYOUTS = {
    "15_ROW": {
        "canvas_w": 5100,
        "canvas_h": 7216,
        "y_offset": 80,
        "row_step": 445.68,
        "x_offset": 1820,
        "box_stride": 380,
        "box_height": 440,
        "box_width_base": 400
    },
    "16_ROW": {
        "canvas_w": 6301,
        "canvas_h": 8416,
        "y_offset": 680,
        "row_step": 445.68,
        "x_offset": 2420,
        "box_stride": 380,
        "box_height": 440,
        "box_width_base": 400
    }
}

def crop_and_resize(img_path, out_path, y, x, h, w, target_height=DEFAULT_TARGET_HEIGHT):
    new_y = max(0, int(y - PAD))
    new_x = max(0, int(x - PAD))
    new_h = int(h + 2 * PAD)
    new_w = int(w + 2 * PAD)
    
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    
    if shutil.which("sips"):
        # macOS native sips
        cmd_crop = [
            "sips",
            "--cropToHeightWidth", str(new_h), str(new_w),
            "--cropOffset", str(new_y), str(new_x),
            img_path,
            "--out", out_path
        ]
        subprocess.run(cmd_crop, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        cmd_resize = ["sips", "--resampleHeight", str(target_height), out_path]
        subprocess.run(cmd_resize, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    else:
        # Cross-platform Pillow fallback (Windows / Linux)
        from PIL import Image
        with Image.open(img_path) as im:
            cropped = im.crop((new_x, new_y, new_x + new_w, new_y + new_h))
            scale = target_height / float(cropped.height)
            target_width = max(1, int(round(cropped.width * scale)))
            resample_filter = getattr(Image, "Resampling", Image).LANCZOS
            resized = cropped.resize((target_width, target_height), resample_filter)
            resized.convert("RGB").save(out_path, format="JPEG", quality=92)

def extract_date_from_filename(filename):
    import re
    from datetime import datetime
    m = re.search(r"Note\s+([A-Za-z]{3}\s+\d{1,2},\s+\d{4})", filename)
    if m:
        try:
            return datetime.strptime(m.group(1), "%b %d, %Y").strftime("%Y-%m-%d")
        except Exception:
            pass
    return None

def process_pdf(pdf_path, layout_name, words, out_dir, target_height=DEFAULT_TARGET_HEIGHT, date_str=None, write_manifest=True, page=1):
    if layout_name not in LAYOUTS:
        raise ValueError(f"Unknown layout: {layout_name}. Must be 15_ROW or 16_ROW.")
    
    layout = LAYOUTS[layout_name]
    scratch_dir = "scratch"
    os.makedirs(scratch_dir, exist_ok=True)
    pdf_base = os.path.splitext(os.path.basename(pdf_path))[0].replace(" ", "_")
    tmp_prefix = os.path.join(scratch_dir, f"tmp_extract_{pdf_base}_p{page}")
    
    # 1. Convert PDF to 600 DPI JPEG
    img_path = f"{tmp_prefix}-{page}.jpg"
    if shutil.which("pdftoppm"):
        cmd_ppm = ["pdftoppm", "-jpeg", "-r", "600", "-f", str(page), "-l", str(page), pdf_path, tmp_prefix]
        subprocess.run(cmd_ppm, check=True)
        if not os.path.exists(img_path):
            for f in os.listdir(scratch_dir):
                if f.startswith(os.path.basename(tmp_prefix)) and f.endswith(".jpg"):
                    img_path = os.path.join(scratch_dir, f)
                    break
    else:
        # Cross-platform Python PDF rasterizer fallback (pypdfium2 or PyMuPDF)
        try:
            import pypdfium2 as pdfium
            doc = pdfium.PdfDocument(pdf_path)
            bmp = doc[page - 1].render(scale=600 / 72.0)
            bmp.to_pil().convert("RGB").save(img_path, format="JPEG", quality=95)
        except ImportError:
            import fitz  # PyMuPDF
            doc = fitz.open(pdf_path)
            pix = doc[page - 1].get_pixmap(dpi=600)
            pix.save(img_path)

    if date_str is None:
        date_str = extract_date_from_filename(os.path.basename(pdf_path))

    manifest_path = os.path.join(out_dir, "manifest.json")
    manifest = {}
    if os.path.exists(manifest_path):
        try:
            with open(manifest_path, "r", encoding="utf-8") as mf:
                manifest = json.load(mf)
        except Exception:
            manifest = {}

    try:
        for idx, item in enumerate(words):
            if not item or not item[0]:
                continue
            name, char_count = item
            y = layout["y_offset"] + idx * layout["row_step"]
            x = layout["x_offset"]
            h = layout["box_height"]
            w = layout["box_width_base"] + (char_count - 1) * layout["box_stride"]
            out_file = os.path.join(out_dir, f"{name}.jpg")
            crop_and_resize(img_path, out_file, y, x, h, w, target_height)
            print(f"  [+] Cropped: {name}.jpg (chars: {char_count})")
            
            if write_manifest:
                manifest[name] = {
                    "file": f"{name}.jpg",
                    "date": date_str,
                    "source_pdf": os.path.basename(pdf_path),
                    "char_count": char_count
                }
                
        if write_manifest:
            with open(manifest_path, "w", encoding="utf-8") as mf:
                json.dump(manifest, mf, ensure_ascii=False, indent=2)
            print(f"  [+] Manifest updated: {manifest_path}")
    finally:
        if os.path.exists(img_path):
            os.remove(img_path)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Extract handwriting boxes from class notes PDF")
    parser.add_argument("--pdf", required=True, help="Path to scanned PDF")
    parser.add_argument("--layout", choices=["15_ROW", "16_ROW"], default="16_ROW", help="Grid layout")
    parser.add_argument("--words-json", required=True, help="JSON list of [name, char_count] pairs")
    parser.add_argument("--out-dir", required=True, help="Directory to save output JPGs")
    parser.add_argument("--height", type=int, default=380, help="Target height for crops (default: 380)")
    parser.add_argument("--date", default=None, help="Explicit date (YYYY-MM-DD) if not parsed from filename")
    parser.add_argument("--page", type=int, default=1, help="PDF page number to extract (default: 1)")
    parser.add_argument("--no-manifest", action="store_true", help="Do not write/update manifest.json")
    
    args = parser.parse_args()
    with open(args.words_json, encoding="utf-8") as f:
        words = json.load(f)
        
    process_pdf(args.pdf, args.layout, words, args.out_dir, args.height, args.date, not args.no_manifest, args.page)
    print("Done extracting handwriting.")

