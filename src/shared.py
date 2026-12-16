"""Centralized constants, path resolution, duplicate merging, sorting, and Anki TSV export."""

from __future__ import annotations

import csv
import json
import os
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterable

from src.models import BOOK_CHAPTER_RANGES, BOOK_ID_PATTERN, ChapterRef, ComponentEntry, VocabEntry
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
    "CROPS_DIR",
    "CROPS_JSON",
    "DATA_DIR",
    "DATA_SOURCE_ID",
    "DERIVATIVE_CATEGORIES",
    "DICTIONARY_JSONL",
    "MEDIA_ROOT",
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
    "PipelinePaths",
    "chapter_ref_sort_key",
    "clean_character_name",
    "convert_to_numbered",
    "count_anki_cards",
    "detect_pinyin_tone",
    "discover_chapter_refs",
    "discover_crop_files",
    "entry_chapter_ref",
    "export_anki_tsv",
    "format_logical_jpg_path",
    "group_and_merge_vocabulary",
    "infer_known_book",
    "load_components",
    "load_crops_manifest",
    "load_dictionary",
    "load_dictionary_stroke_counts",
    "load_dotenv",
    "load_vocabulary",
    "merge_duplicate_entries",
    "parse_chapter_ref_from_path",
    "read_json",
    "remove_accents",
    "resolve_book_scan_path",
    "resolve_chapter_ref",
    "resolve_cjk_ttf",
    "resolve_class_notes_dir",
    "resolve_cli_chapter_ref",
    "resolve_crops_dir",
    "resolve_media_path",
    "resolve_path_hint_chapter_ref",
    "save_components",
    "save_crops_manifest",
    "save_vocabulary",
    "sort_components",
    "sort_vocabulary",
    "split_pinyin_syllables",
    "tone_to_tone3",
    "write_json",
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


@dataclass(frozen=True)
class PipelinePaths:
    """Explicit filesystem paths for pipeline operations, enabling isolated testing without monkeypatching."""

    workspace_root: Path
    media_root: Path
    book_scans_dir: Path
    class_notes_dir: Path
    crops_dir: Path
    quizes_dir: Path
    vocabulary_json: Path
    components_json: Path
    crops_json: Path
    anki_tsv: Path
    dictionary_jsonl: Path
    status_json: Path
    readme_md: Path

    @classmethod
    def from_roots(cls, workspace_root: str | Path, media_root: str | Path | None = None) -> PipelinePaths:
        """Builds an isolated PipelinePaths layout rooted at workspace_root (and optional media_root)."""
        ws = Path(workspace_root)
        media = Path(media_root) if media_root is not None else ws
        data_dir = ws / "data"
        return cls(
            workspace_root=ws,
            media_root=media,
            book_scans_dir=media / "book-scans",
            class_notes_dir=media / "class-notes",
            crops_dir=media / "crops",
            quizes_dir=media / "quizes",
            vocabulary_json=data_dir / "vocabulary.json",
            components_json=data_dir / "components.json",
            crops_json=data_dir / "crops.json",
            anki_tsv=data_dir / "anki.tsv",
            dictionary_jsonl=data_dir / "static" / "dictionary.jsonl",
            status_json=ws / "ingestion_status.json",
            readme_md=ws / "README.md",
        )

    @classmethod
    def default(cls) -> PipelinePaths:
        """Returns the active workspace PipelinePaths derived from module-level defaults."""
        return cls(
            workspace_root=Path(WORKSPACE_ROOT),
            media_root=Path(MEDIA_ROOT),
            book_scans_dir=Path(BOOK_SCANS_DIR),
            class_notes_dir=Path(CLASS_NOTES_DIR),
            crops_dir=Path(CROPS_DIR),
            quizes_dir=Path(QUIZES_DIR),
            vocabulary_json=Path(VOCABULARY_JSON),
            components_json=Path(COMPONENTS_JSON),
            crops_json=Path(CROPS_JSON),
            anki_tsv=Path(ANKI_TSV),
            dictionary_jsonl=Path(DICTIONARY_JSONL),
            status_json=Path(STATUS_JSON_PATH),
            readme_md=Path(WORKSPACE_ROOT) / "README.md",
        )


_DEFAULT_PATHS = PipelinePaths.from_roots(WORKSPACE_ROOT, MEDIA_ROOT)

