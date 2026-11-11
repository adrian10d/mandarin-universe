#!/usr/bin/env python3
"""
extract_book_vocab.py
Utilities to parse textbook vocabulary scans/tables, format standard metadata
including MOE Stroke Order URLs, and verify Pinyin tones against the scanned Zhuyin column.
"""

import os
import re
import sys
import json
import urllib.parse
import argparse
from typing import List, Tuple, Dict, Any, Optional

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "scripts")))
from shared import (  # noqa: E402
    TONE_MAP,
    ZHUYIN_TONES,
    remove_accents,
    split_pinyin_syllables,
)

MOE_BASE_URL = "https://stroke-order.learningweb.moe.edu.tw/searchW.jsp?ID2=1&WORD="


def split_zhuyin(zhuyin_str: str, char_count: Optional[int] = None) -> List[str]:
    """Splits a Zhuyin string into individual syllable blocks."""
    if not zhuyin_str:
        return []
    tokens = [t.strip() for t in zhuyin_str.strip().split() if t.strip()]
    if char_count and len(tokens) == char_count:
        return tokens
    pattern = r"([˙]?[ㄅ-ㄩ]+[ˊˇˋ]?)"
    matches = re.findall(pattern, zhuyin_str.replace(" ", ""))
    if matches:
        return matches
    return tokens


def detect_zhuyin_tone(z_block: str) -> int:
    """Detects tone number (1-5) from a Zhuyin syllable block."""
    for c in z_block:
        if c in ZHUYIN_TONES:
            return ZHUYIN_TONES[c]
    return 1  # Standard Zhuyin: 1st tone has no diacritic mark


def apply_tone_to_syl(syl_str: str, target_tone: int) -> str:
    """Applies a target tone (1-4) to an unaccented or wrongly accented syllable."""
    if target_tone == 5 or target_tone < 1 or target_tone > 4:
        return remove_accents(syl_str)
    clean_syl = remove_accents(syl_str).lower()
    
    # Rule 1: 'a' or 'e' always takes the tone mark
    for v in ("a", "e"):
        if v in clean_syl:
            idx = clean_syl.index(v)
            return syl_str[:idx] + TONE_MAP[v][target_tone] + syl_str[idx + 1:]
            
    # Rule 2: In 'ou', 'o' takes the mark
    if "ou" in clean_syl:
        idx = clean_syl.index("o")
        return syl_str[:idx] + TONE_MAP["o"][target_tone] + syl_str[idx + 1:]
        
    # Rule 3: Otherwise the last vowel takes the mark (e.g. ui -> uì, iu -> iù)
    vowels = [i for i, c in enumerate(clean_syl) if c in TONE_MAP]
    if vowels:
        last_v_idx = vowels[-1]
        v_char = clean_syl[last_v_idx]
        return syl_str[:last_v_idx] + TONE_MAP[v_char][target_tone] + syl_str[last_v_idx + 1:]
    return syl_str


