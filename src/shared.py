"""Centralized constants, path resolution, duplicate merging, sorting, and Anki TSV export."""

from __future__ import annotations

import csv
import json
import os
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterable

from src.models import LEGACY_BOOK_CHAPTERS, ChapterRef, ComponentEntry, VocabEntry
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
    "MEDIA_ROOT",
    "MY_WRITING_DIR",
    "PINYIN_ACCENTS",
    "QUIZES_DIR",
    "STATIC_DIR",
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
    "discover_chapter_refs",
    "entry_chapter_ref",
    "export_anki_tsv",
    "format_logical_jpg_path",
    "group_and_merge_vocabulary",
    "infer_legacy_book",
    "is_legacy_ref",
    "load_dictionary_stroke_counts",
    "load_dotenv",
    "merge_duplicate_entries",
    "parse_chapter_ref_from_path",
    "remove_accents",
    "resolve_book_scan_path",
    "resolve_chapter_ref",
    "resolve_class_notes_dir",
    "resolve_cli_chapter_ref",
    "resolve_media_path",
    "resolve_quiz_output_path",
    "resolve_writing_dir",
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

STATUS_JSON_PATH = os.path.join(WORKSPACE_ROOT, "ingestion_status.json")

DATA_SOURCE_ID = os.environ.get("NOTION_DATA_SOURCE_ID", "3e9ce150-ad87-80a9-830f-000b635afc70")

SYLLABUS_CATEGORIES: tuple[str, ...] = ("Vocabulary", "Proper Noun", "Phrases")
DERIVATIVE_CATEGORIES: tuple[str, ...] = ("Radical", "Component", "Character")

WORKSHEET_PAD_PX = 70
WORKSHEET_BOX_HEIGHT_PX = 343

CHAR_ALIASES: dict[str, str] = {
    "台南": "臺南",
    "台東": "臺東",
    "姐姐 (=姊姊)": "姐姐",
    "烏龍茶": "烏龍",
}


_MAX_SORT_KEY: tuple[tuple[tuple[int, int, str], ...], str, int] = (((999999, 999999, ""),), "~", 999999)
_FLAT_CHAPTER_DIR_RE = re.compile(r"^chapter-(\d+)$")
_BOOK_PREFIX_RE = re.compile(r"^book-([A-Za-z0-9]+(?:-[A-Za-z0-9]+)*)$")
_SCAN_PDF_RE = re.compile(r"^vocabulary-chapter-(\d+)\.pdf$")


def infer_legacy_book(chapter: int) -> str | None:
    """Returns canonical legacy book ('1-1' for Ch 1..5, '1-2' for Ch 6..10), else None."""
    for book_id, ch_range in LEGACY_BOOK_CHAPTERS.items():
        if chapter in ch_range:
            return book_id
    return None


def is_legacy_ref(ref: ChapterRef) -> bool:
    """Returns True iff ref points into flat-layout legacy volumes (1-1:1..5 or 1-2:6..10)."""
    expected = LEGACY_BOOK_CHAPTERS.get(ref.book)
    return expected is not None and ref.chapter in expected


def entry_chapter_ref(entry: dict[str, Any]) -> ChapterRef | None:
    """Extracts a validated ChapterRef from a dict (inferring legacy book only if omitted)."""
    raw_ch = entry.get("chapter")
    if not isinstance(raw_ch, int) or isinstance(raw_ch, bool) or raw_ch < 1:
        return None
    raw_book = entry.get("book")
    if isinstance(raw_book, str) and raw_book.strip():
        return ChapterRef(book=raw_book.strip(), chapter=raw_ch)
    inferred = infer_legacy_book(raw_ch)
    if inferred is None:
        return None
    return ChapterRef(book=inferred, chapter=raw_ch)


def parse_chapter_ref_from_path(path: str | Path) -> ChapterRef | None:
    """Parses ChapterRef from .../book-<id>/chapter-<n>/... or legacy .../chapter-<n>/... paths."""
    parts = list(Path(path).parts)
    for idx, part in enumerate(parts):
        m_ch = _FLAT_CHAPTER_DIR_RE.match(part)
        if not m_ch:
            continue
        ch_num = int(m_ch.group(1))
        if idx > 0:
            m_book = _BOOK_PREFIX_RE.match(parts[idx - 1])
            if m_book:
                return ChapterRef(book=m_book.group(1), chapter=ch_num)
        inferred = infer_legacy_book(ch_num)
        return ChapterRef(book=inferred, chapter=ch_num) if inferred is not None else None
    return None


