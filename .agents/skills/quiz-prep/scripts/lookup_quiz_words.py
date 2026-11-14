#!/usr/bin/env python3
"""
lookup_quiz_words.py
Deterministically looks up chapter vocabulary in data/vocabulary.json and character
stroke counts / etymology hints in data/static/dictionary.jsonl for the quiz-prep skill (Track F).

Usage:
  1. List all syllabus words for a chapter (to aid whiteboard photo OCR):
     python3 .agents/skills/quiz-prep/scripts/lookup_quiz_words.py --chapter 7 --list-chapter

  2. List all known syllabus vocabulary up to chapter N:
     python3 .agents/skills/quiz-prep/scripts/lookup_quiz_words.py --chapter 7 --list-known

  3. Look up specific quiz words and emit a template spec JSON (with known-vocab context):
     python3 .agents/skills/quiz-prep/scripts/lookup_quiz_words.py \
       --chapter 7 \
       --words "每,剛,等一下,有事,有意思,寫,書法,結束,開始,比賽" \
       --out-spec scratch/quiz_spec.json
"""

import os
import sys
import json
import argparse

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "scripts")))
from shared import (  # noqa: E402
    VOCABULARY_JSON as MASTER_LIST_PATH,
    COMPONENTS_JSON,
    DICTIONARY_JSONL as DICTIONARY_PATH,
    SYLLABUS_CATEGORIES,
    clean_character_name as clean_char_key,
    split_pinyin_syllables as _split_pinyin_tuples,
    format_logical_jpg_path,
    resolve_media_path,
)

def split_pinyin_syllables(pinyin_str):
    return [[syl, tone] for syl, tone in _split_pinyin_tuples(pinyin_str)]

