"""Unit and property-based tests for tone detection, syllable splitting, Erhua, and numbered Pinyin."""

from __future__ import annotations

from hypothesis import given
from hypothesis import strategies as st

from src.pinyin import (
    PINYIN_ACCENTS,
    TONE_MAP,
    convert_to_numbered,
    detect_pinyin_tone,
    remove_accents,
    split_pinyin_syllables,
    tone_to_tone3,
)


def test_standard_syllables() -> None:
    assert convert_to_numbered("nǐ hǎo") == "ni3 hao3"
    assert convert_to_numbered("xǐhuān") == "xi3 huan1"
    assert convert_to_numbered("kāfēi") == "ka1 fei1"
    assert convert_to_numbered("cānguān") == "can1 guan1"


def test_u_dots_preserved() -> None:
    assert convert_to_numbered("nǚ") == "nü3"
    assert convert_to_numbered("lǜ") == "lü4"
    assert convert_to_numbered("nǚ ér") == "nü3 er2"
    assert convert_to_numbered("nǚ'ér") == "nü3 er2"
    assert tone_to_tone3("nǚ", v_to_u=True) == "nu3"
    assert tone_to_tone3("nǚ", v_to_u=False) == "nü3"


def test_erhua_absorption() -> None:
    assert convert_to_numbered("nǎr") == "nar3"
    assert convert_to_numbered("yìdiǎnr") == "yi4 dianr3"
    assert convert_to_numbered("zhèr") == "zher4"
    assert split_pinyin_syllables("nǎr") == [("nǎr", 3)]
    assert split_pinyin_syllables("rén") == [("rén", 2)]


def test_apostrophes_and_proper_nouns() -> None:
    assert convert_to_numbered("Dà'ān") == "da4 an1"
    assert convert_to_numbered("Xī'ān") == "xi1 an1"
    assert convert_to_numbered("yíxià") == "yi2 xia4"


def test_neutral_tones_and_polyphones() -> None:
    assert convert_to_numbered("de / děi") == "de / dei3"
    assert convert_to_numbered("xiānsheng") == "xian1 sheng"
    assert convert_to_numbered("KTV") == "KTV"
    assert convert_to_numbered("") == ""
    assert split_pinyin_syllables("") == []
    assert split_pinyin_syllables("MRT") == [("MRT", 5)]
    assert split_pinyin_syllables("???") == [("???", 5)]


@given(
    initial=st.sampled_from(["b", "p", "m", "f", "d", "t", "n", "l", "g", "k", "h", "zh", "ch", "sh", "z", "c", "s"]),
    vowel=st.sampled_from(["a", "e", "i", "o", "u", "ü"]),
    tone=st.integers(min_value=1, max_value=4),
    erhua=st.booleans(),
)
def test_property_single_syllable_roundtrip(initial: str, vowel: str, tone: int, erhua: bool) -> None:
    accented_vowel = TONE_MAP[vowel][tone]
    suffix = "r" if erhua else ""
    syl = f"{initial}{accented_vowel}{suffix}"
    assert detect_pinyin_tone(syl) == tone
    assert remove_accents(syl) == f"{initial}{vowel}{suffix}"
    assert tone_to_tone3(syl) == f"{initial}{vowel}{suffix}{tone}"
    tokens = split_pinyin_syllables(syl)
    assert tokens == [(syl, tone)]


@given(text=st.text(alphabet=[*PINYIN_ACCENTS.keys(), "a", "b", "c", "n", "g", "r", " "], max_size=30))
def test_property_remove_accents_is_idempotent_and_length_preserving(text: str) -> None:
    stripped = remove_accents(text)
    assert len(stripped) == len(text)
    assert remove_accents(stripped) == stripped