def _scan_book_subdir_pdfs(book_dir: Path, book_id: str) -> set[ChapterRef]:
    """Scans a book-<id>/ directory for vocabulary-chapter-<n>.pdf files."""
    refs: set[ChapterRef] = set()
    for child in book_dir.iterdir():
        if not child.is_file():
            continue
        m_pdf = _SCAN_PDF_RE.match(child.name)
        if m_pdf:
            refs.add(ChapterRef(book=book_id, chapter=int(m_pdf.group(1))))
    return refs


def _scan_scans_dir_refs(scans_dir: str) -> set[ChapterRef]:
    """Discovers ChapterRefs from legacy flat PDFs and book-<id>/vocabulary-chapter-<n>.pdf."""
    root = Path(scans_dir)
    if not root.exists():
        return set()
    refs: set[ChapterRef] = set()
    for item in root.iterdir():
        if item.is_file():
            match = _SCAN_PDF_RE.match(item.name)
            inferred = infer_legacy_book(int(match.group(1))) if match else None
            if match and inferred is not None:
                refs.add(ChapterRef(book=inferred, chapter=int(match.group(1))))
        elif item.is_dir():
            m_book = _BOOK_PREFIX_RE.match(item.name)
            if m_book:
                refs |= _scan_book_subdir_pdfs(item, m_book.group(1))
    return refs


def _scan_chapter_tree_refs(base_dir: str, exclude_names: set[str] | None = None) -> set[ChapterRef]:
    """Discovers ChapterRefs from legacy chapter-<n>/ and nested book-<id>/chapter-<n>/ trees."""
    root = Path(base_dir)
    if not root.exists():
        return set()
    excluded = exclude_names or set()
    refs: set[ChapterRef] = set()
    for item in root.iterdir():
        if not item.is_dir() or item.name in excluded:
            continue
        m_ch = _FLAT_CHAPTER_DIR_RE.match(item.name)
        if m_ch:
            ch_num = int(m_ch.group(1))
            inferred = infer_legacy_book(ch_num)
            if inferred is not None:
                refs.add(ChapterRef(book=inferred, chapter=ch_num))
            continue
        m_book = _BOOK_PREFIX_RE.match(item.name)
        if m_book:
            book_id = m_book.group(1)
            for child in item.iterdir():
                if child.is_dir():
                    m_sub = _FLAT_CHAPTER_DIR_RE.match(child.name)
                    if m_sub:
                        refs.add(ChapterRef(book=book_id, chapter=int(m_sub.group(1))))
    return refs


def _scan_vocab_file_refs(vocab_path: str) -> set[ChapterRef]:
    """Extracts unique ChapterRefs present in data/vocabulary.json."""
    target = Path(vocab_path)
    if not target.exists():
        return set()
    try:
        items = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return set()
    if not isinstance(items, list):
        return set()
    refs: set[ChapterRef] = set()
    for item in items:
        if isinstance(item, dict):
            ref = entry_chapter_ref(item)
            if ref is not None:
                refs.add(ref)
    return refs


def discover_chapter_refs(
    *,
    scans_dir: str | None = None,
    notes_dir: str | None = None,
    writing_dir: str | None = None,
    vocab_path: str | None = None,
) -> list[ChapterRef]:
    """Discovers sorted unique (book, chapter) references across local media dirs and vocabulary.json."""
    refs: set[ChapterRef] = set()
    refs |= _scan_scans_dir_refs(scans_dir if scans_dir is not None else BOOK_SCANS_DIR)
    notes_root = notes_dir if notes_dir is not None else CLASS_NOTES_DIR
    refs |= _scan_chapter_tree_refs(notes_root, exclude_names={"my-writing"})
    refs |= _scan_chapter_tree_refs(writing_dir if writing_dir is not None else MY_WRITING_DIR)
    refs |= _scan_vocab_file_refs(vocab_path if vocab_path is not None else VOCABULARY_JSON)
    return sorted(refs)


