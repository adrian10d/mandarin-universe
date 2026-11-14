#!/usr/bin/env python3
"""
shared.py
Centralized constants, workspace/media path resolution, character alias normalization,
category taxonomy, and Pinyin syllable tokenization shared across Mandarin NTNU skill scripts.
"""

import csv
import json
import os
import re
import sys
from typing import Any, Dict, List, Tuple, Optional

# 1. Environment Loading (.env) & Path Resolution
SCRIPTS_ROOT = os.path.dirname(os.path.abspath(__file__))
WORKSPACE_ROOT = os.path.abspath(os.path.join(SCRIPTS_ROOT, "..", ".."))


def load_dotenv(dotenv_path: Optional[str] = None) -> None:
    """
    Minimal standard-library .env loader.
    Populates os.environ with variables from .env if not already set.
    """
    if dotenv_path is None:
        dotenv_path = os.path.join(WORKSPACE_ROOT, ".env")
    if not os.path.exists(dotenv_path):
        return
    try:
        with open(dotenv_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if "=" in line:
                    k, v = line.split("=", 1)
                    k = k.strip()
                    v = v.strip().strip('"').strip("'")
                    if k and k not in os.environ:
                        os.environ[k] = v
    except Exception:
        pass


load_dotenv()

# Optional external cloud/drive directory for binary media (*.pdf, *.jpg, *.png).
# Defaults to WORKSPACE_ROOT when MANDARIN_MEDIA_DIR is not set.
env_media = os.environ.get("MANDARIN_MEDIA_DIR")
if env_media:
    MEDIA_ROOT = os.path.abspath(env_media)
    if not os.path.exists(MEDIA_ROOT):
        print(f"[Warning] MANDARIN_MEDIA_DIR is set to '{MEDIA_ROOT}', but directory does not exist!", file=sys.stderr)
else:
    MEDIA_ROOT = WORKSPACE_ROOT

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

# Legacy compatibility aliases
MASTER_LIST_JSON = VOCABULARY_JSON
DICTIONARY_PATH = DICTIONARY_JSONL
ANKI_IMPORT_FILE = ANKI_TSV

STATUS_DIR = os.path.join(WORKSPACE_ROOT, "status")
STATUS_JSON_PATH = os.path.join(STATUS_DIR, "ingestion_status.json")
LEDGER_JSON = os.path.join(STATUS_DIR, "ledger.json")

DATA_SOURCE_ID = os.environ.get("NOTION_DATA_SOURCE_ID", "3e9ce150-ad87-80a9-830f-000b635afc70")


def format_logical_jpg_path(chapter: int, char_key: str) -> str:
    """
    Returns a clean, portable POSIX relative path for master_list.json/csv
    ('class-notes/my-writing/chapter-{N}/{char}.jpg') that never leaks local
    or external cloud mount directories.
    """
    return f"class-notes/my-writing/chapter-{chapter}/{char_key}.jpg"


def resolve_media_path(path_str: str) -> str:
    """
    Resolves a logical media path (e.g. 'class-notes/my-writing/chapter-1/不.jpg')
    against MEDIA_ROOT first, falling back to WORKSPACE_ROOT.
    """
    if not path_str:
        return ""
    if os.path.isabs(path_str):
        return path_str
    norm = path_str.replace("/", os.sep).replace("\\", os.sep)
    candidate_media = os.path.join(MEDIA_ROOT, norm)
    if os.path.exists(candidate_media):
        return candidate_media
    return os.path.join(WORKSPACE_ROOT, norm)


# 2. Canonical Category Taxonomy
SYLLABUS_CATEGORIES: Tuple[str, ...] = ("Vocabulary", "Proper Noun", "Phrases")
DERIVATIVE_CATEGORIES: Tuple[str, ...] = ("Radical", "Component", "Character")


# 3. Character Alias Resolution
CHAR_ALIASES: Dict[str, str] = {
    "台南": "臺南",
    "台東": "臺東",
    "姐姐 (=姊姊)": "姐姐",
    "烏龍茶": "烏龍",
}

DISK_CROP_ALIASES: Dict[str, str] = {
    "台南": "臺南",
    "台東": "臺東",
    "姐姐 (=姊姊)": "姐姐",
    "烏龍茶": "烏龍",
}


def clean_character_name(char_str: str) -> str:
    """Normalizes parenthetical variants and known syllabus aliases."""
    if char_str in CHAR_ALIASES:
        return CHAR_ALIASES[char_str]
    return re.sub(r"\s*\(.*?\)", "", char_str).strip()


# 4. Pinyin Accents, Syllables & Numbered Conversion
PINYIN_ACCENTS: Dict[str, Tuple[str, int]] = {
    'ā': ('a', 1), 'á': ('a', 2), 'ǎ': ('a', 3), 'à': ('a', 4),
    'ē': ('e', 1), 'é': ('e', 2), 'ě': ('e', 3), 'è': ('e', 4),
    'ī': ('i', 1), 'í': ('i', 2), 'ǐ': ('i', 3), 'ì': ('i', 4),
    'ō': ('o', 1), 'ó': ('o', 2), 'ǒ': ('o', 3), 'ò': ('o', 4),
    'ū': ('u', 1), 'ú': ('u', 2), 'ǔ': ('u', 3), 'ù': ('u', 4),
    'ǖ': ('ü', 1), 'ǘ': ('ü', 2), 'ǚ': ('ü', 3), 'ǜ': ('ü', 4), 'ü': ('ü', 5),
    'Ā': ('A', 1), 'Á': ('A', 2), 'Ǎ': ('A', 3), 'À': ('A', 4),
    'Ē': ('E', 1), 'É': ('E', 2), 'Ě': ('E', 3), 'È': ('E', 4),
    'Ī': ('I', 1), 'Í': ('I', 2), 'Ǐ': ('I', 3), 'Ì': ('I', 4),
    'Ō': ('O', 1), 'Ó': ('O', 2), 'Ǒ': ('O', 3), 'Ò': ('O', 4),
    'Ū': ('U', 1), 'Ú': ('U', 2), 'Ǔ': ('U', 3), 'Ù': ('U', 4),
}

TONE_MAP: Dict[str, List[str]] = {
    "a": ["a", "ā", "á", "ǎ", "à"],
    "e": ["e", "ē", "é", "ě", "è"],
    "o": ["o", "ō", "ó", "ǒ", "ò"],
    "i": ["i", "ī", "í", "ǐ", "ì"],
    "u": ["u", "ū", "ú", "ǔ", "ù"],
    "ü": ["ü", "ǖ", "ǘ", "ǚ", "ǜ"],
    "v": ["v", "ǖ", "ǘ", "ǚ", "ǜ"],
}

ZHUYIN_TONES: Dict[str, int] = {
    "ˊ": 2, "\u02ca": 2,
    "ˇ": 3, "\u02c7": 3,
    "ˋ": 4, "\u02cb": 4,
    "˙": 5, "\u02d9": 5,
}

INITIALS = r'(zh|ch|sh|b|p|m|f|d|t|n|l|g|k|h|j|q|x|r|z|c|s|y|w)?'
FINALS = r'(ang|eng|ing|ong|iang|iong|uang|ueng|iao|ian|uai|uan|ai|ei|ui|ao|ou|iu|ie|ve|ue|er|an|en|in|un|vn|ia|ua|uo|a|o|e|i|u|v|ü|üe|üan|ün)'
SYLLABLE_REGEX = re.compile(f'^{INITIALS}{FINALS}', re.IGNORECASE)


def remove_accents(s: str) -> str:
    return "".join(PINYIN_ACCENTS.get(c, (c, 5))[0] for c in s)


def detect_pinyin_tone(syl: str) -> int:
    for c in syl:
        if c in PINYIN_ACCENTS:
            t = PINYIN_ACCENTS[c][1]
            if t != 5:
                return t
    return 5


def split_pinyin_syllables(pinyin_str: str) -> List[Tuple[str, int]]:
    """
    Splits an accented Pinyin string (e.g. 'děng yíxià', 'yǒu yìsi', 'nǎr')
    into a list of (syllable_text, tone_number) tuples.
    Properly absorbs Erhua 'r' into the preceding syllable.
    """
    if not pinyin_str:
        return []
    primary = pinyin_str.split("/")[0].strip()
    if primary.isupper() and primary.isascii():
        return [(primary, 5)]

    tokens = re.split(r"[\s']+", primary)
    result: List[Tuple[str, int]] = []
    for tok in tokens:
        if not tok:
            continue
        clean = remove_accents(tok).lower()
        idx = 0
        while idx < len(clean):
            m = SYLLABLE_REGEX.match(clean[idx:])
            if m:
                length = len(m.group(0))
                # If matched '...ng' and next character is a vowel, 'g' is the initial consonant of the next syllable
                if clean[idx : idx + length].endswith('ng') and idx + length < len(clean) and clean[idx + length] in 'aeiouüv':
                    length -= 1
                if idx + length < len(clean) and clean[idx + length] == 'r':
                    if idx + length + 1 == len(clean) or clean[idx + length + 1] not in 'aeiouüv':
                        length += 1
                orig_syl = tok[idx : idx + length]
                result.append((orig_syl, detect_pinyin_tone(orig_syl)))
                idx += length
            else:
                orig_syl = tok[idx:]
                result.append((orig_syl, detect_pinyin_tone(orig_syl)))
                break
    return result


def tone_to_tone3(syl: str, v_to_u: bool = False) -> str:
    """
    Converts a single accented Pinyin syllable to numbered format (e.g. 'nǐ' -> 'ni3', 'nǎr' -> 'nar3', 'nǚ' -> 'nü3').
    Preserves 'ü' by default. If v_to_u is explicitly True, converts 'ü'/'v' to 'u'.
    """
    tone_num = detect_pinyin_tone(syl)
    clean_syl = remove_accents(syl)
    if v_to_u:
        clean_syl = clean_syl.replace('v', 'u').replace('ü', 'u')
    return clean_syl + (str(tone_num) if tone_num != 5 else "")


def convert_to_numbered(csv_pinyin: str) -> str:
    """
    Converts an accented Pinyin string into clean numbered Pinyin for Anki.
    Handles alternative pronunciations ('de / děi'), multi-word phrases ('nǐ hǎo' -> 'ni3 hao3'),
    apostrophes ('Dà\'ān' -> 'da4 an1'), Erhua ('nǎr' -> 'nar3', 'yìdiǎnr' -> 'yi4 dianr3'),
    and preserves 'ü' ('nǚ' -> 'nü3', 'lǜ' -> 'lü4').
    """
    if not csv_pinyin:
        return ""
    if csv_pinyin.strip().isupper() and csv_pinyin.strip().isascii():
        return csv_pinyin.strip()

    if "/" in csv_pinyin:
        return " / ".join(convert_to_numbered(p.strip()) for p in csv_pinyin.split("/"))

    syls = split_pinyin_syllables(csv_pinyin.lower())
    return " ".join(tone_to_tone3(s) for s, _ in syls)


# 5. Static Character Dictionary & Stroke Count Loading
_STROKE_COUNTS_CACHE: Optional[Dict[str, int]] = None


def load_dictionary_stroke_counts(dict_path: Optional[str] = None) -> Dict[str, int]:
    """
    Loads stroke counts from data/static/dictionary.jsonl.
    Uses len(entry['matches']) as the authoritative stroke count.
    Results are cached in-memory for fast repeated lookups.
    """
    global _STROKE_COUNTS_CACHE
    if _STROKE_COUNTS_CACHE is not None and dict_path is None:
        return _STROKE_COUNTS_CACHE

    target_path = dict_path or DICTIONARY_JSONL
    counts: Dict[str, int] = {}
    if os.path.exists(target_path):
        with open(target_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                    c = entry.get("character")
                    matches = entry.get("matches")
                    if c and matches:
                        counts[c] = len(matches)
                except Exception:
                    pass

    if dict_path is None:
        _STROKE_COUNTS_CACHE = counts
    return counts


# 6. Deterministic Sorting & Auto-Sync
def sort_vocabulary(vocab_items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Sorts syllabus vocabulary items deterministically:
    1. Chapter ascending (1..15; unassigned at end)
    2. Timestamp ascending (chronological learning date; unlearned words at end of chapter)
    3. Pinyin ascending (alphabetical tie-breaker)
    4. Character ascending (Hanzi tie-breaker)
    """
    return sorted(vocab_items, key=lambda x: (
        x.get("chapter") or 999,
        x.get("timestamp") or "9999-99-99",
        (x.get("pinyin") or "").lower(),
        x.get("character") or "",
    ))


def sort_components(
    comp_items: List[Dict[str, Any]],
    stroke_counts: Optional[Dict[str, int]] = None,
) -> List[Dict[str, Any]]:
    """
    Sorts unlearned building blocks deterministically:
    1. Category hierarchy: Radical (1) -> Component (2) -> Character (3)
    2. Stroke count ascending (looked up from dictionary.jsonl)
    3. Pinyin ascending (alphabetical tie-breaker)
    4. Character ascending (Hanzi tie-breaker)
    """
    if stroke_counts is None:
        stroke_counts = load_dictionary_stroke_counts()
    cat_order = {"Radical": 1, "Component": 2, "Character": 3}
    return sorted(comp_items, key=lambda x: (
        cat_order.get(x.get("category"), 99),
        stroke_counts.get(x.get("character", ""), 999),
        (x.get("pinyin") or "").lower(),
        x.get("character") or "",
    ))


def export_anki_tsv(
    vocab_items: Optional[List[Dict[str, Any]]] = None,
    output_path: Optional[str] = None,
) -> int:
    """
    Exports learned syllabus vocabulary into a 4-column TSV file (data/anki.tsv)
    with syllable-based numbered Pinyin.
    Merges duplicate characters across chapters (e.g. 坐, 可以, 點, 得, 在) into single cards
    with combined chapter tags.
    Returns the total number of exported flashcards.
    """
    target_output = output_path or ANKI_TSV
    if vocab_items is None:
        if not os.path.exists(VOCABULARY_JSON):
            return 0
        with open(VOCABULARY_JSON, "r", encoding="utf-8") as f:
            vocab_items = json.load(f)

    # Ensure items follow canonical sorting order
    sorted_items = sort_vocabulary(vocab_items)

    cards_by_hanzi: Dict[str, Dict[str, Any]] = {}
    hanzi_order: List[str] = []
    for row in sorted_items:
        hanzi = (row.get("character") or "").strip()
        if not hanzi:
            continue
        category = (row.get("category") or "").strip()
        timestamp = (row.get("timestamp") or "").strip()
        if category not in SYLLABUS_CATEGORIES:
            continue
        if not timestamp:
            continue

        english = (row.get("english") or "").strip()
        chapter = row.get("chapter")
        pinyin_str = convert_to_numbered(row.get("pinyin") or "")
        tag = f"Chapter_{chapter}" if chapter is not None else ""

        if hanzi not in cards_by_hanzi:
            hanzi_order.append(hanzi)
            cards_by_hanzi[hanzi] = {
                "pinyin": pinyin_str,
                "english": english,
                "tags": [tag] if tag else [],
            }
        else:
            existing = cards_by_hanzi[hanzi]
            existing["pinyin"] = pinyin_str
            existing["english"] = english
            if tag and tag not in existing["tags"]:
                existing["tags"].append(tag)

    os.makedirs(os.path.dirname(os.path.abspath(target_output)), exist_ok=True)
    with open(target_output, "w", encoding="utf-8", newline="") as fout:
        writer = csv.writer(fout, delimiter="\t", lineterminator="\n")
        for hanzi in hanzi_order:
            card = cards_by_hanzi[hanzi]
            writer.writerow([hanzi, card["pinyin"], card["english"], " ".join(card["tags"])])

    return len(hanzi_order)


def save_vocabulary(
    vocab_items: List[Dict[str, Any]],
    auto_export_anki: bool = True,
    path: Optional[str] = None,
) -> None:
    """
    Deterministically sorts and saves vocabulary items to data/vocabulary.json.
    Automatically regenerates data/anki.tsv by default.
    """
    target_path = path or VOCABULARY_JSON
    sorted_items = sort_vocabulary(vocab_items)
    os.makedirs(os.path.dirname(os.path.abspath(target_path)), exist_ok=True)
    with open(target_path, "w", encoding="utf-8") as f:
        json.dump(sorted_items, f, ensure_ascii=False, indent=2)
    if auto_export_anki:
        export_anki_tsv(sorted_items)


def save_components(
    comp_items: List[Dict[str, Any]],
    path: Optional[str] = None,
) -> None:
    """
    Deterministically sorts and saves unlearned building blocks to data/components.json.
    """
    target_path = path or COMPONENTS_JSON
    sorted_items = sort_components(comp_items)
    os.makedirs(os.path.dirname(os.path.abspath(target_path)), exist_ok=True)
    with open(target_path, "w", encoding="utf-8") as f:
        json.dump(sorted_items, f, ensure_ascii=False, indent=2)

