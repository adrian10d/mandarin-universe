"""Utilities to format textbook vocabulary entries, build MOE stroke URLs, and verify Zhuyin tones."""

from __future__ import annotations

import argparse
import json
import re
import urllib.parse
from typing import Any, cast

from src.models import VocabCategory, VocabEntry
from src.shared import (
    TONE_MAP,
    ZHUYIN_TONES,
    infer_legacy_book,
    remove_accents,
    resolve_cli_chapter_ref,
    split_pinyin_syllables,
)

MOE_BASE_URL = "https://stroke-order.learningweb.moe.edu.tw/searchW.jsp?ID2=1&WORD="
MIN_ACTIVE_TONE = 1
MAX_ACTIVE_TONE = 4
NEUTRAL_TONE = 5


def split_zhuyin(zhuyin_str: str, char_count: int | None = None) -> list[str]:
    """Splits a Zhuyin string into individual syllable blocks."""
    if not zhuyin_str:
        return []
    tokens = [tok.strip() for tok in zhuyin_str.strip().split() if tok.strip()]
    if char_count and len(tokens) == char_count:
        return tokens
    pattern = r"([˙]?[ㄅ-ㄩ]+[ˊˇˋ]?)"
    matches = re.findall(pattern, zhuyin_str.replace(" ", ""))
    return matches or tokens


def detect_zhuyin_tone(z_block: str) -> int:
    """Detects tone number (1-5) from a Zhuyin syllable block."""
    for ch in z_block:
        if ch in ZHUYIN_TONES:
            return ZHUYIN_TONES[ch]
    return 1


def apply_tone_to_syl(syl_str: str, target_tone: int) -> str:
    """Applies a target tone (1-4) to an unaccented or wrongly accented Pinyin syllable."""
    if target_tone < MIN_ACTIVE_TONE or target_tone > MAX_ACTIVE_TONE:
        return remove_accents(syl_str)
    clean_syl = remove_accents(syl_str).lower()

    for vowel in ("a", "e"):
        if vowel in clean_syl:
            idx = clean_syl.index(vowel)
            return f"{syl_str[:idx]}{TONE_MAP[vowel][target_tone]}{syl_str[idx + 1 :]}"

    if "ou" in clean_syl:
        idx = clean_syl.index("o")
        return f"{syl_str[:idx]}{TONE_MAP['o'][target_tone]}{syl_str[idx + 1 :]}"

    vowels = [idx for idx, ch in enumerate(clean_syl) if ch in TONE_MAP]
    if vowels:
        last_v_idx = vowels[-1]
        v_char = clean_syl[last_v_idx]
        return f"{syl_str[:last_v_idx]}{TONE_MAP[v_char][target_tone]}{syl_str[last_v_idx + 1 :]}"
    return syl_str


def _verify_single_syllable(
    idx: int,
    syl: str,
    py_tone: int,
    zh_block: str,
) -> tuple[bool, str, str | None]:
    """Verifies a single Pinyin syllable against its corresponding Zhuyin block."""
    zh_tone = detect_zhuyin_tone(zh_block)
    if py_tone == zh_tone:
        return True, syl, None
    if py_tone == NEUTRAL_TONE and MIN_ACTIVE_TONE <= zh_tone <= MAX_ACTIVE_TONE:
        corrected = apply_tone_to_syl(syl, zh_tone)
        warning = (
            f"Syllable {idx + 1} ('{syl}'): Pinyin had unaccented Tone 5, "
            f"but Zhuyin '{zh_block}' specifies Tone {zh_tone}. "
            f"Auto-corrected '{syl}' -> '{corrected}'."
        )
        return True, corrected, warning
    if MIN_ACTIVE_TONE <= py_tone <= MAX_ACTIVE_TONE and zh_tone == NEUTRAL_TONE:
        warning = f"Syllable {idx + 1} ('{syl}'): Pinyin has Tone {py_tone}, but Zhuyin specifies Tone 5 (neutral)."
        return True, syl, warning
    warning = (
        f"Syllable {idx + 1} conflict: Pinyin has Tone {py_tone} ('{syl}'), but Zhuyin '{zh_block}' has Tone {zh_tone}."
    )
    return False, syl, warning