def _parse_int_or_ref(chapter: int | str | ChapterRef, book: str | None) -> ChapterRef | int:
    """Parses explicit ChapterRef, '<book>:<ch>', or integer chapter with optional book check."""
    if isinstance(chapter, ChapterRef):
        if book is not None and chapter.book != book:
            msg = f"Conflicting book arguments: '{book}' vs '{chapter.book}'."
            raise ValueError(msg)
        return chapter
    if isinstance(chapter, str):
        raw = chapter.strip()
        if ":" in raw:
            parsed = ChapterRef.parse(raw)
            if book is not None and parsed.book != book:
                msg = f"Conflicting book arguments: '--book {book}' vs '{parsed.key}'."
                raise ValueError(msg)
            return parsed
        if not raw.isdigit():
            msg = f"Invalid chapter specification '{chapter}'."
            raise ValueError(msg)
        return int(raw)
    return chapter


def resolve_chapter_ref(
    chapter: int | str | ChapterRef,
    book: str | None = None,
    *,
    known_refs: Iterable[ChapterRef] = (),
) -> ChapterRef:
    """Resolves a composite ChapterRef unambiguously, raising ValueError if --book is required."""
    parsed = _parse_int_or_ref(chapter, book)
    if isinstance(parsed, ChapterRef):
        return parsed
    ch_num = parsed
    if book is not None:
        return ChapterRef(book=book, chapter=ch_num)
    matches = sorted({r for r in known_refs if r.chapter == ch_num})
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        books_str = ", ".join(m.book for m in matches)
        msg = f"Ambiguous chapter {ch_num} found in multiple books ({books_str}). Pass --book explicitly."
        raise ValueError(msg)
    inferred = infer_legacy_book(ch_num)
    if inferred is not None:
        return ChapterRef(book=inferred, chapter=ch_num)
    msg = f"Cannot infer book for chapter {ch_num}. Pass --book explicitly."
    raise ValueError(msg)


def resolve_cli_chapter_ref(
    chapter: int | str | ChapterRef,
    book: str | None = None,
    *,
    scans_dir: str | None = None,
    notes_dir: str | None = None,
    writing_dir: str | None = None,
    vocab_path: str | None = None,
) -> ChapterRef:
    """Resolves a CLI --chapter/--book pair against discovered workspace references."""
    known = discover_chapter_refs(
        scans_dir=scans_dir,
        notes_dir=notes_dir,
        writing_dir=writing_dir,
        vocab_path=vocab_path,
    )
    return resolve_chapter_ref(chapter, book=book, known_refs=known)


def format_logical_jpg_path(ref: ChapterRef, char_key: str) -> str:
    """Returns a portable POSIX relative path for a chapter handwriting crop."""
    if is_legacy_ref(ref):
        return f"class-notes/my-writing/chapter-{ref.chapter}/{char_key}.jpg"
    return f"class-notes/my-writing/book-{ref.book}/chapter-{ref.chapter}/{char_key}.jpg"


def resolve_book_scan_path(ref: ChapterRef, base_dir: str | None = None) -> Path:
    """Resolves textbook scan PDF path without falling back from future books to legacy flat paths."""
    root = Path(base_dir if base_dir is not None else BOOK_SCANS_DIR)
    if is_legacy_ref(ref):
        return root / f"vocabulary-chapter-{ref.chapter}.pdf"
    return root / f"book-{ref.book}" / f"vocabulary-chapter-{ref.chapter}.pdf"


def resolve_class_notes_dir(ref: ChapterRef, base_dir: str | None = None) -> Path:
    """Resolves class-notes directory without falling back from future books to legacy flat paths."""
    root = Path(base_dir if base_dir is not None else CLASS_NOTES_DIR)
    if is_legacy_ref(ref):
        return root / f"chapter-{ref.chapter}"
    return root / f"book-{ref.book}" / f"chapter-{ref.chapter}"


def resolve_writing_dir(ref: ChapterRef, base_dir: str | None = None) -> Path:
    """Resolves my-writing directory without falling back from future books to legacy flat paths."""
    root = Path(base_dir if base_dir is not None else MY_WRITING_DIR)
    if is_legacy_ref(ref):
        return root / f"chapter-{ref.chapter}"
    return root / f"book-{ref.book}" / f"chapter-{ref.chapter}"


