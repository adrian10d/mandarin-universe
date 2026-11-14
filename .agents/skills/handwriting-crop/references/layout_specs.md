# Handwriting Grid Extraction & Layout Specifications

## 1. Grid Extraction Math

- **Input resolution:** Convert student worksheet PDFs to 600 DPI using `pdftoppm -jpeg -r 600 input.pdf scratch/tmp_page` (or `pypdfium2` / `PyMuPDF` fallback in `src/extract_handwriting.py`).
- **Target crop height:** Standardized `380px` (via `sips --resampleHeight 380` on macOS or `Pillow` LANCZOS resize on Windows/Linux).
- **Multi-character box width formula:** `w = box_width_base + (char_count - 1) * box_stride`
- **Padding rule:** Apply `+70px` padding on all four edges (`new_y = y - 70`, `new_x = x - 70`, `new_h = h + 140`, `new_w = w + 140`) to prevent clipping sweeping brush strokes and dots.

---

## 2. Supported Grid Layouts

### `15_ROW` (e.g. Chapter 1 Layout)
* **Canvas:** `5100 x 7216` at 600 DPI
* `y_offset`: `80`
* `row_step`: `445.68`
* `x_offset`: `1820`
* `box_height`: `440`
* `box_width_base`: `400`
* `box_stride`: `380`

### `16_ROW` (e.g. Chapter 2+ Layout)
* **Canvas:** `6301 x 8416` at 600 DPI
* `y_offset`: `680`
* `row_step`: `445.68`
* `x_offset`: `2420`
* `box_height`: `440`
* `box_width_base`: `400`
* `box_stride`: `380`

---

## 3. Scanner Calibration & Skew Compensation

1. **Digital Margins:** If the rasterized image dimensions deviate from the layout canvas size, scanner margins may have been added. Recalibrate `x_offset` and `y_offset`.
2. **Perspective Distortion:** Phone camera scanner apps with auto-perspective / auto-keystone stretch sheets unevenly, causing character drift by bottom rows. If drift occurs, recommend scanning flat without keystone distortion or calibrating row step per page.
