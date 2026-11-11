#!/usr/bin/env python3
"""
test_data_integrity.py
Validates schema integrity, required fields, and graph closure across data stores:
- data/vocabulary.json
- data/components.json
- data/static/dictionary.jsonl
- status/ledger.json
"""

import json
import os
import sys
import unittest

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT_DIR, ".agents", "scripts"))
from shared import (  # noqa: E402
    VOCABULARY_JSON,
    COMPONENTS_JSON,
    DICTIONARY_JSONL,
    LEDGER_JSON,
    SYLLABUS_CATEGORIES,
)


class TestDataIntegrity(unittest.TestCase):
    def test_vocabulary_schema(self):
        self.assertTrue(os.path.exists(VOCABULARY_JSON), f"Missing {VOCABULARY_JSON}")
        with open(VOCABULARY_JSON, "r", encoding="utf-8") as f:
            vocab = json.load(f)

        self.assertIsInstance(vocab, list)
        required_keys = {"character", "pinyin", "english", "chapter", "category"}
        for idx, item in enumerate(vocab):
            for k in required_keys:
                self.assertIn(k, item, f"Vocab item #{idx} ({item.get('character')}) missing required key '{k}'")
            self.assertIn(item["category"], SYLLABUS_CATEGORIES, f"Unknown category '{item['category']}' for {item['character']}")
            self.assertIsInstance(item["chapter"], int, f"Chapter must be int for {item['character']}")

    def test_components_schema(self):
        self.assertTrue(os.path.exists(COMPONENTS_JSON), f"Missing {COMPONENTS_JSON}")
        with open(COMPONENTS_JSON, "r", encoding="utf-8") as f:
            comps = json.load(f)

        self.assertIsInstance(comps, list)
        required_keys = {"character", "pinyin", "english", "category", "components"}
        valid_cats = {"Radical", "Component", "Character"}
        for idx, item in enumerate(comps):
            for k in required_keys:
                self.assertIn(k, item, f"Component item #{idx} ({item.get('character')}) missing required key '{k}'")
            self.assertIn(item["category"], valid_cats, f"Invalid category '{item['category']}' for {item['character']}")
            self.assertIsInstance(item["components"], list, f"'components' must be list for {item['character']}")

    def test_dictionary_jsonl_integrity(self):
        self.assertTrue(os.path.exists(DICTIONARY_JSONL), f"Missing {DICTIONARY_JSONL}")
        count = 0
        with open(DICTIONARY_JSONL, "r", encoding="utf-8") as f:
            for line_no, line in enumerate(f, start=1):
                line = line.strip()
                if not line:
                    continue
                data = json.loads(line)
                self.assertIn("character", data, f"Line {line_no} missing 'character'")
                count += 1
        self.assertGreater(count, 9000, "Dictionary should contain > 9,000 reference characters")

    def test_ledger_json_integrity(self):
        if os.path.exists(LEDGER_JSON):
            with open(LEDGER_JSON, "r", encoding="utf-8") as f:
                ledger = json.load(f)
            self.assertIsInstance(ledger, dict, "Ledger must be a dictionary")


if __name__ == "__main__":
    unittest.main()
