"""Extracts and normalizes handwritten character boxes from 600 DPI scanned class notes PDFs."""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
import pypdfium2 as pdfium
from PIL import Image

from src.models import ChapterRef, ManifestEntry, WorksheetCropSpec
from src.render_contact_sheet import discover_crop_files, render_chapter_contact_sheet
from src.shared import (
    CROPS_JSON,
    WORKSHEET_BOX_HEIGHT_PX,
    WORKSHEET_PAD_PX,
    clean_character_name,
    load_crops_manifest,
    parse_chapter_ref_from_path,
    resolve_path_hint_chapter_ref,
    save_crops_manifest,
)

if TYPE_CHECKING:
    from numpy.typing import NDArray

PAD = WORKSHEET_PAD_PX
DEFAULT_TARGET_HEIGHT = 380
DEFAULT_RENDER_DPI = 600
POINTS_PER_INCH = 72.0

GRID_NUM_ROWS = 16
GRID_NUM_COLS = 9
GRID_COL_BOUNDARIES = GRID_NUM_COLS + 1

DARK_PIXEL_THRESHOLD = 110
LINE_DENSITY_THRESHOLD = 0.20
MIN_CLUSTER_GAP_RATIO = 0.002
LATTICE_TOLERANCE_RATIO = 0.0025

MIN_COL_STEP_RATIO = 0.03
MAX_COL_STEP_RATIO = 0.12
MIN_ROW_STEP_RATIO = 0.035
MAX_ROW_STEP_RATIO = 0.10
MIN_ROW_BOX_RATIO = 0.65
MAX_ROW_BOX_RATIO = 0.90
DEFAULT_ROW_BOX_RATIO = 0.79
MIN_PAIRED_ROW_MATCHES = 2
MAX_PAIR_HARMONIC_SPAN = 3
MAX_MISSING_LATTICE_LINES = 2
HARMONIC_DIVISORS = (1, 2, 3)
ORIGIN_SHIFTS = (0, 1)

MIN_IMAGE_DIM = 100
MIN_LINE_CLUSTERS = 2
MIN_CROP_SPAN = 1
PAIR_SPEC_LEN = 2
PAIR_SPEC_WITH_COL_LEN = 3
JPEG_QUALITY = 92


@dataclass(frozen=True)
class GridGeometry:
    """Detected 16x9 template square geometry on a rendered worksheet page."""

    x0: float
    y0: float
    col_stride: float
    row_step: float
    box_width: float
    box_height: float
    num_rows: int = GRID_NUM_ROWS

    def cell_box(self, row: int, col: int, char_count: int = 1) -> tuple[float, float, float, float]:
        """Returns `(y, x, height, width)` in image pixels for `(row, col)` spanning `char_count` squares."""
        y = self.y0 + row * self.row_step
        x = self.x0 + col * self.col_stride
        w = self.box_width + (char_count - 1) * self.col_stride
        return (y, x, self.box_height, w)


def _cluster_indices(indices: NDArray[np.intp], max_gap: int) -> list[float]:
    """Merges nearby sorted pixel indices into centroid coordinates."""
    if indices.size == 0:
        return []
    clusters: list[float] = []
    start = prev = int(indices[0])
    for raw_idx in indices[1:]:
        idx = int(raw_idx)
        if idx - prev <= max_gap:
            prev = idx
        else:
            clusters.append((start + prev) / 2.0)
            start = prev = idx
    clusters.append((start + prev) / 2.0)
    return clusters


def _score_lattice(
    origin: float,
    step: float,
    centers: NDArray[np.float64],
    profile: NDArray[np.float64],
    dim: int,
    count: int,
    tol: float,
    step_bounds: tuple[float, float],
) -> tuple[int, float, float, float] | None:
    """Scores and linearly refines a periodic lattice hypothesis `(origin + k * step)`."""
    ks: list[int] = []
    vals: list[float] = []
    for k in range(count):
        target = origin + k * step
        diffs = np.abs(centers - target)
        nearest = int(np.argmin(diffs))
        if float(diffs[nearest]) <= tol:
            ks.append(k)
            vals.append(float(centers[nearest]))

    if len(ks) < count - MAX_MISSING_LATTICE_LINES:
        return None

    slope_arr, intercept_arr = np.polyfit(ks, vals, 1)
    slope = float(slope_arr)
    intercept = float(intercept_arr)
    min_step, max_step = step_bounds
    if not (min_step <= slope <= max_step):
        return None

    refit_matches = 0
    profile_score = 0.0
    for k in range(count):
        target = intercept + k * slope
        if target < 0 or target >= dim:
            continue
        lo = max(0, round(target - tol))
        hi = min(dim, round(target + tol) + 1)
        profile_score += float(profile[lo:hi].max())
        if float(np.min(np.abs(centers - target))) <= tol:
            refit_matches += 1
    return (refit_matches, profile_score, intercept, slope)


