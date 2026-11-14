"""Centralized constants, path resolution, duplicate merging, sorting, and Anki TSV export."""

from __future__ import annotations

import csv
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

from src.models import ComponentEntry, VocabEntry
from src.pinyin import (
    PINYIN_ACCENTS,
    TONE_MAP,
    ZHUYIN_TONES,
    convert_to_numbered,
    detect_pinyin_tone,
    remove_accents,
    split_pinyin_syllables,
    tone_to_tone3,
)

__all__ = [
    "ANKI_TSV",
    "BOOK_SCANS_DIR",
    "CHAR_ALIASES",
    "CLASS_NOTES_DIR",
    "COMPONENTS_JSON",
    "DATA_DIR",
    "DATA_SOURCE_ID",
    "DERIVATIVE_CATEGORIES",
    "DICTIONARY_JSONL",
    "LEDGER_JSON",
    "MEDIA_ROOT",
    "MY_WRITING_DIR",
    "PINYIN_ACCENTS",
    "QUIZES_DIR",
    "STATIC_DIR",
    "STATUS_DIR",
    "STATUS_JSON_PATH",
    "SYLLABUS_CATEGORIES",
    "TONE_MAP",
    "VOCABULARY_JSON",
    "WORKSHEET_BOX_HEIGHT_PX",
    "WORKSHEET_PAD_PX",
    "WORKSPACE_ROOT",
    "ZHUYIN_TONES",
    "clean_character_name",
    "convert_to_numbered",
    "detect_pinyin_tone",
    "export_anki_tsv",
    "format_logical_jpg_path",
    "group_and_merge_vocabulary",
    "load_dictionary_stroke_counts",
    "load_dotenv",
    "merge_duplicate_entries",
    "remove_accents",
    "resolve_media_path",
    "save_components",
    "save_vocabulary",
    "sort_components",
    "sort_vocabulary",
    "split_pinyin_syllables",
    "tone_to_tone3",
]

SCRIPTS_ROOT = str(Path(__file__).resolve().parent)
WORKSPACE_ROOT = str(Path(SCRIPTS_ROOT).parent)


def _parse_env_line(line: str) -> tuple[str, str] | None:
    """Parses a single key=value line from a .env file."""
    stripped = line.strip()
    if not stripped or stripped.startswith("#") or "=" not in stripped:
        return None
    key, val = stripped.split("=", 1)
    clean_key = key.strip()
    clean_val = val.strip().strip('"').strip("'")
    return (clean_key, clean_val) if clean_key else None


def load_dotenv(dotenv_path: str | None = None) -> None:
    """Minimal standard-library .env loader that populates unset environment variables."""
    target = Path(dotenv_path) if dotenv_path is not None else Path(WORKSPACE_ROOT) / ".env"
    if not target.exists():
        return
    try:
        for line in target.read_text(encoding="utf-8").splitlines():
            parsed = _parse_env_line(line)
            if parsed is not None and parsed[0] not in os.environ:
                os.environ[parsed[0]] = parsed[1]
    except OSError:
        return


load_dotenv()


def _resolve_media_root() -> str:
    """Resolves MEDIA_ROOT from MANDARIN_MEDIA_DIR or defaults to WORKSPACE_ROOT."""
    env_media = os.environ.get("MANDARIN_MEDIA_DIR")
    if not env_media:
        return WORKSPACE_ROOT
    resolved = str(Path(env_media).resolve())
    if not Path(resolved).exists():
        print(f"[Warning] MANDARIN_MEDIA_DIR is set to '{resolved}', but directory does not exist!", file=sys.stderr)
    return resolved


MEDIA_ROOT = _resolve_media_root()

BOOK_SCANS_DIR = os.path.join(MEDIA_ROOT, "vocabulary", "book-scans")
CLASS_NOTES_DIR = os.path.join(MEDIA_ROOT, "class-notes")
MY_WRITING_DIR = os.path.join(MEDIA_ROOT, "class-notes", "my-writing")
QUIZES_DIR = os.path.join(MEDIA_ROOT, "quizes")

DATA_DIR = os.path.join(WORKSPACE_ROOT, "data")
STATIC_DIR = os.path.join(DATA_DIR, "static")

VOCABULARY_JSON = os.path.join(DATA_DIR, "vocabulary.json")
COMPONENTS_JSON = os.path.join(DATA_DIR, "components.json")
ANKI_TSV = os.path.join(DATA_DIR, "anki.tsv")
DICTIONARY_JSONL = os.path.join(STATIC_DIR, "dictionary.jsonl")

STATUS_DIR = os.path.join(WORKSPACE_ROOT, "status")
STATUS_JSON_PATH = os.path.join(STATUS_DIR, "ingestion_status.json")
LEDGER_JSON = os.path.join(STATUS_DIR, "ledger.json")

DATA_SOURCE_ID = os.environ.get("NOTION_DATA_SOURCE_ID", "3e9ce150-ad87-80a9-830f-000b635afc70")

SYLLABUS_CATEGORIES: tuple[str, ...] = ("Vocabulary", "Proper Noun", "Phrases")
DERIVATIVE_CATEGORIES: tuple[str, ...] = ("Radical", "Component", "Character")

