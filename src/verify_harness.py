"""Verification harness for Breaker verdicts, visual crop QA, golden checks, and pre-Notion audits."""

from __future__ import annotations

import argparse
import hashlib
import json
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

from PIL import Image
from pydantic import ValidationError

from src.extract_handwriting import DEFAULT_TARGET_HEIGHT
from src.models import (
    BreakerFinding,
    BreakerVerdict,
    ChapterRef,
    IngestionStatusReport,
    ManifestEntry,
    VisualAuditVerdict,
    VisualCropIssue,
)
from src.render_contact_sheet import discover_crop_files, render_chapter_contact_sheet
from src.shared import (
    ANKI_TSV,
    COMPONENTS_JSON,
    CROPS_DIR,
    CROPS_JSON,
    STATUS_JSON_PATH,
    VOCABULARY_JSON,
    WORKSPACE_ROOT,
    entry_chapter_ref,
    parse_chapter_ref_from_path,
    resolve_chapter_ref,
    resolve_cli_chapter_ref,
    resolve_crops_dir,
)

ALLOWED_REPRODUCER_BINS = frozenset({"pytest", "ruff", "mypy", "vulture", "python", "python3"})
FORBIDDEN_SHELL_TOKENS = ("&&", "||", ";", "|", ">", "<", "`", "$(", "\n", "\r")
GOLDEN_ORACLE_REL = Path("tests") / "golden" / "chapters_1_to_9.sha256.json"


def _parse_allowlisted_cmd(cmd: str) -> list[str]:
    """Parses a reproducer command and verifies it invokes an allowlisted Python/gate binary."""
    if any(tok in cmd for tok in FORBIDDEN_SHELL_TOKENS):
        msg = f"Disallowed shell metacharacter in reproducer command: {cmd!r}"
        raise ValueError(msg)

    argv = shlex.split(cmd)
    if not argv:
        msg = "Reproducer command must not be empty."
        raise ValueError(msg)

    raw_exe = argv[0]
    exe_name = Path(raw_exe).name
    if exe_name not in ALLOWED_REPRODUCER_BINS:
        msg = f"Disallowed reproducer executable {raw_exe!r}; allowed: {sorted(ALLOWED_REPRODUCER_BINS)}"
        raise ValueError(msg)

    venv_bin = Path(sys.executable).resolve().parent
    if "/" in raw_exe or "\\" in raw_exe:
        candidate = Path(raw_exe)
        resolved_candidate = (Path(WORKSPACE_ROOT) / candidate).resolve() if not candidate.is_absolute() else candidate
        if resolved_candidate != Path(sys.executable).resolve() and resolved_candidate.parent != venv_bin:
            msg = f"Disallowed executable path outside active Python environment: {raw_exe!r}"
            raise ValueError(msg)
        argv[0] = str(resolved_candidate)
    elif exe_name in {"python", "python3"}:
        argv[0] = sys.executable
    else:
        sibling = venv_bin / exe_name
        argv[0] = str(sibling) if sibling.exists() else exe_name
    return argv


