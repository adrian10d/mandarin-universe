#!/usr/bin/env python3
"""
test_vocabulary_sync.py
Dynamic integration test suite ensuring:
1. Canonical deterministic sorting of vocabulary.json and components.json.
2. Exact 1:1 synchronization between learned vocabulary and data/anki.tsv.
3. Queue protection: unlearned syllabus items never leak into study cards.
4. Completed chapters integrity: all chapters in ledger.json must be 100% timestamped and in Anki.
5. Component graph closure: all building blocks resolve in vocabulary, components, or dictionary.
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
    LEDGER_JSON,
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

    def test_dynamic_anki_card_count_and_correspondence(self):
        """
        Verifies that data/anki.tsv is dynamically in exact 1:1 parity with
        unique learned vocabulary items (items with non-empty timestamp).
        Works dynamically across any number of ingested chapters without hardcoding numbers!
        """
        learned_syllabus = [
            x for x in self.vocab
            if x.get("timestamp") and x.get("category") in SYLLABUS_CATEGORIES
        ]
        seen_chars = set()
        unique_learned = []
        for it in learned_syllabus:
            c = it["character"]
            if c not in seen_chars:
                seen_chars.add(c)
                unique_learned.append(c)

        # Total cards in anki.tsv must match unique learned count exactly
        self.assertEqual(
            len(self.anki_lines),
            len(unique_learned),
            f"Anki card count ({len(self.anki_lines)}) does not match unique learned items ({len(unique_learned)})!"
        )

        # 1:1 sequential correspondence
        anki_hanzi = [cols[0] for cols in self.anki_lines]
        self.assertEqual(
            anki_hanzi,
            unique_learned,
            "data/anki.tsv cards do not follow 1:1 sequential order with data/vocabulary.json!"
        )

    def test_no_unlearned_or_derivatives_in_anki(self):
        comp_chars = {x["character"] for x in self.components}
        vocab_chars = {x["character"] for x in self.vocab}

        for cols in self.anki_lines:
            self.assertEqual(len(cols), 4, f"Malformed Anki TSV row: {cols}")
            hanzi, pinyin, english, tags = cols
            self.assertIn("Chapter_", tags, f"Card '{hanzi}' missing chapter tag in Anki: {tags}")
            # Ensure building blocks that aren't in syllabus are not in Anki
            self.assertIn(hanzi, vocab_chars, f"Card '{hanzi}' in Anki is not a syllabus vocabulary word!")
            self.assertTrue(
                hanzi not in comp_chars or hanzi in vocab_chars,
                f"Building block '{hanzi}' leaked into Anki without being in syllabus!"
            )

    def test_unlearned_queue_protection(self):
        """
        Ensures strictly unlearned words (empty timestamp) NEVER leak into data/anki.tsv.
        """
        unlearned_chars = {
            item["character"] for item in self.vocab
            if not item.get("timestamp")
        }
        learned_chars = {
            item["character"] for item in self.vocab
            if item.get("timestamp")
        }
        strictly_unlearned = unlearned_chars - learned_chars

        anki_hanzi = {cols[0] for cols in self.anki_lines}
        leaked = strictly_unlearned & anki_hanzi
        self.assertEqual(
            leaked,
            set(),
            f"Unlearned syllabus words leaked into Anki flashcard deck: {leaked}"
        )

    def test_completed_chapters_integrity(self):
        """
        Verifies that all chapters marked completed in status/ledger.json have:
        1. 100% of their syllabus entries timestamped.
        2. 100% of their unique items exported to Anki.
        Ensures no half-completed chapter can ever be merged into main with a completed status.
        """
        if not os.path.exists(LEDGER_JSON):
            return
        with open(LEDGER_JSON, "r", encoding="utf-8") as f:
            ledger = json.load(f)
        synced_chapters = set(ledger.get("notion_synced_chapters", []))

        anki_hanzi = {cols[0] for cols in self.anki_lines}
        for item in self.vocab:
            ch = item.get("chapter")
            if ch in synced_chapters:
                # Must have learning timestamp
                self.assertTrue(
                    item.get("timestamp"),
                    f"Chapter {ch} is marked synced in ledger, but item '{item['character']}' has empty timestamp!"
                )
                # Must be in Anki
                self.assertIn(
                    item["character"],
                    anki_hanzi,
                    f"Chapter {ch} item '{item['character']}' is missing from data/anki.tsv!"
                )

    def test_component_graph_closure(self):
        """
        Ensures every component referenced in syllabus vocabulary exists in
        components.json, vocabulary.json, or dictionary.jsonl.
        """
        vocab_chars = {x["character"] for x in self.vocab}
        comp_chars = {x["character"] for x in self.components}
        known = vocab_chars | comp_chars

        dict_chars = set()
        with open(DICTIONARY_JSONL, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        dict_chars.add(json.loads(line).get("character"))
                    except Exception:
                        pass

        all_known = known | dict_chars
        missing = set()
        for item in self.vocab:
            for c in item.get("components", []):
                if c not in all_known:
                    missing.add(c)
        self.assertEqual(missing, set(), f"Unresolved components in vocabulary graph: {missing}")


if __name__ == "__main__":
    unittest.main()