BOOK_SCANS_DIR = str(_DEFAULT_PATHS.book_scans_dir)
CLASS_NOTES_DIR = str(_DEFAULT_PATHS.class_notes_dir)
CROPS_DIR = str(_DEFAULT_PATHS.crops_dir)
QUIZES_DIR = str(_DEFAULT_PATHS.quizes_dir)

DATA_DIR = str(_DEFAULT_PATHS.vocabulary_json.parent)
STATIC_DIR = str(_DEFAULT_PATHS.dictionary_jsonl.parent)

VOCABULARY_JSON = str(_DEFAULT_PATHS.vocabulary_json)
COMPONENTS_JSON = str(_DEFAULT_PATHS.components_json)
CROPS_JSON = str(_DEFAULT_PATHS.crops_json)
ANKI_TSV = str(_DEFAULT_PATHS.anki_tsv)
DICTIONARY_JSONL = str(_DEFAULT_PATHS.dictionary_jsonl)

STATUS_JSON_PATH = str(_DEFAULT_PATHS.status_json)


def read_json(path: str | Path, default: Any = None) -> Any:
    """Loads UTF-8 JSON from disk, returning default if missing, unreadable, or malformed."""
    target = Path(path)
    if not target.is_file():
        return default
    try:
        return json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def write_json(path: str | Path, payload: Any) -> Path:
    """Writes UTF-8 pretty-printed JSON (ensure_ascii=False, indent=2), creating parent directories."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def _load_json_records(path: str | Path) -> list[dict[str, Any]]:
    data = read_json(path)
    return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []


def load_vocabulary(path: str | Path | None = None) -> list[dict[str, Any]]:
    """Loads syllabus vocabulary entries from data/vocabulary.json (or returns [] if missing/invalid)."""
    return _load_json_records(path if path is not None else VOCABULARY_JSON)


def load_components(path: str | Path | None = None) -> list[dict[str, Any]]:
    """Loads unlearned building blocks from data/components.json (or returns [] if missing/invalid)."""
    return _load_json_records(path if path is not None else COMPONENTS_JSON)


def load_dictionary(dict_path: str | Path | None = None) -> dict[str, dict[str, Any]]:
    """Loads MakeMeAHanzi reference entries from data/static/dictionary.jsonl keyed by character."""
    target = Path(dict_path if dict_path is not None else DICTIONARY_JSONL)
    if not target.is_file():
        return {}
    char_map: dict[str, dict[str, Any]] = {}
    for line in target.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        try:
            entry = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        char = entry.get("character") if isinstance(entry, dict) else None
        if isinstance(char, str) and char:
            char_map[char] = entry
    return char_map


def count_anki_cards(path: str | Path | None = None) -> int:
    """Returns non-empty card row count exported in data/anki.tsv."""
    anki_path = Path(path if path is not None else ANKI_TSV)
    if not anki_path.is_file():
        return 0
    return sum(1 for line in anki_path.read_text(encoding="utf-8").splitlines() if line.strip())


def discover_crop_files(directory: str | Path, *, recursive: bool = False) -> list[Path]:
    """Returns sorted crop JPEG files excluding temporary page_/test_ artifacts."""
    root = Path(directory)
    if not root.is_dir():
        return []
    candidates = root.rglob("*") if recursive else root.iterdir()
    return sorted(
        p
        for p in candidates
        if p.is_file() and p.suffix.lower() == ".jpg" and not p.name.startswith(("page_", "test_"))
    )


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


_FALLBACK_REF_SORT_KEY: tuple[tuple[tuple[int, int, str], ...], str, int] = (((0, 0, ""),), "", 0)
_BOOK_DIR_RE = re.compile(BOOK_ID_PATTERN)
_CH_DIR_RE = re.compile(r"^ch-(\d+)$")
_SCAN_PDF_RE = re.compile(r"^ch-(\d+)\.pdf$")
_NON_BOOK_DIRS = frozenset({"book-scans", "class-notes", "crops", "quizes"})


def chapter_ref_sort_key(
    ref: ChapterRef | None,
) -> tuple[int, tuple[tuple[tuple[int, int, str], ...], str, int]]:
    """Total-order sort key placing validated ChapterRefs before None entries."""
    return (0, ref.sort_key) if ref is not None else (1, _FALLBACK_REF_SORT_KEY)


def infer_known_book(chapter: int) -> str | None:
    """Returns canonical NTNU book ('1-1' for Ch 1..5, '1-2' for Ch 6..10), else None."""
    for book_id, ch_range in BOOK_CHAPTER_RANGES.items():
        if chapter in ch_range:
            return book_id
    return None


def entry_chapter_ref(entry: dict[str, Any]) -> ChapterRef | None:
    """Extracts a validated ChapterRef from a dict (inferring known book 1-1/1-2 only if omitted)."""
    raw_ch = entry.get("chapter")
    if not isinstance(raw_ch, int) or isinstance(raw_ch, bool) or raw_ch < 1:
        return None
    raw_book = entry.get("book")
    if isinstance(raw_book, str) and raw_book.strip():
        return ChapterRef(book=raw_book.strip(), chapter=raw_ch)
    inferred = infer_known_book(raw_ch)
    return ChapterRef(book=inferred, chapter=raw_ch) if inferred is not None else None


def parse_chapter_ref_from_path(path: str | Path) -> ChapterRef | None:
    """Parses ChapterRef from .../<book>/ch-<n>/... or .../<book>/ch-<n>.pdf paths."""
    parts = list(Path(path).parts)
    for idx in range(1, len(parts)):
        part = parts[idx]
        m_ch = _CH_DIR_RE.match(part) or (idx == len(parts) - 1 and _SCAN_PDF_RE.match(part))
        if not m_ch:
            continue
        book_candidate = parts[idx - 1]
        if book_candidate not in _NON_BOOK_DIRS and _BOOK_DIR_RE.fullmatch(book_candidate):
            try:
                return ChapterRef(book=book_candidate, chapter=int(m_ch.group(1)))
            except ValueError:
                continue
    return None


def _scan_book_dir_refs(base_dir: str, pattern: re.Pattern[str], *, expect_dir: bool) -> set[ChapterRef]:
    """Discovers ChapterRefs under <base_dir>/<book>/<matching child>."""
    root = Path(base_dir)
    if not root.exists():
        return set()
    refs: set[ChapterRef] = set()
    for book_dir in root.iterdir():
        if not book_dir.is_dir() or not _BOOK_DIR_RE.fullmatch(book_dir.name):
            continue
        for child in book_dir.iterdir():
            is_expected = child.is_dir() if expect_dir else child.is_file()
            match = pattern.match(child.name) if is_expected else None
            if match:
                refs.add(ChapterRef(book=book_dir.name, chapter=int(match.group(1))))
    return refs


def _scan_vocab_file_refs(vocab_path: str) -> set[ChapterRef]:
    """Extracts unique ChapterRefs present in data/vocabulary.json."""
    refs: set[ChapterRef] = set()
    for item in load_vocabulary(vocab_path):
        ref = entry_chapter_ref(item)
        if ref is not None:
            refs.add(ref)
    return refs


def _scan_crops_json_refs(crops_json_path: str) -> set[ChapterRef]:
    """Extracts unique ChapterRefs present in data/crops.json."""
    refs: set[ChapterRef] = set()
    for key in load_crops_manifest(crops_json_path):
        try:
            refs.add(ChapterRef.parse(key))
        except ValueError:
            continue
    return refs


def discover_chapter_refs(
    *,
    scans_dir: str | None = None,
    notes_dir: str | None = None,
    crops_dir: str | None = None,
    vocab_path: str | None = None,
    crops_json_path: str | None = None,
    paths: PipelinePaths | None = None,
) -> list[ChapterRef]:
    """Discovers sorted unique (book, chapter) references across media dirs, crops.json, and vocabulary.json."""
    explicit_sources = (
        (scans_dir, lambda p: _scan_book_dir_refs(p, _SCAN_PDF_RE, expect_dir=False)),
        (notes_dir, lambda p: _scan_book_dir_refs(p, _CH_DIR_RE, expect_dir=True)),
        (crops_dir, lambda p: _scan_book_dir_refs(p, _CH_DIR_RE, expect_dir=True)),
        (vocab_path, _scan_vocab_file_refs),
        (crops_json_path, _scan_crops_json_refs),
    )
    if any(arg is not None for arg, _ in explicit_sources):
        refs: set[ChapterRef] = set()
        for arg, scanner in explicit_sources:
            if arg is not None:
                refs |= scanner(arg)
        return sorted(refs)
    active = paths if paths is not None else PipelinePaths.default()
    default_refs = (
        _scan_book_dir_refs(str(active.book_scans_dir), _SCAN_PDF_RE, expect_dir=False)
        | _scan_book_dir_refs(str(active.class_notes_dir), _CH_DIR_RE, expect_dir=True)
        | _scan_book_dir_refs(str(active.crops_dir), _CH_DIR_RE, expect_dir=True)
        | _scan_vocab_file_refs(str(active.vocabulary_json))
        | _scan_crops_json_refs(str(active.crops_json))
    )
    return sorted(default_refs)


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
    inferred = infer_known_book(ch_num)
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
    crops_dir: str | None = None,
    vocab_path: str | None = None,
    crops_json_path: str | None = None,
    paths: PipelinePaths | None = None,
) -> ChapterRef:
    """Resolves a CLI --chapter/--book pair against discovered workspace references."""
    known = discover_chapter_refs(
        scans_dir=scans_dir,
        notes_dir=notes_dir,
        crops_dir=crops_dir,
        vocab_path=vocab_path,
        crops_json_path=crops_json_path,
        paths=paths,
    )
    return resolve_chapter_ref(chapter, book=book, known_refs=known)


def resolve_path_hint_chapter_ref(
    chapter: int | str | ChapterRef | None,
    book: str | None = None,
    *,
    hint_path: str | Path | None = None,
    known_refs: Iterable[ChapterRef] = (),
) -> ChapterRef:
    """Resolves a ChapterRef from explicit args and an optional <book>/ch-<n> path hint."""
    path_ref = parse_chapter_ref_from_path(hint_path) if hint_path is not None else None
    if chapter is None:
        if path_ref is None:
            msg = "Cannot infer '<book>:<chapter>' from path; pass --chapter/--book."
            raise ValueError(msg)
        if book is not None and path_ref.book != book:
            msg = f"Conflicting book arguments: '--book {book}' vs path '{path_ref.key}'."
            raise ValueError(msg)
        return path_ref

    parsed = _parse_int_or_ref(chapter, book)
    if isinstance(parsed, ChapterRef):
        if path_ref is not None and path_ref != parsed:
            msg = f"Target '{parsed.key}' conflicts with path '{path_ref.key}'."
            raise ValueError(msg)
        return parsed
    if path_ref is not None:
        if path_ref.chapter != parsed or (book is not None and path_ref.book != book):
            msg = f"Target ({book or '?'}, {parsed}) conflicts with path '{path_ref.key}'."
            raise ValueError(msg)
        return path_ref
    return resolve_chapter_ref(parsed, book=book, known_refs=known_refs)


def format_logical_jpg_path(ref: ChapterRef, char_key: str) -> str:
    """Returns a portable POSIX relative path for a chapter handwriting crop."""
    return f"crops/{ref.book}/ch-{ref.chapter}/{char_key}.jpg"


def resolve_book_scan_path(ref: ChapterRef, base_dir: str | None = None) -> Path:
    """Resolves textbook scan PDF path (<base_dir>/<book>/ch-<n>.pdf)."""
    root = Path(base_dir if base_dir is not None else BOOK_SCANS_DIR)
    return root / ref.book / f"ch-{ref.chapter}.pdf"


def resolve_class_notes_dir(ref: ChapterRef, base_dir: str | None = None) -> Path:
    """Resolves class-notes directory (<base_dir>/<book>/ch-<n>)."""
    root = Path(base_dir if base_dir is not None else CLASS_NOTES_DIR)
    return root / ref.book / f"ch-{ref.chapter}"


def resolve_crops_dir(ref: ChapterRef, base_dir: str | None = None) -> Path:
    """Resolves crops directory (<base_dir>/<book>/ch-<n>)."""
    root = Path(base_dir if base_dir is not None else CROPS_DIR)
    return root / ref.book / f"ch-{ref.chapter}"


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


def load_dictionary_stroke_counts(dict_path: str | None = None) -> dict[str, int]:
    """Loads character stroke counts from data/static/dictionary.jsonl with in-memory caching."""
    if dict_path is None and "default" in _STROKE_CACHE:
        return _STROKE_CACHE["default"]

    counts = {
        char: len(matches)
        for char, entry in load_dictionary(dict_path).items()
        if isinstance((matches := entry.get("matches")), list) and matches
    }
    if dict_path is None:
        _STROKE_CACHE["default"] = counts
    return counts


def _vocab_order_key(
    item: dict[str, Any],
) -> tuple[tuple[int, tuple[tuple[tuple[int, int, str], ...], str, int]], str, str, str]:
    """Deterministic total-order sort key: (ChapterRef, timestamp, pinyin, character)."""
    ref = entry_chapter_ref(item)
    return (
        chapter_ref_sort_key(ref),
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
) -> tuple[tuple[int, tuple[tuple[tuple[int, int, str], ...], str, int]], str, str, str]:
    """Merge ordering key prioritizing earliest (book, chapter), then timestamp, pinyin, english."""
    ref = entry_chapter_ref(item)
    return (
        chapter_ref_sort_key(ref),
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
    write_json(target_path, sorted_items)
    if auto_export_anki:
        anki_out = str(target_path.parent / "anki.tsv") if path else None
        export_anki_tsv(sorted_items, output_path=anki_out)


def load_crops_manifest(path: str | Path | None = None) -> dict[str, dict[str, Any]]:
    """Loads unified handwriting crop manifest from data/crops.json keyed by '<book>:<chapter>'."""
    data = read_json(path if path is not None else CROPS_JSON)
    if not isinstance(data, dict):
        return {}
    return {str(k): v for k, v in data.items() if isinstance(v, dict)}


def save_crops_manifest(manifest: dict[str, dict[str, Any]], path: str | Path | None = None) -> None:
    """Sorts chapters in data/crops.json by ChapterRef and writes canonical JSON."""
    target = Path(path if path is not None else CROPS_JSON)
    normalized = {ChapterRef.parse(k).key: v for k, v in manifest.items()}
    sorted_manifest = {k: normalized[k] for k in sorted(normalized, key=ChapterRef.parse)}
    write_json(target, sorted_manifest)


def save_components(
    comp_items: list[dict[str, Any]],
    path: str | None = None,
) -> None:
    """Deterministically sorts, validates, and saves unlearned building blocks to data/components.json."""
    target_path = Path(path or COMPONENTS_JSON)
    sorted_items = [_canonicalize_component_item(it) for it in sort_components(comp_items)]
    write_json(target_path, sorted_items)


_CJK_FONT_CANDIDATES: tuple[tuple[str, int | None, str | None], ...] = (
    ("/System/Library/Fonts/Supplemental/Songti.ttc", 1, "Songti_TC_Bold.ttf"),
    ("C:/Windows/Fonts/msjhbd.ttc", 0, "MSJhengHei_Bold.ttf"),
    ("C:/Windows/Fonts/mingliub.ttc", 0, "MingLiU_TC.ttf"),
    ("C:/Windows/Fonts/kaiu.ttf", None, None),
    ("/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc", 0, "NotoSerifCJK_Bold.ttf"),
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 0, "NotoSansCJK_Bold.ttf"),
)


def _extract_ttc_font(ttc_path: str, font_idx: int, out_name: str) -> str:
    """Extracts a single TTF face from a TrueType collection into the system temp directory."""
    from fontTools.ttLib import TTFont

    ttf_path = os.path.join(tempfile.gettempdir(), out_name)
    if not Path(ttf_path).exists():
        TTFont(ttc_path, fontNumber=font_idx).save(ttf_path)
    return ttf_path


def resolve_cjk_ttf() -> str:
    """Resolves a Traditional Chinese TrueType font across macOS, Windows, and Linux."""
    env_font = os.environ.get("MANDARIN_CJK_FONT")
    if env_font and Path(env_font).exists():
        return env_font

    for path, font_idx, out_name in _CJK_FONT_CANDIDATES:
        if Path(path).exists():
            if font_idx is None or out_name is None:
                return path
            return _extract_ttc_font(path, font_idx, out_name)

    from matplotlib import font_manager

    return str(
        font_manager.findfont(
            font_manager.FontProperties(
                family=["Songti TC", "PMingLiU", "Microsoft JhengHei", "Noto Serif CJK TC", "sans-serif"]
            )
        )
    )