def _run_reproducer(cmd: str, *, cwd: str | None = None) -> tuple[bool, str]:
    """Executes an allowlisted reproducer command and returns (failed_as_claimed, summary_output)."""
    argv = _parse_allowlisted_cmd(cmd)
    proc = subprocess.run(
        argv,
        shell=False,
        cwd=cwd or WORKSPACE_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    output = (proc.stdout + "\n" + proc.stderr).strip()
    snippet = output.splitlines()[-1] if output else f"exit={proc.returncode}"
    return proc.returncode != 0, snippet


def format_breaker_finding(finding: BreakerFinding) -> str:
    """Formats a BreakerFinding into a concise human-readable line."""
    loc = f"{finding.file_path}:{finding.line_number}" if finding.line_number is not None else finding.file_path
    return f"[{finding.severity}] {loc} — {finding.description} (repro: `{finding.reproducer_cmd}`)"


def format_visual_issue(issue: VisualCropIssue) -> str:
    """Formats a VisualCropIssue into a concise human-readable line."""
    return f"[#{issue.index}] {issue.character} ({issue.issue_type}): {issue.details}"


def validate_breaker_verdict(
    verdict_data: dict[str, Any],
    *,
    run_reproducers: bool = False,
    cwd: str | None = None,
) -> BreakerVerdict:
    """Validates Breaker verdict JSON and optionally verifies FAIL reproducer commands deterministically."""
    verdict = BreakerVerdict.model_validate(verdict_data)
    if verdict.status == "PASS" or not run_reproducers:
        return verdict

    kept: list[BreakerFinding] = []
    dismissed_logs: list[str] = []
    for finding in verdict.findings:
        failed, snippet = _run_reproducer(finding.reproducer_cmd, cwd=cwd)
        if failed:
            kept.append(finding)
        else:
            dismissed_logs.append(f"{format_breaker_finding(finding)} -> {snippet}")

    if not kept:
        return BreakerVerdict(
            status="PASS",
            summary=(
                f"Downgraded FAIL to PASS: 0/{len(verdict.findings)} finding(s) reproduced "
                f"({verdict.summary}; dismissed={len(dismissed_logs)})"
            ),
            findings=[],
        )

    return BreakerVerdict(
        status="FAIL",
        summary=f"Confirmed {len(kept)}/{len(verdict.findings)} finding(s): {verdict.summary}",
        findings=kept,
    )


def validate_visual_audit_verdict(verdict_data: dict[str, Any]) -> VisualAuditVerdict:
    """Validates Vision QA contact-sheet audit output against VisualAuditVerdict."""
    verdict = VisualAuditVerdict.model_validate(verdict_data)
    _ = [format_visual_issue(issue) for issue in verdict.issues]
    return verdict


def _check_golden_counts_and_anki(
    golden: dict[str, Any],
    *,
    vocab_path: Path,
    components_path: Path,
    anki_path: Path,
    status_path: Path,
) -> list[str]:
    errors: list[str] = []
    graduated = [ChapterRef.parse(ref) for ref in golden.get("graduated_chapters", [])]
    expected_counts: dict[str, int] = dict(golden.get("chapter_vocabulary_counts", {}))

    vocab_data = json.loads(vocab_path.read_text(encoding="utf-8"))
    for ref in graduated:
        actual_cnt = sum(1 for item in vocab_data if isinstance(item, dict) and entry_chapter_ref(item) == ref)
        exp_cnt = expected_counts.get(ref.status_key)
        if actual_cnt != exp_cnt:
            errors.append(f"Golden {ref.key} vocab count mismatch: expected {exp_cnt}, got {actual_cnt}")

    comps_data = json.loads(components_path.read_text(encoding="utf-8"))
    if len(comps_data) != golden.get("components_count"):
        errors.append(
            f"Golden components count mismatch: expected {golden.get('components_count')}, got {len(comps_data)}"
        )

    anki_bytes = anki_path.read_bytes()
    anki_rows = [line for line in anki_bytes.decode("utf-8").splitlines() if line.strip()]
    if len(anki_rows) != golden.get("anki_tsv_row_count"):
        errors.append(
            f"Golden anki.tsv row count mismatch: expected {golden.get('anki_tsv_row_count')}, got {len(anki_rows)}"
        )

    anki_sha = hashlib.sha256(anki_bytes).hexdigest()
    if anki_sha != golden.get("anki_tsv_sha256"):
        errors.append(f"Golden anki.tsv SHA-256 mismatch: expected {golden.get('anki_tsv_sha256')}, got {anki_sha}")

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
    run_pytest: bool = True,
) -> dict[str, Any]:
    """Verifies immutable Chapters 1-9 golden oracle counts, Anki digest, and regression suite."""
    oracle_file = Path(golden_path) if golden_path is not None else Path(WORKSPACE_ROOT) / GOLDEN_ORACLE_REL
    if not oracle_file.is_file():
        return {"ok": False, "graduated_chapters": [], "errors": [f"Missing golden oracle: {oracle_file}"]}

    golden = json.loads(oracle_file.read_text(encoding="utf-8"))
    graduated = [ChapterRef.parse(ref).key for ref in golden.get("graduated_chapters", [])]
    errors = _check_golden_counts_and_anki(
        golden,
        vocab_path=Path(vocab_path) if vocab_path is not None else Path(VOCABULARY_JSON),
        components_path=Path(components_path) if components_path is not None else Path(COMPONENTS_JSON),
        anki_path=Path(anki_path) if anki_path is not None else Path(ANKI_TSV),
        status_path=Path(status_path) if status_path is not None else Path(STATUS_JSON_PATH),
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
) -> ChapterRef:
    """Resolves target ChapterRef for run_pre_notion_audit, honoring path context when overridden."""
    if handwriting_dir is None:
        return resolve_cli_chapter_ref(
            chapter,
            book=book,
            crops_dir=CROPS_DIR,
            crops_json_path=CROPS_JSON,
        )
    if isinstance(chapter, ChapterRef):
        return resolve_chapter_ref(chapter, book=book)
    if book is not None or ":" in str(chapter):
        return resolve_chapter_ref(chapter, book=book)
    path_ref = parse_chapter_ref_from_path(handwriting_dir)
    if path_ref is not None and path_ref.chapter == int(chapter):
        return path_ref
    return resolve_chapter_ref(chapter)