def _iter_lattice_proposals(
    centers: list[float],
    dim: int,
    step_bounds: tuple[float, float],
    count: int,
    tol: float,
) -> list[tuple[float, float]]:
    """Generates candidate `(origin, step)` proposals from clustered border peaks."""
    min_step, max_step = step_bounds
    proposals: list[tuple[float, float]] = []
    for i, base_pos in enumerate(centers):
        for later_pos in centers[i + 1 :]:
            diff = later_pos - base_pos
            if diff > max_step * MAX_PAIR_HARMONIC_SPAN:
                break
            for harmonic in HARMONIC_DIVISORS:
                step = diff / harmonic
                if not (min_step <= step <= max_step):
                    continue
                for shift in ORIGIN_SHIFTS:
                    origin = base_pos - shift * step
                    if origin >= -tol and origin + (count - 1) * step < dim + tol:
                        proposals.append((origin, step))
    return proposals


def _fit_periodic_lattice(
    centers: list[float],
    profile: NDArray[np.float64],
    dim: int,
    step_bounds: tuple[float, float],
    count: int,
    tol: float,
) -> tuple[float, float]:
    """Finds the best periodic grid lattice `(origin, step)` across clustered border lines."""
    if len(centers) < MIN_LINE_CLUSTERS:
        msg = f"Insufficient grid line clusters detected ({len(centers)} < {MIN_LINE_CLUSTERS})."
        raise ValueError(msg)

    center_arr = np.asarray(centers, dtype=np.float64)
    best: tuple[int, float, float, float] | None = None
    for origin, step in _iter_lattice_proposals(centers, dim, step_bounds, count, tol):
        candidate = _score_lattice(origin, step, center_arr, profile, dim, count, tol, step_bounds)
        if candidate is not None and (best is None or (candidate[0], candidate[1]) > (best[0], best[1])):
            best = candidate

    if best is None:
        msg = f"Unable to detect {count}-line periodic worksheet lattice within image bounds."
        raise ValueError(msg)
    return (best[2], best[3])


def _best_partner_shift(
    center_arr: NDArray[np.float64],
    y_origin: float,
    row_step: float,
    row_tol: float,
    direction: int,
) -> tuple[int, float]:
    """Counts paired top/bottom border clusters at `+direction * gap` away from `y_origin`."""
    min_bh = MIN_ROW_BOX_RATIO * row_step
    max_bh = MAX_ROW_BOX_RATIO * row_step
    best_matches = 0
    best_shift = DEFAULT_ROW_BOX_RATIO * row_step
    offsets = np.arange(GRID_NUM_ROWS, dtype=np.float64) * row_step

    candidate_shifts: list[float] = []
    seen_buckets: set[int] = set()
    for pos in center_arr:
        shift = float(((pos - y_origin) * direction) % row_step)
        if min_bh <= shift <= max_bh:
            bucket = round(shift * 2)
            if bucket not in seen_buckets:
                seen_buckets.add(bucket)
                candidate_shifts.append(shift)

    for shift in candidate_shifts:
        targets = y_origin + direction * shift + offsets
        matches = sum(1 for target in targets if float(np.min(np.abs(center_arr - target))) <= row_tol)
        if matches > best_matches:
            best_matches = matches
            best_shift = shift
    return (best_matches, best_shift)


def _resolve_top_rows(
    row_centers: list[float],
    y_origin: float,
    row_step: float,
    row_tol: float,
) -> tuple[float, float]:
    """Resolves whether fitted row lines are row tops or bottoms and returns `(top_y0, box_height)`."""
    center_arr = np.asarray(row_centers, dtype=np.float64)
    down_matches, down_height = _best_partner_shift(center_arr, y_origin, row_step, row_tol, direction=1)
    up_matches, up_height = _best_partner_shift(center_arr, y_origin, row_step, row_tol, direction=-1)

    if up_matches > down_matches and up_matches >= MIN_PAIRED_ROW_MATCHES and y_origin - up_height >= -row_tol:
        return (y_origin - up_height, up_height)
    if down_matches >= MIN_PAIRED_ROW_MATCHES:
        return (y_origin, down_height)
    return (y_origin, DEFAULT_ROW_BOX_RATIO * row_step)


