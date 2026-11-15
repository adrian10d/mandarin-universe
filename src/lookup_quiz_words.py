"""Deterministically looks up chapter vocabulary, stroke counts, and etymology hints for quiz-prep."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

from src.shared import (
    COMPONENTS_JSON,
    DICTIONARY_JSONL,
    SYLLABUS_CATEGORIES,
    VOCABULARY_JSON,
    clean_character_name,
    entry_chapter_ref,
    format_logical_jpg_path,
    resolve_chapter_ref,
    resolve_media_path,
)
from src.shared import (
    split_pinyin_syllables as _split_pinyin_tuples,
)

if TYPE_CHECKING:
    from src.models import ChapterRef


def split_pinyin_syllables(pinyin_str: str) -> list[list[Any]]:
    """Returns Pinyin syllables as [[syllable_str, tone_int], ...] for JSON serialization."""
    return [[syl, tone] for syl, tone in _split_pinyin_tuples(pinyin_str)]


def load_dictionary() -> dict[str, dict[str, Any]]:
    """Loads character entries from data/static/dictionary.jsonl keyed by character."""
    char_map: dict[str, dict[str, Any]] = {}
    dict_path = Path(DICTIONARY_JSONL)
    if not dict_path.exists():
        return char_map
    for line in dict_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped:
            entry = json.loads(stripped)
            char_map[str(entry["character"])] = entry
    return char_map


def load_master_list() -> list[dict[str, Any]]:
    """Loads syllabus vocabulary entries from data/vocabulary.json."""
    return list(json.loads(Path(VOCABULARY_JSON).read_text(encoding="utf-8")))


def load_components() -> dict[str, dict[str, Any]]:
    """Loads unlearned building blocks from data/components.json keyed by character."""
    comp_path = Path(COMPONENTS_JSON)
    if not comp_path.exists():
        return {}
    comps = json.loads(comp_path.read_text(encoding="utf-8"))
    return {str(c["character"]): c for c in comps if "character" in c}


def _collect_master_refs(master: list[dict[str, Any]]) -> set[ChapterRef]:
    """Extracts unique ChapterRefs present in master vocabulary entries."""
    refs: set[ChapterRef] = set()
    for entry in master:
        ref = entry_chapter_ref(entry)
        if ref is not None:
            refs.add(ref)
    return refs


def _print_chapter_words(master: list[dict[str, Any]], target_ref: ChapterRef) -> None:
    """Prints all syllabus vocabulary words for a target (book, chapter)."""
    ch_words = [e for e in master if entry_chapter_ref(e) == target_ref and e.get("category") in SYLLABUS_CATEGORIES]
    print(f"=== Book {target_ref.book} Chapter {target_ref.chapter} Syllabus Vocabulary ({len(ch_words)} items) ===")
    for idx, entry in enumerate(ch_words, 1):
        print(f"{idx:2d}. {entry['character']} ({entry.get('pinyin', '')}) — {entry.get('english', '')}")


def _print_known_words(known_entries: list[dict[str, Any]], known_cutoff: ChapterRef) -> None:
    """Prints all known syllabus vocabulary up to known_cutoff grouped by (book, chapter)."""
    print(
        f"=== Known Syllabus Vocabulary up to Book {known_cutoff.book} Chapter {known_cutoff.chapter} "
        f"({len(known_entries)} items) ==="
    )
    by_ref: dict[ChapterRef, list[dict[str, Any]]] = {}
    for entry in known_entries:
        ref = entry_chapter_ref(entry)
        if ref is not None:
            by_ref.setdefault(ref, []).append(entry)
    for ref in sorted(by_ref):
        print(f"\n--- Book {ref.book} Chapter {ref.chapter} ({len(by_ref[ref])} words) ---")
        for idx, entry in enumerate(by_ref[ref], 1):
            print(f"  {idx:2d}. {entry['character']} ({entry.get('pinyin', '')}) — {entry.get('english', '')}")


def _resolve_char_known_meta(
    ch: str,
    known_word_map: dict[str, dict[str, Any]],
    comp_map: dict[str, dict[str, Any]],
    known_syllabus_entries: list[dict[str, Any]],
    known_chars_summary: dict[str, str],
) -> dict[str, Any]:
    """Resolves whether a single character is already known as a word, component, or in a compound."""
    if ch in known_word_map:
        kw = known_word_map[ch]
        kw_ref = entry_chapter_ref(kw)
        book_label = f"Book {kw_ref.book} " if kw_ref is not None else ""
        known_chars_summary[ch] = f"{kw.get('english', '')} ({book_label}Ch {kw.get('chapter')})"
        return {
            "known": True,
            "known_status": "word",
            "known_book": kw_ref.book if kw_ref is not None else kw.get("book"),
            "known_chapter": kw.get("chapter"),
            "known_gloss": kw.get("english", ""),
            "known_pinyin": kw.get("pinyin", ""),
        }
    if ch in comp_map:
        kc = comp_map[ch]
        known_chars_summary[ch] = f"{kc.get('english', '')} [component]"
        return {
            "known": True,
            "known_status": "component",
            "known_gloss": kc.get("english", ""),
            "known_pinyin": kc.get("pinyin", ""),
        }
    in_compounds = [e for e in known_syllabus_entries if ch in str(e.get("character", ""))]
    if in_compounds:
        first_comp = in_compounds[0]
        fc_ref = entry_chapter_ref(first_comp)
        book_label = f"Book {fc_ref.book} " if fc_ref is not None else ""
        known_chars_summary[ch] = (
            f"seen in {first_comp.get('character')} ({first_comp.get('english', '')}, "
            f"{book_label}Ch {first_comp.get('chapter')})"
        )
        return {
            "known": True,
            "known_status": "in_compound",
            "known_word": first_comp.get("character"),
            "known_book": fc_ref.book if fc_ref is not None else first_comp.get("book"),
            "known_chapter": first_comp.get("chapter"),
            "known_gloss": first_comp.get("english", ""),
            "known_pinyin": first_comp.get("pinyin", ""),
        }
    return {"known": False, "known_status": "unseen"}


def _resolve_crop_paths(word: str, entry: dict[str, Any], target_ref: ChapterRef) -> tuple[str, bool]:
    """Resolves the logical relative jpg path and checks whether the crop exists on disk."""
    entry_ref = entry_chapter_ref(entry) or target_ref
    rel_jpg = str(entry.get("jpg_path") or format_logical_jpg_path(entry_ref, word))
    abs_jpg = resolve_media_path(rel_jpg)
    if not Path(abs_jpg).exists():
        alt_rel = format_logical_jpg_path(target_ref, word)
        alt_abs = resolve_media_path(alt_rel)
        if Path(alt_abs).exists():
            return alt_rel, True
    return rel_jpg, Path(abs_jpg).exists()


def _build_quiz_row(
    word: str,
    target_ref: ChapterRef,
    entry: dict[str, Any],
    char_dict: dict[str, dict[str, Any]],
    known_word_map: dict[str, dict[str, Any]],
    comp_map: dict[str, dict[str, Any]],
    known_syllabus_entries: list[dict[str, Any]],
    known_chars_summary: dict[str, str],
) -> dict[str, Any]:
    """Builds a single quiz specification row with stroke counts and etymology breakdown."""
    pinyin_str = str(entry.get("pinyin") or "")
    english_str = str(entry.get("english") or "")
    row_ref = entry_chapter_ref(entry) or target_ref
    rel_jpg, crop_exists = _resolve_crop_paths(word, entry, target_ref)

    stroke_counts: list[int] = []
    etymology_breakdown: list[dict[str, Any]] = []
    for ch in word:
        d_info = char_dict.get(ch, {})
        strokes = len(d_info.get("matches") or [])
        stroke_counts.append(strokes)
        etym = d_info.get("etymology") or {}
        known_meta = _resolve_char_known_meta(
            ch,
            known_word_map,
            comp_map,
            known_syllabus_entries,
            known_chars_summary,
        )
        char_info: dict[str, Any] = {
            "char": ch,
            "strokes": strokes,
            "definition": d_info.get("definition", ""),
            "radical": d_info.get("radical", ""),
            "decomposition": d_info.get("decomposition", ""),
            "etymology_type": etym.get("type", ""),
            "etymology_hint": etym.get("hint", ""),
            "phonetic": etym.get("phonetic", ""),
            "semantic": etym.get("semantic", ""),
            **known_meta,
        }
        etymology_breakdown.append(char_info)

    return {
        "char": word,
        "book": row_ref.book,
        "chapter": row_ref.chapter,
        "pinyin_raw": pinyin_str,
        "pinyin": split_pinyin_syllables(pinyin_str),
        "eng": english_str,
        "crop_path": rel_jpg,
        "crop_exists": crop_exists,
        "stroke_counts": stroke_counts,
        "total_strokes": sum(stroke_counts),
        "etymology_breakdown": etymology_breakdown,
        "group": None,
        "hook": "",
    }


def _should_prefer_any_entry(
    existing: dict[str, Any] | None,
    candidate: dict[str, Any],
    target_ref: ChapterRef,
) -> bool:
    """Chooses the earliest syllabus match <= target_ref for by_char_any lookups."""
    if existing is None:
        return True
    cand_syl = candidate.get("category") in SYLLABUS_CATEGORIES
    exist_syl = existing.get("category") in SYLLABUS_CATEGORIES
    if not exist_syl and cand_syl:
        return True
    if exist_syl and not cand_syl:
        return False
    cand_ref = entry_chapter_ref(candidate)
    exist_ref = entry_chapter_ref(existing)
    if cand_ref is None or exist_ref is None:
        return False
    cand_eligible = cand_ref <= target_ref
    exist_eligible = exist_ref <= target_ref
    if cand_eligible != exist_eligible:
        return cand_eligible
    return cand_ref < exist_ref


def _build_vocab_lookup_maps(
    master: list[dict[str, Any]],
    target_ref: ChapterRef,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Builds (by_char_ch, by_char_any) lookup dictionaries from master vocabulary."""
    by_char_ch: dict[str, dict[str, Any]] = {}
    by_char_any: dict[str, dict[str, Any]] = {}
    for entry in master:
        c_raw = str(entry.get("character") or "")
        c_clean = clean_character_name(c_raw)
        if entry_chapter_ref(entry) == target_ref:
            by_char_ch[c_raw] = entry
            by_char_ch[c_clean] = entry
        if _should_prefer_any_entry(by_char_any.get(c_clean), entry, target_ref):
            by_char_any[c_raw] = entry
            by_char_any[c_clean] = entry
    return by_char_ch, by_char_any