def resolve_quiz_output_path(ref: ChapterRef, filename: str, base_dir: str | None = None) -> Path:
    """Resolves quiz output PDF path inside legacy quizes/ or quizes/book-<id>/."""
    root = Path(base_dir if base_dir is not None else QUIZES_DIR)
    if is_legacy_ref(ref):
        return root / filename
    return root / f"book-{ref.book}" / filename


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


def _vocab_order_key(item: dict[str, Any]) -> tuple[tuple[tuple[tuple[int, int, str], ...], str, int], str, str, str]:
    """Deterministic total-order sort key: (ChapterRef, timestamp, pinyin, character)."""
    ref = entry_chapter_ref(item)
    return (
        ref.sort_key if ref is not None else _MAX_SORT_KEY,
        str(item.get("timestamp") or "9999-99-99"),
        str(item.get("pinyin") or "").lower(),
        str(item.get("character") or ""),
    )


def sort_vocabulary(vocab_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Sorts syllabus vocabulary items deterministically by ((book, chapter), timestamp, pinyin, character)."""
    return sorted(vocab_items, key=_vocab_order_key)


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


def _entry_merge_sort_key(
    item: dict[str, Any],
) -> tuple[tuple[tuple[tuple[int, int, str], ...], str, int], str, str, str]:
    """Merge ordering key prioritizing earliest (book, chapter), then timestamp, pinyin, english."""
    ref = entry_chapter_ref(item)
    return (
        ref.sort_key if ref is not None else _MAX_SORT_KEY,
        str(item.get("timestamp") or "9999-99-99"),
        str(item.get("pinyin") or ""),
        str(item.get("english") or ""),
    )


def merge_duplicate_entries(entries: list[dict[str, Any]]) -> dict[str, Any]:
    """Merges multiple syllabus entries for the same character across books/chapters without clobbering."""
    if not entries:
        msg = "entries must not be empty"
        raise ValueError(msg)
    sorted_entries = sorted(entries, key=_entry_merge_sort_key)
    base = dict(sorted_entries[0])
    refs: list[str] = []
    for entry in sorted_entries:
        ref = entry_chapter_ref(entry)
        if ref is not None and ref.key not in refs:
            refs.append(ref.key)
    base_ref = entry_chapter_ref(sorted_entries[0])
    if base_ref is not None:
        base["book"] = base_ref.book
    base["chapter_refs"] = refs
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


def group_and_merge_vocabulary(
    vocab_items: list[dict[str, Any]],
    *,
    normalize_aliases: bool = True,
) -> dict[str, dict[str, Any]]:
    """Groups vocabulary items by character key (alias-normalized by default) and merges duplicates."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for item in vocab_items:
        raw_char = str(item.get("character") or "").strip()
        if not raw_char:
            continue
        char_key = clean_character_name(raw_char) if normalize_aliases else raw_char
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

    learned_items = [row for row in sort_vocabulary(vocab_items) if _is_exportable_syllabus_row(row)]
    merged_by_hanzi = group_and_merge_vocabulary(learned_items, normalize_aliases=False)

    target_output.parent.mkdir(parents=True, exist_ok=True)
    with target_output.open("w", encoding="utf-8", newline="") as fout:
        writer = csv.writer(fout, delimiter="\t", lineterminator="\n")
        for hanzi, merged in merged_by_hanzi.items():
            ref_keys = merged.get("chapter_refs") or []
            tags = [ChapterRef.parse(ref_key).anki_tag for ref_key in ref_keys]
            writer.writerow(
                [
                    hanzi,
                    convert_to_numbered(str(merged.get("pinyin") or "")),
                    str(merged.get("english") or "").strip(),
                    " ".join(tags),
                ]
            )

    return len(merged_by_hanzi)


def _canonicalize_vocab_item(item: dict[str, Any]) -> dict[str, Any]:
    """Validates and normalizes a vocabulary dict into canonical 11-field VocabEntry order."""
    normalized = {
        "character": item["character"],
        "pinyin": item["pinyin"],
        "english": item["english"],
        "book": item.get("book") or "",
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
