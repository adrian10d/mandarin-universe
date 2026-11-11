#!/usr/bin/env python3
"""
test_pinyin.py
Unit tests verifying tone detection, syllable segmentation, Erhua absorption,
and numbered Pinyin conversion in shared.py.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".agents", "scripts")))
from shared import convert_to_numbered, split_pinyin_syllables  # noqa: E402


class TestPinyinConversion(unittest.TestCase):
    def test_standard_syllables(self):
        self.assertEqual(convert_to_numbered("nǐ hǎo"), "ni3 hao3")
        self.assertEqual(convert_to_numbered("xǐhuān"), "xi3 huan1")
        self.assertEqual(convert_to_numbered("kāfēi"), "ka1 fei1")
        self.assertEqual(convert_to_numbered("cānguān"), "can1 guan1")

    def test_u_dots_preserved(self):
        # ü must never become plain u (which is an entirely different phoneme in Mandarin)
        self.assertEqual(convert_to_numbered("nǚ"), "nü3")
        self.assertEqual(convert_to_numbered("lǜ"), "lü4")
        self.assertEqual(convert_to_numbered("nǚ ér"), "nü3 er2")
        self.assertEqual(convert_to_numbered("nǚ'ér"), "nü3 er2")

    def test_erhua_absorption(self):
        # Erhua r must be absorbed into the syllable rather than split as a floating 'r'
        self.assertEqual(convert_to_numbered("nǎr"), "nar3")
        self.assertEqual(convert_to_numbered("yìdiǎnr"), "yi4 dianr3")
        self.assertEqual(convert_to_numbered("zhèr"), "zher4")

    def test_apostrophes_and_proper_nouns(self):
        self.assertEqual(convert_to_numbered("Dà'ān"), "da4 an1")
        self.assertEqual(convert_to_numbered("Xī'ān"), "xi1 an1")
        self.assertEqual(convert_to_numbered("yíxià"), "yi2 xia4")

    def test_neutral_tones_and_polyphones(self):
        self.assertEqual(convert_to_numbered("de / děi"), "de / dei3")
        self.assertEqual(convert_to_numbered("xiānsheng"), "xian1 sheng")
        self.assertEqual(convert_to_numbered("KTV"), "KTV")


if __name__ == "__main__":
    unittest.main()