def _collect_known_entries(
    master: list[dict[str, Any]],
    known_cutoff: ChapterRef,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Filters known syllabus entries <= known_cutoff and maps each char to its earliest occurrence."""
    known_syllabus_entries: list[dict[str, Any]] = []
    known_word_map: dict[str, dict[str, Any]] = {}
    for entry in master:
        if entry.get("category") not in SYLLABUS_CATEGORIES:
            continue
        ref = entry_chapter_ref(entry)
        if ref is None or ref > known_cutoff:
            continue
        known_syllabus_entries.append(entry)
        c_raw = str(entry.get("character") or "")
        if not c_raw:
            continue
        prev = known_word_map.get(c_raw)
        prev_ref = entry_chapter_ref(prev) if prev is not None else None
        if prev is None or prev_ref is None or ref < prev_ref:
            known_word_map[c_raw] = entry
    return known_syllabus_entries, known_word_map


def lookup_words(
    chapter: int | str | ChapterRef,
    words: list[str],
    known_up_to: int | str | ChapterRef | None = None,
    *,
    book: str | None = None,
) -> dict[str, Any]:
    """Looks up target quiz words and returns the structured quiz_spec dictionary."""
    master = load_master_list()
    master_refs = _collect_master_refs(master)
    target_ref = resolve_chapter_ref(chapter, book, known_refs=master_refs)
    known_cutoff = (
        resolve_chapter_ref(known_up_to, None, known_refs=master_refs) if known_up_to is not None else target_ref
    )
    comp_map = load_components()
    known_syllabus_entries, known_word_map = _collect_known_entries(master, known_cutoff)

    char_dict = load_dictionary()
    by_char_ch, by_char_any = _build_vocab_lookup_maps(master, target_ref)
    known_chars_summary: dict[str, str] = {}
    rows = [
        _build_quiz_row(
            w,
            target_ref,
            by_char_ch.get(w) or by_char_any.get(w) or {},
            char_dict,
            known_word_map,
            comp_map,
            known_syllabus_entries,
            known_chars_summary,
        )
        for w in words
    ]

    return {
        "book": target_ref.book,
        "chapter": target_ref.chapter,
        "count": len(rows),
        "known_vocab_context": {
            "target_book": target_ref.book,
            "target_chapter": target_ref.chapter,
            "known_ceiling_book": known_cutoff.book,
            "known_ceiling_chapter": known_cutoff.chapter,
            "total_known_words": len(known_syllabus_entries),
            "known_characters_in_quiz": known_chars_summary,
        },
        "rows": rows,
    }


def main() -> None:
    """CLI entry point for looking up quiz words or listing chapter/known vocabulary."""
    parser = argparse.ArgumentParser(description="Look up quiz vocabulary and character etymology/strokes.")
    parser.add_argument("--book", type=str, default=None, help="Book identifier (e.g. 1-2 or 2-1)")
    parser.add_argument("--chapter", type=str, required=True, help="Target chapter number or <book>:<ch>")
    parser.add_argument("--list-chapter", action="store_true", help="List all syllabus words for the chapter")
    parser.add_argument("--list-known", action="store_true", help="List all known syllabus vocabulary up to chapter")
    parser.add_argument(
        "--known-up-to",
        type=str,
        default=None,
        help="Chapter ceiling (number or <book>:<ch>) for known vocabulary",
    )
    parser.add_argument("--words", type=str, default="", help="Comma-separated list of target quiz words")
    parser.add_argument("--out-spec", type=str, default="", help="Optional path to write template quiz_spec.json")
    args = parser.parse_args()

    master = load_master_list()
    master_refs = _collect_master_refs(master)
    target_ref = resolve_chapter_ref(args.chapter, args.book, known_refs=master_refs)
    known_cutoff = (
        resolve_chapter_ref(args.known_up_to, None, known_refs=master_refs)
        if args.known_up_to is not None
        else target_ref
    )
    if args.list_chapter:
        _print_chapter_words(master, target_ref)
        return
    if args.list_known:
        known_entries, _ = _collect_known_entries(master, known_cutoff)
        _print_known_words(known_entries, known_cutoff)
        return

    target_words = [w.strip() for w in args.words.split(",") if w.strip()]
    if not target_words:
        print("Error: Provide --words 'word1,word2,...', --list-chapter, or --list-known", file=sys.stderr)
        sys.exit(1)

    result = lookup_words(target_ref, target_words, known_up_to=known_cutoff)
    if args.out_spec:
        out_path = Path(args.out_spec)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Wrote {len(result['rows'])} items to {args.out_spec}")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
