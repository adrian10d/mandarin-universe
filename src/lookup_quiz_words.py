"""Deterministically looks up chapter vocabulary, stroke counts, and etymology hints for quiz-prep."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from src.shared import (
    COMPONENTS_JSON,
    DICTIONARY_JSONL,
    SYLLABUS_CATEGORIES,
    VOCABULARY_JSON,
    clean_character_name,
    format_logical_jpg_path,
    resolve_media_path,
)
from src.shared import (
    split_pinyin_syllables as _split_pinyin_tuples,
)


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


def _print_chapter_words(master: list[dict[str, Any]], chapter: int) -> None:
    """Prints all syllabus vocabulary words for a target chapter."""
    ch_words = [e for e in master if e.get("chapter") == chapter and e.get("category") in SYLLABUS_CATEGORIES]
    print(f"=== Chapter {chapter} Syllabus Vocabulary ({len(ch_words)} items) ===")
    for idx, entry in enumerate(ch_words, 1):
        print(f"{idx:2d}. {entry['character']} ({entry.get('pinyin', '')}) — {entry.get('english', '')}")


def _print_known_words(known_entries: list[dict[str, Any]], known_ceiling: int) -> None:
    """Prints all known syllabus vocabulary up to known_ceiling grouped by chapter."""
    print(f"=== Known Syllabus Vocabulary up to Chapter {known_ceiling} ({len(known_entries)} items) ===")
    by_ch: dict[int, list[dict[str, Any]]] = {}
    for entry in known_entries:
        by_ch.setdefault(int(entry["chapter"]), []).append(entry)
    for ch_num in sorted(by_ch):
        print(f"\n--- Chapter {ch_num} ({len(by_ch[ch_num])} words) ---")
        for idx, entry in enumerate(by_ch[ch_num], 1):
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
        known_chars_summary[ch] = f"{kw.get('english', '')} (Ch {kw.get('chapter')})"
        return {
            "known": True,
            "known_status": "word",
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
        known_chars_summary[ch] = (
            f"seen in {first_comp.get('character')} ({first_comp.get('english', '')}, Ch {first_comp.get('chapter')})"
        )
        return {
            "known": True,
            "known_status": "in_compound",
            "known_word": first_comp.get("character"),
            "known_chapter": first_comp.get("chapter"),
            "known_gloss": first_comp.get("english", ""),
            "known_pinyin": first_comp.get("pinyin", ""),
        }
    return {"known": False, "known_status": "unseen"}


def _resolve_crop_paths(word: str, entry: dict[str, Any], chapter: int) -> tuple[str, bool]:
    """Resolves the logical relative jpg path and checks whether the crop exists on disk."""
    ch_num = int(entry.get("chapter") or chapter)
    rel_jpg = str(entry.get("jpg_path") or format_logical_jpg_path(ch_num, word))
    abs_jpg = resolve_media_path(rel_jpg)
    if not Path(abs_jpg).exists():
        alt_rel = format_logical_jpg_path(chapter, word)
        alt_abs = resolve_media_path(alt_rel)
        if Path(alt_abs).exists():
            return alt_rel, True
    return rel_jpg, Path(abs_jpg).exists()


def _build_quiz_row(
    word: str,
    chapter: int,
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
    ch_num = int(entry.get("chapter") or chapter)
    rel_jpg, crop_exists = _resolve_crop_paths(word, entry, chapter)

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
        "chapter": ch_num,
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


def _build_vocab_lookup_maps(
    master: list[dict[str, Any]],
    chapter: int,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Builds (by_char_ch, by_char_any) lookup dictionaries from master vocabulary."""
    by_char_ch: dict[str, dict[str, Any]] = {}
    by_char_any: dict[str, dict[str, Any]] = {}
    for entry in master:
        c_raw = str(entry.get("character") or "")
        c_clean = clean_character_name(c_raw)
        if entry.get("chapter") == chapter:
            by_char_ch[c_raw] = entry
            by_char_ch[c_clean] = entry
        if entry.get("category") in SYLLABUS_CATEGORIES or c_clean not in by_char_any:
            by_char_any[c_raw] = entry
            by_char_any[c_clean] = entry
    return by_char_ch, by_char_any


def lookup_words(
    chapter: int,
    words: list[str],
    known_up_to: int | None = None,
) -> dict[str, Any]:
    """Looks up target quiz words and returns the structured quiz_spec dictionary."""
    master = load_master_list()
    comp_map = load_components()
    known_ceiling = known_up_to if known_up_to is not None else chapter
    known_syllabus_entries = [
        e
        for e in master
        if e.get("category") in SYLLABUS_CATEGORIES
        and isinstance(e.get("chapter"), int)
        and int(e["chapter"]) <= known_ceiling
    ]
    known_word_map: dict[str, dict[str, Any]] = {}
    for entry in known_syllabus_entries:
        c_raw = str(entry.get("character") or "")
        if c_raw and (c_raw not in known_word_map or int(entry["chapter"]) < int(known_word_map[c_raw]["chapter"])):
            known_word_map[c_raw] = entry

    char_dict = load_dictionary()
    by_char_ch, by_char_any = _build_vocab_lookup_maps(master, chapter)
    known_chars_summary: dict[str, str] = {}
    rows = [
        _build_quiz_row(
            w,
            chapter,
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
        "chapter": chapter,
        "count": len(rows),
        "known_vocab_context": {
            "target_chapter": chapter,
            "known_ceiling_chapter": known_ceiling,
            "total_known_words": len(known_syllabus_entries),
            "known_characters_in_quiz": known_chars_summary,
        },
        "rows": rows,
    }


def main() -> None:
    """CLI entry point for looking up quiz words or listing chapter/known vocabulary."""
    parser = argparse.ArgumentParser(description="Look up quiz vocabulary and character etymology/strokes.")
    parser.add_argument("--chapter", type=int, required=True, help="Target chapter number")
    parser.add_argument("--list-chapter", action="store_true", help="List all syllabus words for the chapter")
    parser.add_argument("--list-known", action="store_true", help="List all known syllabus vocabulary up to chapter")
    parser.add_argument("--known-up-to", type=int, default=None, help="Chapter ceiling for known vocabulary")
    parser.add_argument("--words", type=str, default="", help="Comma-separated list of target quiz words")
    parser.add_argument("--out-spec", type=str, default="", help="Optional path to write template quiz_spec.json")
    args = parser.parse_args()

    master = load_master_list()
    known_ceiling = args.known_up_to if args.known_up_to is not None else args.chapter
    if args.list_chapter:
        _print_chapter_words(master, args.chapter)
        return
    if args.list_known:
        known_entries = [
            e
            for e in master
            if e.get("category") in SYLLABUS_CATEGORIES
            and isinstance(e.get("chapter"), int)
            and int(e["chapter"]) <= known_ceiling
        ]
        _print_known_words(known_entries, known_ceiling)
        return

    target_words = [w.strip() for w in args.words.split(",") if w.strip()]
    if not target_words:
        print("Error: Provide --words 'word1,word2,...', --list-chapter, or --list-known", file=sys.stderr)
        sys.exit(1)

    result = lookup_words(args.chapter, target_words, known_up_to=known_ceiling)
    if args.out_spec:
        out_path = Path(args.out_spec)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Wrote {len(result['rows'])} items to {args.out_spec}")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