def detect_template_grid(image: Image.Image) -> GridGeometry:
    """Automatically detects the 16x9 template square grid on any rendered worksheet image."""
    gray = np.asarray(image.convert("L"), dtype=np.uint8)
    height, width = gray.shape
    if height < MIN_IMAGE_DIM or width < MIN_IMAGE_DIM:
        msg = f"Image too small ({width}x{height}) for worksheet grid detection."
        raise ValueError(msg)

    dark = gray < DARK_PIXEL_THRESHOLD
    row_prof = dark.mean(axis=1).astype(np.float64)
    col_prof = dark.mean(axis=0).astype(np.float64)

    row_gap = max(2, round(height * MIN_CLUSTER_GAP_RATIO))
    col_gap = max(2, round(width * MIN_CLUSTER_GAP_RATIO))
    row_centers = _cluster_indices(np.where(row_prof > LINE_DENSITY_THRESHOLD)[0], row_gap)
    col_centers = _cluster_indices(np.where(col_prof > LINE_DENSITY_THRESHOLD)[0], col_gap)

    col_tol = max(2.5, width * LATTICE_TOLERANCE_RATIO)
    row_tol = max(2.5, height * LATTICE_TOLERANCE_RATIO)

    x0, col_stride = _fit_periodic_lattice(
        col_centers,
        col_prof,
        width,
        (width * MIN_COL_STEP_RATIO, width * MAX_COL_STEP_RATIO),
        GRID_COL_BOUNDARIES,
        col_tol,
    )
    y_fit, row_step = _fit_periodic_lattice(
        row_centers,
        row_prof,
        height,
        (height * MIN_ROW_STEP_RATIO, height * MAX_ROW_STEP_RATIO),
        GRID_NUM_ROWS,
        row_tol,
    )
    y0, box_height = _resolve_top_rows(row_centers, y_fit, row_step, row_tol)
    box_width = min(box_height, col_stride)
    return GridGeometry(
        x0=x0,
        y0=y0,
        col_stride=col_stride,
        row_step=row_step,
        box_width=box_width,
        box_height=box_height,
        num_rows=GRID_NUM_ROWS,
    )


def compute_scaled_pad(box_height: float) -> float:
    """Scales `WORKSHEET_PAD_PX` (`70px` at 600 DPI) proportionally to detected square height."""
    return box_height * WORKSHEET_PAD_PX / float(WORKSHEET_BOX_HEIGHT_PX)


def crop_and_resize(
    source: Image.Image | str | Path,
    out_path: str | Path,
    y: float,
    x: float,
    h: float,
    w: float,
    target_height: int = DEFAULT_TARGET_HEIGHT,
    *,
    pad_px: float = PAD,
) -> None:
    """Crops a character box with symmetric padding, clamps to image bounds, and resamples height."""
    opened: Image.Image | None = None
    try:
        im = source if isinstance(source, Image.Image) else Image.open(source)
        if not isinstance(source, Image.Image):
            opened = im

        x1 = max(0, round(x - pad_px))
        y1 = max(0, round(y - pad_px))
        x2 = min(im.width, round(x + w + pad_px))
        y2 = min(im.height, round(y + h + pad_px))
        if x2 - x1 < MIN_CROP_SPAN or y2 - y1 < MIN_CROP_SPAN or x >= im.width or y >= im.height:
            msg = f"Crop box out of image bounds ({im.width}x{im.height}): x={x:.1f}, y={y:.1f}."
            raise ValueError(msg)

        cropped = im.crop((x1, y1, x2, y2))
        scale = target_height / float(cropped.height)
        target_width = max(1, round(cropped.width * scale))
        resample_filter = getattr(Image, "Resampling", Image).LANCZOS
        resized = cropped.resize((target_width, target_height), resample_filter)
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        resized.convert("RGB").save(out_path, format="JPEG", quality=JPEG_QUALITY)
    finally:
        if opened is not None:
            opened.close()


def extract_date_from_filename(filename: str) -> str | None:
    """Extracts YYYY-MM-DD session date from a class note PDF filename."""
    match = re.search(r"Note\s+([A-Za-z]{3}\s+\d{1,2},\s+\d{4})", filename)
    if not match:
        return None
    try:
        return datetime.strptime(match.group(1), "%b %d, %Y").replace(tzinfo=UTC).strftime("%Y-%m-%d")
    except ValueError:
        return None


