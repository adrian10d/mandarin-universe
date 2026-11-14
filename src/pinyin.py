"""Pinyin accent tables, syllable segmentation, Erhua handling, and numbered tone conversion."""

from __future__ import annotations

import re

PINYIN_ACCENTS: dict[str, tuple[str, int]] = {
    "ā": ("a", 1),
    "á": ("a", 2),
    "ǎ": ("a", 3),
    "à": ("a", 4),
    "ē": ("e", 1),
    "é": ("e", 2),
    "ě": ("e", 3),
    "è": ("e", 4),
    "ī": ("i", 1),
    "í": ("i", 2),
    "ǐ": ("i", 3),
    "ì": ("i", 4),
    "ō": ("o", 1),
    "ó": ("o", 2),
    "ǒ": ("o", 3),
    "ò": ("o", 4),
    "ū": ("u", 1),
    "ú": ("u", 2),
    "ǔ": ("u", 3),
    "ù": ("u", 4),
    "ǖ": ("ü", 1),
    "ǘ": ("ü", 2),
    "ǚ": ("ü", 3),
    "ǜ": ("ü", 4),
    "ü": ("ü", 5),
    "Ā": ("A", 1),
    "Á": ("A", 2),
    "Ǎ": ("A", 3),
    "À": ("A", 4),
    "Ē": ("E", 1),
    "É": ("E", 2),
    "Ě": ("E", 3),
    "È": ("E", 4),
    "Ī": ("I", 1),
    "Í": ("I", 2),
    "Ǐ": ("I", 3),
    "Ì": ("I", 4),
    "Ō": ("O", 1),
    "Ó": ("O", 2),
    "Ǒ": ("O", 3),
    "Ò": ("O", 4),
    "Ū": ("U", 1),
    "Ú": ("U", 2),
    "Ǔ": ("U", 3),
    "Ù": ("U", 4),
}

TONE_MAP: dict[str, list[str]] = {
    "a": ["a", "ā", "á", "ǎ", "à"],
    "e": ["e", "ē", "é", "ě", "è"],
    "o": ["o", "ō", "ó", "ǒ", "ò"],
    "i": ["i", "ī", "í", "ǐ", "ì"],
    "u": ["u", "ū", "ú", "ǔ", "ù"],
    "ü": ["ü", "ǖ", "ǘ", "ǚ", "ǜ"],
    "v": ["v", "ǖ", "ǘ", "ǚ", "ǜ"],
}

ZHUYIN_TONES: dict[str, int] = {
    "ˊ": 2,
    "ˇ": 3,
    "ˋ": 4,
    "˙": 5,
}

INITIALS = r"(zh|ch|sh|b|p|m|f|d|t|n|l|g|k|h|j|q|x|r|z|c|s|y|w)?"
FINALS = (
    r"(ang|eng|ing|ong|iang|iong|uang|ueng|iao|ian|uai|uan|ai|ei|ui|ao|ou|iu|"
    r"ie|ve|ue|er|an|en|in|un|vn|ia|ua|uo|a|o|e|i|u|v|ü|üe|üan|ün)"
)
SYLLABLE_REGEX = re.compile(f"^{INITIALS}{FINALS}", re.IGNORECASE)
VOWEL_CHARS = "aeiouüv"


def remove_accents(text: str) -> str:
    """Strips tone diacritics from a Pinyin string while preserving 'ü'."""
    return "".join(PINYIN_ACCENTS.get(ch, (ch, 5))[0] for ch in text)


def detect_pinyin_tone(syllable: str) -> int:
    """Returns the tone number (1-5) for a single Pinyin syllable."""
    for ch in syllable:
        if ch in PINYIN_ACCENTS:
            tone = PINYIN_ACCENTS[ch][1]
            if tone != 5:
                return tone
    return 5


def _adjust_syllable_length(clean: str, idx: int, length: int) -> int:
    """Adjusts matched syllable length for nasal 'ng' before vowel and Erhua 'r'."""
    end = idx + length
    if clean[idx:end].endswith("ng") and end < len(clean) and clean[end] in VOWEL_CHARS:
        length -= 1
        end = idx + length
    if end < len(clean) and clean[end] == "r" and (end + 1 == len(clean) or clean[end + 1] not in VOWEL_CHARS):
        length += 1
    return length


def _tokenize_pinyin_word(token: str) -> list[tuple[str, int]]:
    """Splits a single whitespace-free Pinyin token into (syllable, tone) tuples."""
    clean = remove_accents(token).lower()
    idx = 0
    result: list[tuple[str, int]] = []
    while idx < len(clean):
        match = SYLLABLE_REGEX.match(clean[idx:])
        if not match:
            orig_syl = token[idx:]
            result.append((orig_syl, detect_pinyin_tone(orig_syl)))
            break
        length = _adjust_syllable_length(clean, idx, len(match.group(0)))
        orig_syl = token[idx : idx + length]
        result.append((orig_syl, detect_pinyin_tone(orig_syl)))
        idx += length
    return result


def split_pinyin_syllables(pinyin_str: str) -> list[tuple[str, int]]:
    """Splits an accented Pinyin string into (syllable_text, tone_number) tuples."""
    if not pinyin_str:
        return []
    primary = pinyin_str.split("/", maxsplit=1)[0].strip()
    if primary.isupper() and primary.isascii():
        return [(primary, 5)]

    result: list[tuple[str, int]] = []
    for tok in re.split(r"[\s']+", primary):
        if tok:
            result.extend(_tokenize_pinyin_word(tok))
    return result


def tone_to_tone3(syllable: str, *, v_to_u: bool = False) -> str:
    """Converts a single accented Pinyin syllable to numbered format (e.g. 'nǐ' -> 'ni3')."""
    tone_num = detect_pinyin_tone(syllable)
    clean_syl = remove_accents(syllable)
    if v_to_u:
        clean_syl = clean_syl.replace("v", "u").replace("ü", "u")
    suffix = str(tone_num) if tone_num != 5 else ""
    return f"{clean_syl}{suffix}"


def convert_to_numbered(csv_pinyin: str) -> str:
    """Converts an accented Pinyin string into syllable-based numbered Pinyin for Anki."""
    if not csv_pinyin:
        return ""
    stripped = csv_pinyin.strip()
    if stripped.isupper() and stripped.isascii():
        return stripped
    if "/" in csv_pinyin:
        return " / ".join(convert_to_numbered(part.strip()) for part in csv_pinyin.split("/"))

    syllables = split_pinyin_syllables(csv_pinyin.lower())
    return " ".join(tone_to_tone3(syl) for syl, _ in syllables)