def load_dictionary():
    char_map = {}
    if not os.path.exists(DICTIONARY_PATH):
        return char_map
    with open(DICTIONARY_PATH, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            d = json.loads(line)
            char_map[d["character"]] = d
    return char_map

def load_master_list():
    with open(MASTER_LIST_PATH, "r", encoding="utf-8") as f:
        return json.load(f)

def load_components():
    if not os.path.exists(COMPONENTS_JSON):
        return {}
    with open(COMPONENTS_JSON, "r", encoding="utf-8") as f:
        comps = json.load(f)
        return {c["character"]: c for c in comps if "character" in c}

def main():
    parser = argparse.ArgumentParser(description="Look up quiz vocabulary and character etymology/strokes.")
    parser.add_argument("--chapter", type=int, required=True, help="Target chapter number")
    parser.add_argument("--list-chapter", action="store_true", help="List all syllabus words for the chapter")
    parser.add_argument("--list-known", action="store_true", help="List all known syllabus vocabulary up to current chapter")
    parser.add_argument("--known-up-to", type=int, default=None, help="Chapter ceiling for known vocabulary (defaults to --chapter)")
    parser.add_argument("--words", type=str, default="", help="Comma-separated list of target quiz words")
    parser.add_argument("--out-spec", type=str, default="", help="Optional path to write template quiz_spec.json")
    args = parser.parse_args()

    master = load_master_list()
    comp_map = load_components()
    known_ceiling = args.known_up_to if args.known_up_to is not None else args.chapter

    # Build known vocabulary indices
    known_syllabus_entries = [
        e for e in master
        if e.get("category") in SYLLABUS_CATEGORIES
        and e.get("chapter") is not None
        and e["chapter"] <= known_ceiling
    ]
    known_word_map = {}
    for e in known_syllabus_entries:
        c_raw = e.get("character", "")
        if c_raw and (c_raw not in known_word_map or e["chapter"] < known_word_map[c_raw]["chapter"]):
            known_word_map[c_raw] = e

    if args.list_chapter:
        ch_words = [
            e for e in master
            if e.get("chapter") == args.chapter and e.get("category") in SYLLABUS_CATEGORIES
        ]
        print(f"=== Chapter {args.chapter} Syllabus Vocabulary ({len(ch_words)} items) ===")
        for idx, e in enumerate(ch_words, 1):
            print(f"{idx:2d}. {e['character']} ({e.get('pinyin', '')}) — {e.get('english', '')}")
        return

    if args.list_known:
        print(f"=== Known Syllabus Vocabulary up to Chapter {known_ceiling} ({len(known_syllabus_entries)} items) ===")
        by_ch = {}
        for e in known_syllabus_entries:
            by_ch.setdefault(e["chapter"], []).append(e)
        for ch_num in sorted(by_ch.keys()):
            print(f"\n--- Chapter {ch_num} ({len(by_ch[ch_num])} words) ---")
            for idx, e in enumerate(by_ch[ch_num], 1):
                print(f"  {idx:2d}. {e['character']} ({e.get('pinyin', '')}) — {e.get('english', '')}")
        return

    if not args.words.strip():
        print("Error: Provide --words 'word1,word2,...', --list-chapter, or --list-known", file=sys.stderr)
        sys.exit(1)

    char_dict = load_dictionary()
    target_words = [w.strip() for w in args.words.split(",") if w.strip()]

    # Build lookup index from master_list.json
    by_char_ch = {}
    by_char_any = {}
    for e in master:
        c_raw = e.get("character", "")
        c_clean = clean_char_key(c_raw)
        if e.get("chapter") == args.chapter:
            by_char_ch[c_raw] = e
            by_char_ch[c_clean] = e
        if e.get("category") in SYLLABUS_CATEGORIES or c_clean not in by_char_any:
            by_char_any[c_raw] = e
            by_char_any[c_clean] = e

    items_out = []
    known_chars_summary = {}

    for w in target_words:
        entry = by_char_ch.get(w) or by_char_any.get(w) or {}
        pinyin_str = entry.get("pinyin", "")
        english_str = entry.get("english", "")
        ch_num = entry.get("chapter") or args.chapter

        # Resolve handwriting crop path (portable logical path + media root resolution)
        rel_jpg = entry.get("jpg_path") or format_logical_jpg_path(ch_num, w)
        abs_jpg = resolve_media_path(rel_jpg)
        if not os.path.exists(abs_jpg):
            alt_rel = format_logical_jpg_path(args.chapter, w)
            alt_abs = resolve_media_path(alt_rel)
            if os.path.exists(alt_abs):
                rel_jpg = alt_rel
                abs_jpg = alt_abs

        stroke_counts = []
        etymology_breakdown = []
        for ch in w:
            d_info = char_dict.get(ch, {})
            strokes = len(d_info.get("matches", []))
            stroke_counts.append(strokes)
            etym = d_info.get("etymology", {})

            # Known vocab check for this single character
            known_meta = {"known": False, "known_status": "unseen"}
            if ch in known_word_map:
                kw = known_word_map[ch]
                known_meta = {
                    "known": True,
                    "known_status": "word",
                    "known_chapter": kw.get("chapter"),
                    "known_gloss": kw.get("english", ""),
                    "known_pinyin": kw.get("pinyin", ""),
                }
                known_chars_summary[ch] = f"{kw.get('english', '')} (Ch {kw.get('chapter')})"
            elif ch in comp_map:
                kc = comp_map[ch]
                known_meta = {
                    "known": True,
                    "known_status": "component",
                    "known_gloss": kc.get("english", ""),
                    "known_pinyin": kc.get("pinyin", ""),
                }
                known_chars_summary[ch] = f"{kc.get('english', '')} [component]"
            else:
                # Check if character appeared inside any known compound word
                in_compounds = [
                    e for e in known_syllabus_entries
                    if ch in e.get("character", "")
                ]
                if in_compounds:
                    first_comp = in_compounds[0]
                    known_meta = {
                        "known": True,
                        "known_status": "in_compound",
                        "known_word": first_comp.get("character"),
                        "known_chapter": first_comp.get("chapter"),
                        "known_gloss": first_comp.get("english", ""),
                        "known_pinyin": first_comp.get("pinyin", ""),
                    }
                    known_chars_summary[ch] = f"seen in {first_comp.get('character')} ({first_comp.get('english', '')}, Ch {first_comp.get('chapter')})"

            char_info = {
                "char": ch,
                "strokes": strokes,
                "definition": d_info.get("definition", ""),
                "radical": d_info.get("radical", ""),
                "decomposition": d_info.get("decomposition", ""),
                "etymology_type": etym.get("type", ""),
                "etymology_hint": etym.get("hint", ""),
                "phonetic": etym.get("phonetic", ""),
                "semantic": etym.get("semantic", ""),
            }
            char_info.update(known_meta)
            etymology_breakdown.append(char_info)

        items_out.append({
            "char": w,
            "chapter": ch_num,
            "pinyin_raw": pinyin_str,
            "pinyin": split_pinyin_syllables(pinyin_str),
            "eng": english_str,
            "crop_path": rel_jpg,
            "crop_exists": os.path.exists(abs_jpg),
            "stroke_counts": stroke_counts,
            "total_strokes": sum(stroke_counts),
            "etymology_breakdown": etymology_breakdown,
            "group": None,
            "hook": "",
        })

    result = {
        "chapter": args.chapter,
        "count": len(items_out),
        "known_vocab_context": {
            "target_chapter": args.chapter,
            "known_ceiling_chapter": known_ceiling,
            "total_known_words": len(known_syllabus_entries),
            "known_characters_in_quiz": known_chars_summary,
        },
        "rows": items_out,
    }

    if args.out_spec:
        os.makedirs(os.path.dirname(os.path.abspath(args.out_spec)), exist_ok=True)
        with open(args.out_spec, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        print(f"Wrote {len(items_out)} items to {args.out_spec}")

    print(json.dumps(result, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