def _normalize_raw_item(raw_item: Any, default_page: int) -> tuple[int, WorksheetCropSpec | None]:
    """Converts a raw JSON spec item into `(target_page, WorksheetCropSpec | None)`."""
    if raw_item is None or raw_item == "":
        return (default_page, None)

    target_page = default_page
    spec: WorksheetCropSpec | None = None

    if isinstance(raw_item, dict):
        raw_page = raw_item.get("page")
        target_page = int(raw_page) if raw_page is not None else default_page
        raw_name = raw_item.get("name")
        cleaned = clean_character_name(str(raw_name)) if raw_name is not None else ""
        if cleaned:
            spec = WorksheetCropSpec.model_validate({**raw_item, "name": cleaned})
    elif isinstance(raw_item, (list, tuple)):
        if len(raw_item) > 0 and raw_item[0] is not None and str(raw_item[0]).strip():
            if len(raw_item) < PAIR_SPEC_LEN:
                msg = f"Word pair spec must have at least [name, char_count]: {raw_item!r}"
                raise ValueError(msg)
            cleaned = clean_character_name(str(raw_item[0]))
            if cleaned:
                col = int(raw_item[2]) if len(raw_item) >= PAIR_SPEC_WITH_COL_LEN else 0
                spec = WorksheetCropSpec(name=cleaned, char_count=int(raw_item[1]), col=col, page=default_page)
    else:
        msg = f"Unsupported words-json entry format: {raw_item!r}"
        raise TypeError(msg)

    return (target_page, spec)


def parse_words_spec(raw_words: list[Any], *, default_page: int = 1) -> list[tuple[int, WorksheetCropSpec]]:
    """Normalizes `--words-json` entries, resolving blank row skips, aliases, sub-crops, and pages."""
    next_row_by_page: dict[int, int] = defaultdict(int)
    resolved: list[tuple[int, WorksheetCropSpec]] = []

    for raw_item in raw_words:
        target_page, spec = _normalize_raw_item(raw_item, default_page)
        if spec is None:
            next_row_by_page[target_page] += 1
            continue

        row = spec.row if spec.row is not None else next_row_by_page[target_page]
        next_row_by_page[target_page] = max(next_row_by_page[target_page], row + 1)
        resolved_spec = spec.model_copy(update={"row": row, "page": target_page})
        resolved.append((target_page, resolved_spec))
    return resolved


def _rasterize_pdf_page(pdf_path: str, page: int, dpi: int = DEFAULT_RENDER_DPI) -> Image.Image:
    """Rasterizes a single 1-indexed PDF page to an in-memory RGB PIL image."""
    doc = pdfium.PdfDocument(pdf_path)
    try:
        if page < 1 or page > len(doc):
            msg = f"Requested page {page} out of range for PDF with {len(doc)} page(s): {pdf_path}"
            raise ValueError(msg)
        rendered = doc[page - 1].render(scale=dpi / POINTS_PER_INCH).to_pil().convert("RGB")
        if not isinstance(rendered, Image.Image):
            msg = f"Unexpected image type rendered for PDF page {page}: {type(rendered)!r}"
            raise TypeError(msg)
    finally:
        doc.close()
    return rendered


def _resolve_manifest_ref(out_dir: str, chapter: int | str | ChapterRef | None, book: str | None) -> ChapterRef:
    """Resolves target ChapterRef from explicit args or <book>/ch-<n> in out_dir without book mismatches."""
    return resolve_path_hint_chapter_ref(chapter, book=book, hint_path=out_dir)


def _update_crops_manifest(
    manifest_target: Path,
    target_ref: ChapterRef,
    new_entries: dict[str, dict[str, Any]],
) -> None:
    """Merges chapter crop entries into unified data/crops.json under '<book>:<chapter>'."""
    manifest = load_crops_manifest(manifest_target)
    ch_entries = manifest.get(target_ref.key, {})
    ch_entries.update(new_entries)
    manifest[target_ref.key] = ch_entries
    save_crops_manifest(manifest, manifest_target)
    print(f"  [+] Manifest updated ({target_ref.key}): {manifest_target}")


def _extract_page_crops(
    pdf_path: str,
    page_num: int,
    specs: list[WorksheetCropSpec],
    out_dir: str,
    target_height: int,
    resolved_date: str | None,
) -> dict[str, dict[str, Any]]:
    """Rasterizes one PDF page, detects its grid, crops specs, and returns manifest entries."""
    page_img = _rasterize_pdf_page(pdf_path, page_num)
    grid = detect_template_grid(page_img)
    pad_px = compute_scaled_pad(grid.box_height)
    source_name = Path(pdf_path).name
    entries: dict[str, dict[str, Any]] = {}

    for spec in specs:
        if spec.row is None or spec.row >= grid.num_rows:
            msg = f"Row {spec.row} for '{spec.name}' exceeds detected {grid.num_rows}-row grid."
            raise ValueError(msg)
        y, x, h, w = grid.cell_box(spec.row, spec.col, spec.char_count)
        out_file = Path(out_dir) / f"{spec.name}.jpg"
        crop_and_resize(page_img, out_file, y, x, h, w, target_height, pad_px=pad_px)
        print(f"  [+] Cropped: {spec.name}.jpg (p{page_num} r{spec.row} c{spec.col} x{spec.char_count})")
        entry = ManifestEntry(
            file=f"{spec.name}.jpg",
            date=resolved_date,
            source_pdf=source_name,
            char_count=spec.char_count,
            page=page_num,
            row=spec.row,
        )
        entries[spec.name] = {
            "file": entry.file,
            "date": entry.date,
            "source_pdf": entry.source_pdf,
            "char_count": entry.char_count,
            "page": entry.page,
            "row": entry.row,
        }
    return entries