WORKSHEET_PAD_PX = 70
WORKSHEET_BOX_HEIGHT_PX = 440

CHAR_ALIASES: dict[str, str] = {
    "台南": "臺南",
    "台東": "臺東",
    "姐姐 (=姊姊)": "姐姐",
    "烏龍茶": "烏龍",
}


def format_logical_jpg_path(chapter: int, char_key: str) -> str:
    """Returns a portable POSIX relative path for a chapter handwriting crop."""
    return f"class-notes/my-writing/chapter-{chapter}/{char_key}.jpg"


def resolve_media_path(path_str: str) -> str:
    """Resolves a logical media path against MEDIA_ROOT first, falling back to WORKSPACE_ROOT."""
    if not path_str:
        return ""
    if os.path.isabs(path_str):
        return path_str
    norm = path_str.replace("/", os.sep).replace("\\", os.sep)
    candidate_media = os.path.join(MEDIA_ROOT, norm)
    if Path(candidate_media).exists():
        return candidate_media
    return os.path.join(WORKSPACE_ROOT, norm)


def clean_character_name(char_str: str) -> str:
    """Normalizes parenthetical variants and known syllabus aliases."""
    if char_str in CHAR_ALIASES:
        return CHAR_ALIASES[char_str]
    return re.sub(r"\s*\(.*?\)", "", char_str).strip()


_STROKE_CACHE: dict[str, dict[str, int]] = {}


def _parse_stroke_line(line: str) -> tuple[str, int] | None:
    """Extracts (character, stroke_count) from a single JSONL line."""
    stripped = line.strip()
    if not stripped:
        return None
    try:
        entry = json.loads(stripped)
    except json.JSONDecodeError:
        return None
    char = entry.get("character")
    matches = entry.get("matches")
    if isinstance(char, str) and char and isinstance(matches, list) and matches:
        return char, len(matches)
    return None


def load_dictionary_stroke_counts(dict_path: str | None = None) -> dict[str, int]:
    """Loads character stroke counts from data/static/dictionary.jsonl with in-memory caching."""
    if dict_path is None and "default" in _STROKE_CACHE:
        return _STROKE_CACHE["default"]

    target_path = Path(dict_path or DICTIONARY_JSONL)
    counts: dict[str, int] = {}
    if target_path.exists():
        for line in target_path.read_text(encoding="utf-8").splitlines():
            parsed = _parse_stroke_line(line)
            if parsed is not None:
                counts[parsed[0]] = parsed[1]

    if dict_path is None:
        _STROKE_CACHE["default"] = counts
    return counts


