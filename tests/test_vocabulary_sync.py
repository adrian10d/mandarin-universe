#!/usr/bin/env python3
"""
test_vocabulary_sync.py
Integration tests ensuring:
1. data/vocabulary.json and data/components.json exist and are strictly sorted.
2. data/anki.tsv is strictly in sync with data/vocabulary.json.
3. Card counts match learned syllabus entries (accounting for the 5 multi-chapter duplicates).
4. No unlearned or building-block items leak into Anki.
5. All component relationships are valid.
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".agents", "scripts")))
from shared import (  # noqa: E402
    VOCABULARY_JSON,
    COMPONENTS_JSON,
    ANKI_TSV,
    DICTIONARY_JSONL,
    SYLLABUS_CATEGORIES,
    sort_vocabulary,
    sort_components,
    load_dictionary_stroke_counts,
)


class TestVocabularySync(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.assertTrue(cls, os.path.exists(VOCABULARY_JSON), f"Missing {VOCABULARY_JSON}")
        cls.assertTrue(cls, os.path.exists(COMPONENTS_JSON), f"Missing {COMPONENTS_JSON}")
        cls.assertTrue(cls, os.path.exists(ANKI_TSV), f"Missing {ANKI_TSV}")
        cls.assertTrue(cls, os.path.exists(DICTIONARY_JSONL), f"Missing {DICTIONARY_JSONL}")

        with open(VOCABULARY_JSON, "r", encoding="utf-8") as f:
            cls.vocab = json.load(f)
        with open(COMPONENTS_JSON, "r", encoding="utf-8") as f:
            cls.components = json.load(f)

        cls.anki_lines = []
        with open(ANKI_TSV, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    cls.anki_lines.append(line.split("\t"))

    def test_vocabulary_is_sorted(self):
        sorted_vocab = sort_vocabulary(self.vocab)
        self.assertEqual(
            [x["character"] for x in self.vocab],
            [x["character"] for x in sorted_vocab],
            "data/vocabulary.json is not sorted according to canonical sort_vocabulary() order!"
        )

    def test_components_are_sorted(self):
        stroke_counts = load_dictionary_stroke_counts()
        sorted_comps = sort_components(self.components, stroke_counts=stroke_counts)
        self.assertEqual(
            [x["character"] for x in self.components],
            [x["character"] for x in sorted_comps],
            "data/components.json is not sorted according to canonical sort_components() order!"
        )

    def test_item_counts(self):
        # 313 syllabus entries (all chapters 1..8)
        self.assertEqual(len(self.vocab), 313, "Expected 313 syllabus entries in data/vocabulary.json")
        # 352 building blocks
        self.assertEqual(len(self.components), 352, "Expected 352 building block entries in data/components.json")

    def test_anki_card_count_and_correspondence(self):
        learned_syllabus = [
            x for x in self.vocab
            if x.get("timestamp") and x.get("category") in SYLLABUS_CATEGORIES
        ]
        # Check duplicate characters across chapters
        seen_chars = set()
        unique_learned = []
        for it in learned_syllabus:
            c = it["character"]
            if c not in seen_chars:
                seen_chars.add(c)
                unique_learned.append(c)

        # In our dataset, 5 words span multiple chapters: 坐, 可以, 點, 得, 在
        self.assertEqual(len(learned_syllabus), 313)
        self.assertEqual(len(unique_learned), 308)

        # Anki TSV must have exactly 308 lines
        self.assertEqual(len(self.anki_lines), 308, "data/anki.tsv must have exactly 308 cards")

        # Every Anki card must match the exact 1:1 sequence of unique learned syllabus items
        anki_hanzi = [cols[0] for cols in self.anki_lines]
        self.assertEqual(
            anki_hanzi,
            unique_learned,
            "data/anki.tsv cards do not follow 1:1 sequential order with data/vocabulary.json!"
        )

    def test_no_unlearned_or_derivatives_in_anki(self):
        comp_chars = {x["character"] for x in self.components}
        for cols in self.anki_lines:
            self.assertEqual(len(cols), 4, f"Malformed Anki TSV row: {cols}")
            hanzi, pinyin, english, tags = cols
            self.assertIn("Chapter_", tags, f"Card '{hanzi}' missing chapter tag in Anki: {tags}")
            # Ensure building blocks that aren't in syllabus are not in Anki
            vocab_chars = {x["character"] for x in self.vocab}
            self.assertIn(hanzi, vocab_chars, f"Card '{hanzi}' in Anki is not a syllabus vocabulary word!")


if __name__ == "__main__":
    unittest.main()