def cross_check_pinyin_with_zhuyin(
    pinyin_str: str,
    zhuyin_str: str,
    char_count: int | None = None,
) -> tuple[bool, str, list[str]]:
    """Cross-checks Pinyin tones against the scanned Zhuyin column per syllable."""
    if not zhuyin_str or not pinyin_str:
        return True, pinyin_str, []

    py_syls = split_pinyin_syllables(pinyin_str)
    zh_blocks = split_zhuyin(zhuyin_str, char_count=char_count or len(py_syls))
    if len(py_syls) != len(zh_blocks):
        msg = (
            f"Syllable count mismatch: Pinyin has {len(py_syls)} ('{pinyin_str}'), "
            f"Zhuyin has {len(zh_blocks)} ('{zhuyin_str}')"
        )
        return False, pinyin_str, [msg]

    corrected_syls: list[str] = []
    warnings: list[str] = []
    is_valid = True

    for idx, ((syl, py_tone), zh_b) in enumerate(zip(py_syls, zh_blocks, strict=True)):
        ok, fixed_syl, warn_msg = _verify_single_syllable(idx, syl, py_tone, zh_b)
        if not ok:
            is_valid = False
        if warn_msg:
            warnings.append(warn_msg)
        corrected_syls.append(fixed_syl)

    joiner = " " if " " in pinyin_str else ""
    return is_valid, joiner.join(corrected_syls), warnings


def build_stroke_url(character: str) -> str:
    """Returns the official Taiwan MOE stroke order lookup URL for a character or word."""
    encoded = urllib.parse.quote(character)
    return f"{MOE_BASE_URL}{encoded}"


def format_vocab_item(
    chapter: int,
    category: str,
    character: str,
    pinyin: str,
    english: str,
    part_of_speech: str = "N",
    timestamp: str = "",
    jpg_path: str = "",
    components: list[str] | None = None,
    zhuyin: str = "",
    book: str | None = None,
) -> dict[str, Any]:
    """Formats and validates a canonical 11-field syllabus vocabulary entry."""
    verified_pinyin = pinyin
    if zhuyin:
        _, corrected_pinyin, warnings = cross_check_pinyin_with_zhuyin(
            pinyin,
            zhuyin,
            char_count=len(character),
        )
        for warning in warnings:
            print(f"[Zhuyin Cross-Check] {character}: {warning}")
        verified_pinyin = corrected_pinyin

    resolved_book = book if book is not None else infer_legacy_book(chapter)
    if resolved_book is None:
        msg = f"Explicit book is required for non-legacy chapter {chapter}."
        raise ValueError(msg)

    cat_val = cast("VocabCategory", category if category in ("Vocabulary", "Proper Noun", "Phrases") else "Vocabulary")
    entry = VocabEntry(
        character=character,
        pinyin=verified_pinyin,
        english=english,
        book=resolved_book,
        chapter=chapter,
        category=cat_val,
        part_of_speech=part_of_speech,
        stroke_url=build_stroke_url(character),
        timestamp=timestamp,
        jpg_path=jpg_path,
        components=components if components is not None else [],
    )
    return entry.model_dump()


def main() -> None:
    """CLI entry point for formatting a textbook vocabulary entry with Zhuyin tone check."""
    parser = argparse.ArgumentParser(description="Format textbook vocabulary entry with Zhuyin tone cross-check")
    parser.add_argument("--id", default="", help="Deprecated legacy item ID (ignored)")
    parser.add_argument("--char", required=True, help="Character / word")
    parser.add_argument("--pinyin", required=True, help="Pinyin from scan")
    parser.add_argument("--zhuyin", default="", help="Scanned Zhuyin column to verify tones (e.g. 'ㄉㄢˋ ㄕˋ')")
    parser.add_argument("--english", required=True, help="English definition")
    parser.add_argument("--book", default=None, help="Book ID (e.g. '1-2', '2-1'); required when chapter is ambiguous")
    parser.add_argument("--chapter", required=True, help="Chapter number or composite '<book>:<chapter>'")
    parser.add_argument("--pos", default="N", help="Part of Speech (N, V, Vs, etc.)")
    parser.add_argument("--timestamp", default="", help="Date learned (YYYY-MM-DD)")
    parser.add_argument("--category", default="Vocabulary", help="Category (Vocabulary, Proper Noun, Phrases)")
    parser.add_argument("--components", default="", help="Comma-separated 1-level building block components")

    args = parser.parse_args()
    try:
        ref = resolve_cli_chapter_ref(args.chapter, book=args.book)
    except ValueError as exc:
        parser.error(str(exc))
    comp_list = [c.strip() for c in args.components.split(",") if c.strip()] if args.components else []
    item = format_vocab_item(
        chapter=ref.chapter,
        category=args.category,
        character=args.char,
        pinyin=args.pinyin,
        english=args.english,
        part_of_speech=args.pos,
        timestamp=args.timestamp,
        components=comp_list,
        zhuyin=args.zhuyin,
        book=ref.book,
    )
    print(json.dumps(item, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