def process_pdf(
    pdf_path: str,
    words: list[Any],
    out_dir: str,
    target_height: int = DEFAULT_TARGET_HEIGHT,
    date_str: str | None = None,
    *,
    write_manifest: bool = True,
    manifest_path: str | Path | None = None,
    chapter: int | str | ChapterRef | None = None,
    book: str | None = None,
    page: int = 1,
    render_contact_sheet: bool = True,
) -> None:
    """Rasterizes referenced PDF pages, auto-detects 16x9 template squares, and crops boxes."""
    if write_manifest or chapter is not None or book is not None:
        target_ref: ChapterRef | None = _resolve_manifest_ref(out_dir, chapter, book)
    else:
        target_ref = parse_chapter_ref_from_path(out_dir)
    resolved_date = date_str if date_str is not None else extract_date_from_filename(Path(pdf_path).name)
    specs_by_page: dict[int, list[WorksheetCropSpec]] = defaultdict(list)
    for page_num, spec in parse_words_spec(words, default_page=page):
        specs_by_page[page_num].append(spec)

    new_entries: dict[str, dict[str, Any]] = {}
    for page_num in sorted(specs_by_page):
        page_entries = _extract_page_crops(
            pdf_path,
            page_num,
            specs_by_page[page_num],
            out_dir,
            target_height,
            resolved_date,
        )
        new_entries.update(page_entries)

    if write_manifest and target_ref is not None:
        manifest_target = Path(manifest_path) if manifest_path is not None else Path(CROPS_JSON)
        _update_crops_manifest(manifest_target, target_ref, new_entries)

    out_dir_path = Path(out_dir)
    if render_contact_sheet and discover_crop_files(out_dir_path):
        contact_path = render_chapter_contact_sheet(chapter=target_ref, input_dir=out_dir_path)
        print(f"  [+] Contact sheet rendered: {contact_path}")


def main() -> None:
    """CLI entry point for extracting handwriting boxes from a class notes PDF."""
    parser = argparse.ArgumentParser(description="Extract handwriting boxes from class notes PDF")
    parser.add_argument("--pdf", required=True, help="Path to scanned PDF")
    parser.add_argument(
        "--words-json",
        required=True,
        help="JSON list of [name, char_count], null skips, or {name, char_count, row, col, page} objects",
    )
    parser.add_argument("--out-dir", required=True, help="Directory to save output JPGs")
    parser.add_argument("--height", type=int, default=380, help="Target height for crops (default: 380)")
    parser.add_argument("--date", default=None, help="Explicit date (YYYY-MM-DD) if not parsed from filename")
    parser.add_argument("--page", type=int, default=1, help="Default 1-indexed PDF page number (default: 1)")
    parser.add_argument("--manifest", default=None, help="Unified crops manifest JSON (default: data/crops.json)")
    parser.add_argument("--book", default=None, help="Book ID when not inferred from --out-dir")
    parser.add_argument("--chapter", default=None, help="Chapter ('<book>:<ch>' or N) when not inferred from --out-dir")
    parser.add_argument("--no-manifest", action="store_true", help="Do not write/update data/crops.json")
    parser.add_argument(
        "--no-contact-sheet",
        action="store_true",
        help="Do not automatically render contact_sheet.png after extraction",
    )

    args = parser.parse_args()
    words = json.loads(Path(args.words_json).read_text(encoding="utf-8"))
    try:
        process_pdf(
            args.pdf,
            words,
            args.out_dir,
            args.height,
            args.date,
            write_manifest=not args.no_manifest,
            manifest_path=args.manifest,
            chapter=args.chapter,
            book=args.book,
            page=args.page,
            render_contact_sheet=not args.no_contact_sheet,
        )
    except ValueError as exc:
        parser.error(str(exc))
    print("Done extracting handwriting.")


if __name__ == "__main__":
    main()
