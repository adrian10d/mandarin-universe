"""Pre-Notion curriculum QA audit verifying crop geometry, manifests, contact sheets, and golden digests."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image
from pydantic import ValidationError

from src.extract_handwriting import DEFAULT_TARGET_HEIGHT
from src.models import ChapterRef, IngestionStatusReport, ManifestEntry, VocabEntry
from src.render_contact_sheet import render_chapter_contact_sheet
from src.shared import (
    CROPS_DIR,
    CROPS_JSON,
    WORKSPACE_ROOT,
    PipelinePaths,
    count_anki_cards,
    discover_crop_files,
    entry_chapter_ref,
    export_anki_tsv,
    load_components,
    load_vocabulary,
    read_json,
    resolve_cli_chapter_ref,
    resolve_crops_dir,
    resolve_path_hint_chapter_ref,
    sort_vocabulary,
)

GOLDEN_ORACLE_REL = Path("tests") / "golden" / "chapters_1_to_9.sha256.json"
_LEGACY_JPG_RE = re.compile(r"^crops/[^/]+/ch-(\d+)/")
_LEGACY_ANKI_TAG_RE = re.compile(r"^Book_[A-Za-z0-9-]+::Chapter_0*(\d+)$")


def load_golden_oracle(golden_path: str | Path | None = None) -> dict[str, Any]:
    """Loads the immutable Chapters 1-9 golden oracle JSON."""
    oracle_file = Path(golden_path) if golden_path is not None else Path(WORKSPACE_ROOT) / GOLDEN_ORACLE_REL
    data = read_json(oracle_file)
    if not isinstance(data, dict):
        msg = f"Missing or invalid golden oracle: {oracle_file}"
        raise FileNotFoundError(msg)
    return data


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _legacy_10field_sha256(ch_items: list[dict[str, Any]]) -> str:
    """Computes the historical 10-field (book-less) SHA-256 digest for a chapter slice."""
    stripped_items = [
        {
            k: (_LEGACY_JPG_RE.sub(r"class-notes/my-writing/chapter-\1/", str(val)) if k == "jpg_path" and val else val)
            for k, val in item.items()
            if k != "book"
        }
        for item in ch_items
    ]
    return _sha256_text(json.dumps(stripped_items, ensure_ascii=False, indent=2))


def project_graduated_anki_tsv(graduated_vocab: list[dict[str, Any]]) -> tuple[int, str, str]:
    """Exports graduated vocabulary into a temporary Anki TSV and returns (row_count, tsv_text, sha256)."""
    with tempfile.NamedTemporaryFile(mode="w+", encoding="utf-8", suffix=".tsv") as tmp_tsv:
        grad_count = export_anki_tsv(graduated_vocab, output_path=tmp_tsv.name)
        grad_text = Path(tmp_tsv.name).read_text(encoding="utf-8")
    return grad_count, grad_text, _sha256_text(grad_text)


def project_legacy_anki_sha256(anki_text: str) -> str:
    """Projects hierarchical Book_X::Chapter_0N tags back to legacy Chapter_N and returns SHA-256."""
    projected_lines: list[str] = []
    for line in anki_text.splitlines():
        cols = line.split("\t")
        if len(cols) >= 4:
            cols[3] = " ".join(_LEGACY_ANKI_TAG_RE.sub(r"Chapter_\1", tag) for tag in cols[3].split())
        projected_lines.append("\t".join(cols))
    projected_text = "\n".join(projected_lines) + ("\n" if anki_text.endswith("\n") else "")
    return _sha256_text(projected_text)


def check_graduated_vocab_chapters(
    golden: dict[str, Any],
    vocab_data: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str]]:
    """Checks per-chapter counts and optional SHA-256 digests for graduated chapters."""
    graduated = [ChapterRef.parse(ref) for ref in golden.get("graduated_chapters", [])]
    graduated_set = set(graduated)
    expected_counts: dict[str, int] = dict(golden.get("chapter_vocabulary_counts", {}))
    expected_shas: dict[str, str] = dict(golden.get("chapter_vocabulary_sha256", {}))
    legacy_shas: dict[str, str] = dict(golden.get("legacy_chapter_vocabulary_10field_sha256", {}))

    graduated_vocab = [item for item in sort_vocabulary(vocab_data) if entry_chapter_ref(item) in graduated_set]
    errors: list[str] = []
    for ref in graduated:
        ch_items = [item for item in graduated_vocab if entry_chapter_ref(item) == ref]
        exp_cnt = expected_counts.get(ref.status_key)
        if len(ch_items) != exp_cnt:
            errors.append(f"Golden {ref.key} vocab count mismatch: expected {exp_cnt}, got {len(ch_items)}")
        exp_sha = expected_shas.get(ref.status_key)
        if exp_sha:
            canonical = [VocabEntry.model_validate(item).model_dump() for item in ch_items]
            actual_sha = _sha256_text(json.dumps(canonical, ensure_ascii=False, indent=2))
            if actual_sha != exp_sha:
                errors.append(f"Golden {ref.key} vocab SHA-256 mismatch: expected {exp_sha}, got {actual_sha}")
            legacy_exp = legacy_shas.get(f"chapter_{ref.chapter}")
            if legacy_exp and _legacy_10field_sha256(canonical) != legacy_exp:
                errors.append(f"Golden {ref.key} legacy 10-field SHA-256 mismatch")
    return graduated_vocab, errors


def check_graduated_anki_projection(
    golden: dict[str, Any],
    graduated_vocab: list[dict[str, Any]],
) -> list[str]:
    """Verifies projected Anki TSV row count, SHA-256, and optional legacy tag SHA-256."""
    grad_count, grad_text, grad_sha = project_graduated_anki_tsv(graduated_vocab)
    errors: list[str] = []
    expected_rows = int(golden.get("anki_tsv_row_count") or 0)
    if grad_count != expected_rows:
        errors.append(f"Golden Ch 1-9 Anki projection row count mismatch: expected {expected_rows}, got {grad_count}")
    if grad_sha != golden.get("anki_tsv_sha256"):
        errors.append(
            f"Golden Ch 1-9 Anki projection SHA-256 mismatch: expected {golden.get('anki_tsv_sha256')}, got {grad_sha}"
        )
    legacy_anki_sha = golden.get("legacy_anki_tsv_sha256")
    if legacy_anki_sha and project_legacy_anki_sha256(grad_text) != legacy_anki_sha:
        errors.append("Golden Ch 1-9 legacy Anki TSV SHA-256 mismatch")
    return errors


def _check_golden_counts_and_anki(
    golden: dict[str, Any],
    *,
    vocab_path: Path,
    components_path: Path,
    anki_path: Path,
    status_path: Path,
) -> list[str]:
    graduated = [ChapterRef.parse(ref) for ref in golden.get("graduated_chapters", [])]
    vocab_data = load_vocabulary(vocab_path)
    graduated_vocab, errors = check_graduated_vocab_chapters(golden, vocab_data)

    comps_data = load_components(components_path)
    expected_comps = int(golden.get("components_count") or 0)
    if len(comps_data) < expected_comps:
        errors.append(f"Golden components floor regression: expected >= {expected_comps}, got {len(comps_data)}")

    anki_row_count = count_anki_cards(anki_path)
    expected_anki_rows = int(golden.get("anki_tsv_row_count") or 0)
    if anki_row_count < expected_anki_rows:
        errors.append(f"Golden anki.tsv row floor regression: expected >= {expected_anki_rows}, got {anki_row_count}")

    errors.extend(check_graduated_anki_projection(golden, graduated_vocab))

    status_report = IngestionStatusReport.model_validate_json(status_path.read_text(encoding="utf-8"))
    synced_set = set(status_report.summary.notion_synced_chapters)
    missing_synced = [ref.key for ref in graduated if ref not in synced_set]
    if missing_synced:
        errors.append(f"Golden graduated chapters missing from ingestion_status.json: {missing_synced}")
    return errors


def verify_golden_oracle(
    *,
    golden_path: str | Path | None = None,
    vocab_path: str | Path | None = None,
    components_path: str | Path | None = None,
    anki_path: str | Path | None = None,
    status_path: str | Path | None = None,
    paths: PipelinePaths | None = None,
    run_pytest: bool = True,
) -> dict[str, Any]:
    """Verifies immutable Chapters 1-9 golden oracle counts, Anki digest, and regression suite."""
    oracle_file = Path(golden_path) if golden_path is not None else Path(WORKSPACE_ROOT) / GOLDEN_ORACLE_REL
    if not oracle_file.is_file():
        return {"ok": False, "graduated_chapters": [], "errors": [f"Missing golden oracle: {oracle_file}"]}

    golden = load_golden_oracle(oracle_file)
    graduated = [ChapterRef.parse(ref).key for ref in golden.get("graduated_chapters", [])]
    active = paths if paths is not None else PipelinePaths.default()
    errors = _check_golden_counts_and_anki(
        golden,
        vocab_path=Path(vocab_path) if vocab_path is not None else active.vocabulary_json,
        components_path=Path(components_path) if components_path is not None else active.components_json,
        anki_path=Path(anki_path) if anki_path is not None else active.anki_tsv,
        status_path=Path(status_path) if status_path is not None else active.status_json,
    )

    if run_pytest:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "tests/test_golden_regression.py", "-q"],
            shell=False,
            cwd=WORKSPACE_ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )
        if proc.returncode != 0:
            errors.append(f"Golden regression pytest failed: {(proc.stdout + proc.stderr).strip()}")

    return {"ok": len(errors) == 0, "graduated_chapters": graduated, "errors": errors}


def _load_chapter_manifest_entries(
    target_ref: ChapterRef,
    crops_json_path: Path,
) -> tuple[dict[str, Any] | None, list[str]]:
    if not crops_json_path.is_file():
        return None, [f"Missing {crops_json_path.name} ({crops_json_path})"]
    try:
        all_manifests = json.loads(crops_json_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return None, [f"Invalid JSON in {crops_json_path}: {exc}"]
    if not isinstance(all_manifests, dict):
        return None, [f"{crops_json_path.name} must be a JSON object"]
    chapter_raw = all_manifests.get(target_ref.key)
    if not isinstance(chapter_raw, dict):
        return None, [f"Missing entries for '{target_ref.key}' in {crops_json_path.name}"]
    return chapter_raw, []


def _audit_manifest_and_crops(
    target_ref: ChapterRef,
    crops_json_path: Path,
    crop_paths: list[Path],
) -> list[str]:
    manifest_raw, load_errors = _load_chapter_manifest_entries(target_ref, crops_json_path)
    if manifest_raw is None:
        return load_errors

    errors: list[str] = []
    manifest_files: set[str] = set()
    for key, val in manifest_raw.items():
        try:
            entry = ManifestEntry.model_validate(val)
        except ValidationError as exc:
            errors.append(f"Invalid manifest entry for {key!r}: {exc.errors()[0]['msg']}")
            continue
        manifest_files.add(entry.file)

    for crop_path in crop_paths:
        if crop_path.name not in manifest_files and crop_path.stem not in manifest_raw:
            errors.append(f"Crop missing from {crops_json_path.name} ({target_ref.key}): {crop_path.name}")
        with Image.open(crop_path) as img:
            if img.height != DEFAULT_TARGET_HEIGHT:
                errors.append(
                    f"Crop {crop_path.name} height {img.height}px != expected {DEFAULT_TARGET_HEIGHT}px",
                )
    return errors


def _resolve_audit_target(
    chapter: int | str | ChapterRef,
    book: str | None,
    handwriting_dir: str | Path | None,
    crops_json: str | Path | None = None,
    paths: PipelinePaths | None = None,
) -> ChapterRef:
    """Resolves target ChapterRef for run_pre_notion_audit, honoring path context when overridden."""
    if handwriting_dir is None:
        if crops_json is None:
            return resolve_cli_chapter_ref(chapter, book=book, paths=paths)
        crops_base = str(paths.crops_dir) if paths is not None else CROPS_DIR
        return resolve_cli_chapter_ref(chapter, book=book, crops_dir=crops_base, crops_json_path=str(crops_json))
    return resolve_path_hint_chapter_ref(chapter, book=book, hint_path=handwriting_dir)


def run_pre_notion_audit(
    chapter: int | str | ChapterRef,
    *,
    book: str | None = None,
    handwriting_dir: str | Path | None = None,
    crops_json: str | Path | None = None,
    paths: PipelinePaths | None = None,
    verify_golden: bool = True,
    generate_contact_sheet: bool = True,
    run_golden_pytest: bool = True,
) -> dict[str, Any]:
    """Runs pre-Notion contact-sheet, crop manifest/height, and golden differential audits."""
    target_ref = _resolve_audit_target(chapter, book, handwriting_dir, crops_json, paths=paths)
    errors: list[str] = []
    golden_ok = True
    if verify_golden:
        golden_res = verify_golden_oracle(paths=paths, run_pytest=run_golden_pytest)
        golden_ok = bool(golden_res["ok"])
        errors.extend(golden_res["errors"])

    crops_base = str(paths.crops_dir) if paths is not None else CROPS_DIR
    chapter_dir = (
        Path(handwriting_dir) if handwriting_dir is not None else resolve_crops_dir(target_ref, base_dir=crops_base)
    )
    crops_json_path = (
        Path(crops_json) if crops_json is not None else (paths.crops_json if paths is not None else Path(CROPS_JSON))
    )
    crop_paths = discover_crop_files(chapter_dir)
    if not crop_paths:
        errors.append(f"No handwriting crops found in {chapter_dir}")
    else:
        errors.extend(_audit_manifest_and_crops(target_ref, crops_json_path, crop_paths))

    contact_sheet = chapter_dir / "contact_sheet.png"
    if not contact_sheet.is_file() and crop_paths and generate_contact_sheet:
        contact_sheet = render_chapter_contact_sheet(
            target_ref.chapter,
            book=target_ref.book,
            input_dir=chapter_dir,
        )

    if not contact_sheet.is_file():
        errors.append(f"Missing visual QA contact sheet: {contact_sheet}")
    else:
        try:
            with Image.open(contact_sheet) as sheet_img:
                sheet_img.verify()
        except OSError as exc:
            errors.append(f"Corrupted contact_sheet.png ({contact_sheet}): {exc}")

    return {
        "ok": len(errors) == 0,
        "book": target_ref.book,
        "chapter": target_ref.chapter,
        "crop_count": len(crop_paths),
        "contact_sheet": str(contact_sheet),
        "golden_ok": golden_ok,
        "errors": errors,
    }


def main() -> None:
    """CLI entry point for pre-Notion curriculum crop, manifest, and golden regression audits."""
    parser = argparse.ArgumentParser(
        description="Pre-Notion curriculum QA audit for handwriting crops and golden oracle"
    )
    parser.add_argument("--book", default=None, help="Book ID (e.g. '1-2', '2-1'); required when chapter is ambiguous")
    parser.add_argument("--chapter", default=None, help="Run pre-Notion QA audit for chapter N or '<book>:<chapter>'")
    parser.add_argument("--handwriting-dir", default=None, help="Override handwriting directory for --chapter audit")
    parser.add_argument(
        "--crops-manifest", default=None, help="Override crops manifest JSON (default: data/crops.json)"
    )
    parser.add_argument("--skip-golden", action="store_true", help="Skip Chapters 1-9 golden oracle check")
    parser.add_argument("--skip-golden-pytest", action="store_true", help="Skip nested pytest run on golden oracle")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args()

    if args.chapter is None:
        parser.error("Provide --chapter <N> or '<book>:<chapter>'.")

    try:
        result = run_pre_notion_audit(
            args.chapter,
            book=args.book,
            handwriting_dir=args.handwriting_dir,
            crops_json=args.crops_manifest,
            verify_golden=not args.skip_golden,
            run_golden_pytest=not args.skip_golden_pytest,
        )
    except ValueError as exc:
        parser.error(str(exc))

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        tag = "PASS" if result["ok"] else "FAIL"
        msg = (
            f"Pre-Notion Audit Book {result['book']} Ch {result['chapter']} [{tag}]: "
            f"crops={result['crop_count']}, golden={result['golden_ok']}"
        )
        print(msg)
        for err in result["errors"]:
            print(f"  [!] {err}")

    if not result["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