def run_pre_notion_audit(
    chapter: int | str | ChapterRef,
    *,
    book: str | None = None,
    handwriting_dir: str | Path | None = None,
    crops_json: str | Path | None = None,
    verify_golden: bool = True,
    generate_contact_sheet: bool = True,
    run_golden_pytest: bool = True,
) -> dict[str, Any]:
    """Runs pre-Notion visual contact-sheet, crop manifest/height, and golden differential audits."""
    target_ref = _resolve_audit_target(chapter, book, handwriting_dir)
    errors: list[str] = []
    golden_ok = True
    if verify_golden:
        golden_res = verify_golden_oracle(run_pytest=run_golden_pytest)
        golden_ok = bool(golden_res["ok"])
        errors.extend(golden_res["errors"])

    chapter_dir = (
        Path(handwriting_dir) if handwriting_dir is not None else resolve_crops_dir(target_ref, base_dir=CROPS_DIR)
    )
    crops_json_path = Path(crops_json) if crops_json is not None else Path(CROPS_JSON)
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


def _handle_schema_flags(args: argparse.Namespace) -> bool:
    if args.print_breaker_schema:
        print(json.dumps(BreakerVerdict.model_json_schema(), indent=2))
        return True
    if args.print_visual_schema:
        print(json.dumps(VisualAuditVerdict.model_json_schema(), indent=2))
        return True
    return False


def _handle_verdict_validation(args: argparse.Namespace) -> int | None:
    if args.validate_verdict:
        raw = json.loads(Path(args.validate_verdict).read_text(encoding="utf-8"))
        verdict = validate_breaker_verdict(raw, run_reproducers=args.run_reproducers)
        if args.json:
            print(verdict.model_dump_json(indent=2))
        else:
            print(f"BreakerVerdict [{verdict.status}]: {verdict.summary}")
            for finding in verdict.findings:
                print(f"  - {format_breaker_finding(finding)}")
        return 0 if verdict.status == "PASS" else 1

    if args.validate_visual_verdict:
        raw = json.loads(Path(args.validate_visual_verdict).read_text(encoding="utf-8"))
        visual = validate_visual_audit_verdict(raw)
        if args.json:
            print(visual.model_dump_json(indent=2))
        else:
            msg = (
                f"VisualAuditVerdict [{visual.status}] "
                f"(Book {visual.book} Ch {visual.chapter}, {visual.checked_count} crops): {visual.summary}"
            )
            print(msg)
            for issue in visual.issues:
                print(f"  - {format_visual_issue(issue)}")
        return 0 if visual.status == "PASS" else 1

    return None


def main() -> None:
    """CLI entry point for verification harness audits and Pydantic verdict checks."""
    parser = argparse.ArgumentParser(description="Verification harness for Breaker verdicts and pre-Notion audits")
    parser.add_argument("--book", default=None, help="Book ID (e.g. '1-2', '2-1'); required when chapter is ambiguous")
    parser.add_argument("--chapter", default=None, help="Run pre-Notion QA audit for chapter N or '<book>:<chapter>'")
    parser.add_argument("--handwriting-dir", default=None, help="Override handwriting directory for --chapter audit")
    parser.add_argument(
        "--crops-manifest", default=None, help="Override crops manifest JSON (default: data/crops.json)"
    )
    parser.add_argument("--skip-golden", action="store_true", help="Skip Chapters 1-9 golden oracle check")
    parser.add_argument("--skip-golden-pytest", action="store_true", help="Skip nested pytest run on golden oracle")
    parser.add_argument("--validate-verdict", default=None, help="Path to BreakerVerdict JSON file")
    parser.add_argument("--run-reproducers", action="store_true", help="Run allowlisted reproducer commands on FAIL")
    parser.add_argument("--validate-visual-verdict", default=None, help="Path to VisualAuditVerdict JSON file")
    parser.add_argument("--print-breaker-schema", action="store_true", help="Print BreakerVerdict JSON schema")
    parser.add_argument("--print-visual-schema", action="store_true", help="Print VisualAuditVerdict JSON schema")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args()

    if _handle_schema_flags(args):
        return

    exit_code = _handle_verdict_validation(args)
    if exit_code is not None:
        if exit_code != 0:
            sys.exit(exit_code)
        return

    if args.chapter is None:
        parser.error("Provide --chapter, --validate-verdict, --validate-visual-verdict, or a --print-*-schema flag.")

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