def cross_check_pinyin_with_zhuyin(
    pinyin_str: str,
    zhuyin_str: str,
    char_count: Optional[int] = None
) -> Tuple[bool, str, List[str]]:
    """
    Cross-checks Pinyin tones against the scanned Zhuyin column per syllable.
    Instead of deducing full phonetics, it verifies tone agreement and corrects
    dropped vowel accents (such as 'dànshi' -> 'dànshì' where Zhuyin is 'ㄉㄢˋ ㄕˋ').
    
    Returns:
        (is_valid, corrected_pinyin_str, warnings_list)
    """
    if not zhuyin_str or not pinyin_str:
        return True, pinyin_str, []

    py_syls = split_pinyin_syllables(pinyin_str)
    zh_blocks = split_zhuyin(zhuyin_str, char_count=char_count or len(py_syls))

    if len(py_syls) != len(zh_blocks):
        msg = f"Syllable count mismatch: Pinyin has {len(py_syls)} ('{pinyin_str}'), Zhuyin has {len(zh_blocks)} ('{zhuyin_str}')"
        return False, pinyin_str, [msg]

    corrected_syls = []
    warnings = []
    is_valid = True

    for idx, ((syl, py_tone), zh_b) in enumerate(zip(py_syls, zh_blocks)):
        zh_tone = detect_zhuyin_tone(zh_b)
        
        if py_tone == zh_tone:
            corrected_syls.append(syl)
        elif py_tone == 5 and zh_tone in (1, 2, 3, 4):
            # OCR dropped the vowel accent in Pinyin (classic i vs. ì error)
            corrected = apply_tone_to_syl(syl, zh_tone)
            warnings.append(
                f"Syllable {idx+1} ('{syl}'): Pinyin had unaccented Tone 5, but Zhuyin '{zh_b}' specifies Tone {zh_tone}. "
                f"Auto-corrected '{syl}' -> '{corrected}'."
            )
            corrected_syls.append(corrected)
        elif py_tone in (1, 2, 3, 4) and zh_tone == 5:
            warnings.append(
                f"Syllable {idx+1} ('{syl}'): Pinyin has Tone {py_tone}, but Zhuyin specifies Tone 5 (neutral)."
            )
            corrected_syls.append(syl)
        else:
            # Active tone mismatch (e.g., Tone 2 vs Tone 3)
            is_valid = False
            warnings.append(
                f"Syllable {idx+1} conflict: Pinyin has Tone {py_tone} ('{syl}'), but Zhuyin '{zh_b}' has Tone {zh_tone}."
            )
            corrected_syls.append(syl)

    # Reconstruct Pinyin preserving original whitespace/apostrophes if possible
    # Simple join if original had spaces
    if " " in pinyin_str:
        out_pinyin = " ".join(corrected_syls)
    else:
        out_pinyin = "".join(corrected_syls)

    return is_valid, out_pinyin, warnings


def build_stroke_url(character: str) -> str:
    encoded = urllib.parse.quote(character)
    return f"{MOE_BASE_URL}{encoded}"


def format_vocab_item(
    chapter: int,
    category: str,
    char_id: str,
    character: str,
    pinyin: str,
    english: str,
    part_of_speech: str = "N",
    timestamp: str = "",
    components: Optional[List[str]] = None,
    zhuyin: str = ""
) -> Dict[str, Any]:
    verified_pinyin = pinyin
    if zhuyin:
        valid, corrected_pinyin, warnings = cross_check_pinyin_with_zhuyin(
            pinyin, zhuyin, char_count=len(character)
        )
        if warnings:
            for w in warnings:
                print(f"[Zhuyin Cross-Check] {character}: {w}")
        verified_pinyin = corrected_pinyin

    return {
        "chapter": chapter,
        "category": category if category else "Vocabulary",
        "id": char_id,
        "character": character,
        "pinyin": verified_pinyin,
        "english": english,
        "part_of_speech": part_of_speech,
        "timestamp": timestamp,
        "stroke_url": build_stroke_url(character),
        "components": components if components is not None else []
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Format textbook vocabulary entry with Zhuyin tone cross-check")
    parser.add_argument("--char", required=True, help="Character / word")
    parser.add_argument("--pinyin", required=True, help="Pinyin from scan")
    parser.add_argument("--zhuyin", default="", help="Scanned Zhuyin column to verify tones (e.g. 'ㄉㄢˋ ㄕˋ')")
    parser.add_argument("--english", required=True, help="English definition")
    parser.add_argument("--chapter", type=int, required=True, help="Chapter number")
    parser.add_argument("--pos", default="N", help="Part of Speech (N, V, Vs, etc.)")
    parser.add_argument("--timestamp", default="", help="Date learned (YYYY-MM-DD)")
    parser.add_argument("--category", default="Vocabulary", help="Category (Vocabulary, Proper Noun, Phrases)")
    parser.add_argument("--id", default="", help="ID string (e.g. ch8_014)")
    parser.add_argument("--components", default="", help="Comma-separated 1-level building block components (e.g. '咖,啡')")

    args = parser.parse_args()
    comp_list = [c.strip() for c in args.components.split(",") if c.strip()] if args.components else []
    item = format_vocab_item(
        chapter=args.chapter,
        category=args.category,
        char_id=args.id,
        character=args.char,
        pinyin=args.pinyin,
        english=args.english,
        part_of_speech=args.pos,
        timestamp=args.timestamp,
        components=comp_list,
        zhuyin=args.zhuyin
    )
    print(json.dumps(item, ensure_ascii=False, indent=2))