def sort_vocabulary(vocab_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Sorts syllabus vocabulary items deterministically by (chapter, timestamp, pinyin, character)."""
    return sorted(
        vocab_items,
        key=lambda x: (
            x.get("chapter") or 999,
            x.get("timestamp") or "9999-99-99",
            str(x.get("pinyin") or "").lower(),
            str(x.get("character") or ""),
        ),
    )


def sort_components(
    comp_items: list[dict[str, Any]],
    stroke_counts: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """Sorts unlearned building blocks deterministically by (category_rank, strokes, pinyin, character)."""
    counts = stroke_counts if stroke_counts is not None else load_dictionary_stroke_counts()
    cat_order = {"Radical": 1, "Component": 2, "Character": 3}
    return sorted(
        comp_items,
        key=lambda x: (
            cat_order.get(str(x.get("category") or ""), 99),
            counts.get(str(x.get("character") or ""), 999),
            str(x.get("pinyin") or "").lower(),
            str(x.get("character") or ""),
        ),
    )


def _merge_slash_segments(values: list[str]) -> str:
    """Unions distinct ' / '-delimited segments in order of appearance."""
    segments: list[str] = []
    for val in values:
        for seg in val.split(" / "):
            cleaned = seg.strip()
            if cleaned and cleaned not in segments:
                segments.append(cleaned)
    return " / ".join(segments)


def merge_duplicate_entries(entries: list[dict[str, Any]]) -> dict[str, Any]:
    """Merges multiple syllabus entries for the same character across chapters without clobbering."""
    if not entries:
        msg = "entries must not be empty"
        raise ValueError(msg)
    sorted_entries = sorted(
        entries,
        key=lambda x: (
            int(x["chapter"]) if isinstance(x.get("chapter"), int) else 999,
            str(x.get("timestamp") or "9999-99-99"),
            str(x.get("pinyin") or ""),
            str(x.get("english") or ""),
        ),
    )
    base = dict(sorted_entries[0])
    base["english"] = _merge_slash_segments([str(e.get("english") or "") for e in sorted_entries])
    base["pinyin"] = _merge_slash_segments([str(e.get("pinyin") or "") for e in sorted_entries])
    base["part_of_speech"] = _merge_slash_segments([str(e.get("part_of_speech") or "") for e in sorted_entries])
    base["stroke_url"] = next((str(e["stroke_url"]) for e in sorted_entries if e.get("stroke_url")), "")
    base["timestamp"] = next((str(e["timestamp"]) for e in sorted_entries if e.get("timestamp")), "")
    base["jpg_path"] = next((str(e["jpg_path"]) for e in sorted_entries if e.get("jpg_path")), "")
    merged_comps: list[str] = []
    for entry in sorted_entries:
        for comp in entry.get("components") or []:
            if isinstance(comp, str) and comp not in merged_comps:
                merged_comps.append(comp)
    base["components"] = merged_comps
    return base


def group_and_merge_vocabulary(vocab_items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Groups vocabulary items by cleaned character name and merges duplicates."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for item in vocab_items:
        raw_char = str(item.get("character") or "").strip()
        if not raw_char:
            continue
        char_key = clean_character_name(raw_char)
        groups.setdefault(char_key, []).append(item)
    return {char_key: merge_duplicate_entries(items) for char_key, items in groups.items()}


def _is_exportable_syllabus_row(row: dict[str, Any]) -> bool:
    """Returns True if a vocabulary row is a learned syllabus item eligible for Anki export."""
    hanzi = str(row.get("character") or "").strip()
    category = str(row.get("category") or "").strip()
    timestamp = str(row.get("timestamp") or "").strip()
    return bool(hanzi and timestamp and category in SYLLABUS_CATEGORIES)


def export_anki_tsv(
    vocab_items: list[dict[str, Any]] | None = None,
    output_path: str | None = None,
) -> int:
    """Exports learned syllabus vocabulary into a 4-column TSV file (data/anki.tsv)."""
    target_output = Path(output_path or ANKI_TSV)
    if vocab_items is None:
        vocab_path = Path(VOCABULARY_JSON)
        if not vocab_path.exists():
            return 0
        vocab_items = json.loads(vocab_path.read_text(encoding="utf-8"))

    sorted_items = sort_vocabulary(vocab_items)
    groups: dict[str, list[dict[str, Any]]] = {}
    hanzi_order: list[str] = []
    for row in sorted_items:
        if not _is_exportable_syllabus_row(row):
            continue
        hanzi = str(row["character"]).strip()
        if hanzi not in groups:
            hanzi_order.append(hanzi)
            groups[hanzi] = []
        groups[hanzi].append(row)

    target_output.parent.mkdir(parents=True, exist_ok=True)
    with target_output.open("w", encoding="utf-8", newline="") as fout:
        writer = csv.writer(fout, delimiter="\t", lineterminator="\n")
        for hanzi in hanzi_order:
            group = groups[hanzi]
            merged = merge_duplicate_entries(group)
            tags = list(dict.fromkeys(f"Chapter_{r['chapter']}" for r in group if r.get("chapter") is not None))
            writer.writerow(
                [
                    hanzi,
                    convert_to_numbered(str(merged.get("pinyin") or "")),
                    str(merged.get("english") or "").strip(),
                    " ".join(tags),
                ]
            )

    return len(hanzi_order)


def _canonicalize_vocab_item(item: dict[str, Any]) -> dict[str, Any]:
    """Validates and normalizes a vocabulary dict into canonical 10-field VocabEntry order."""
    normalized = {
        "character": item["character"],
        "pinyin": item["pinyin"],
        "english": item["english"],
        "chapter": item["chapter"],
        "category": item.get("category") or "Vocabulary",
        "part_of_speech": item.get("part_of_speech") or "",
        "stroke_url": item.get("stroke_url") or "",
        "timestamp": item.get("timestamp") or "",
        "jpg_path": item.get("jpg_path") or "",
        "components": list(item.get("components") or []),
    }
    return VocabEntry.model_validate(normalized).model_dump()


def _canonicalize_component_item(item: dict[str, Any]) -> dict[str, Any]:
    """Validates and normalizes a component dict into canonical 6-field ComponentEntry order."""
    normalized = {
        "character": item["character"],
        "pinyin": item["pinyin"],
        "english": item["english"],
        "category": item["category"],
        "stroke_url": item.get("stroke_url") or "",
        "components": list(item.get("components") or []),
    }
    return ComponentEntry.model_validate(normalized).model_dump()


def save_vocabulary(
    vocab_items: list[dict[str, Any]],
    auto_export_anki: bool = True,
    path: str | None = None,
) -> None:
    """Deterministically sorts, validates, and saves vocabulary items to data/vocabulary.json."""
    target_path = Path(path or VOCABULARY_JSON)
    sorted_items = [_canonicalize_vocab_item(it) for it in sort_vocabulary(vocab_items)]
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(json.dumps(sorted_items, ensure_ascii=False, indent=2), encoding="utf-8")
    if auto_export_anki:
        anki_out = str(target_path.parent / "anki.tsv") if path else None
        export_anki_tsv(sorted_items, output_path=anki_out)


def save_components(
    comp_items: list[dict[str, Any]],
    path: str | None = None,
) -> None:
    """Deterministically sorts, validates, and saves unlearned building blocks to data/components.json."""
    target_path = Path(path or COMPONENTS_JSON)
    sorted_items = [_canonicalize_component_item(it) for it in sort_components(comp_items)]
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(json.dumps(sorted_items, ensure_ascii=False, indent=2), encoding="utf-8")
