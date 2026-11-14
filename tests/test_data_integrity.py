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
    # Basic numerals and pictographic base characters that intentionally have components: []
    ATOMIC_BASE_CHARS = {
        "一", "二", "三", "四", "五", "六", "七", "八", "九", "十",
        "兩", "百", "千", "人", "大", "小", "不", "我", "也", "幾",
        "山", "又",
    }
    IDC_CHARS = set("⿰⿱⿲⿳⿴⿵⿶⿷⿸⿹⿺⿻？")

    @classmethod
    def setUpClass(cls):
        with open(VOCABULARY_JSON, "r", encoding="utf-8") as f:
            cls.vocab = json.load(f)
        with open(COMPONENTS_JSON, "r", encoding="utf-8") as f:
            cls.comps = json.load(f)

        cls.dict_map = {}
        with open(DICTIONARY_JSONL, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    d = json.loads(line)
                    cls.dict_map[d["character"]] = d

        cls.vocab_by_char = {v["character"]: v for v in cls.vocab}
        cls.comp_by_char = {c["character"]: c for c in cls.comps}
        cls.radicals = {c["character"] for c in cls.comps if c.get("category") == "Radical"}

    @classmethod
    def _dict_subparts(cls, ch: str):
        d = cls.dict_map.get(ch, {})
        decomp = d.get("decomposition", "") or ""
        return [p for p in decomp if p not in cls.IDC_CHARS and p != ch]

    def test_vocabulary_schema(self):
        self.assertTrue(os.path.exists(VOCABULARY_JSON), f"Missing {VOCABULARY_JSON}")
        self.assertIsInstance(self.vocab, list)
        required_keys = {"character", "pinyin", "english", "chapter", "category"}
        for idx, item in enumerate(self.vocab):
            for k in required_keys:
                self.assertIn(k, item, f"Vocab item #{idx} ({item.get('character')}) missing required key '{k}'")
            self.assertIn(item["category"], SYLLABUS_CATEGORIES, f"Unknown category '{item['category']}' for {item['character']}")
            self.assertIsInstance(item["chapter"], int, f"Chapter must be int for {item['character']}")

    def test_components_schema(self):
        self.assertTrue(os.path.exists(COMPONENTS_JSON), f"Missing {COMPONENTS_JSON}")
        self.assertIsInstance(self.comps, list)
        required_keys = {"character", "pinyin", "english", "category", "components"}
        valid_cats = {"Radical", "Component", "Character"}
        for idx, item in enumerate(self.comps):
            for k in required_keys:
                self.assertIn(k, item, f"Component item #{idx} ({item.get('character')}) missing required key '{k}'")
            self.assertIn(item["category"], valid_cats, f"Invalid category '{item['category']}' for {item['character']}")
            self.assertIsInstance(item["components"], list, f"'components' must be list for {item['character']}")

    def test_dictionary_jsonl_integrity(self):
        self.assertTrue(os.path.exists(DICTIONARY_JSONL), f"Missing {DICTIONARY_JSONL}")
        self.assertGreater(len(self.dict_map), 9000, "Dictionary should contain > 9,000 reference characters")

    def test_ledger_json_integrity(self):
        if os.path.exists(LEDGER_JSON):
            with open(LEDGER_JSON, "r", encoding="utf-8") as f:
                ledger = json.load(f)
            self.assertIsInstance(ledger, dict, "Ledger must be a dictionary")

    def test_tier2_constituent_promotion_and_decomposition(self):
        """
        Check 1 (Tier 3 -> Tier 2 Promotion Invariant):
        Every single Hanzi appearing in a multi-character syllabus word is a Tier 2
        constituent character. Unless it is a Kangxi Radical or atomic base character,
        its entry in data/components.json MUST be promoted to category='Character'
        and have non-empty 1-level components (e.g., catches '故' in '故宮博物院').
        """
        unpromoted_or_empty = []
        seen = set()
        for v in self.vocab:
            word = v["character"]
            hanzi = [c for c in word if "\u4e00" <= c <= "\u9fff"]
            if len(hanzi) < 2:
                continue
            for ch in hanzi:
                if ch in seen or ch in self.radicals or ch in self.ATOMIC_BASE_CHARS:
                    continue
                if ch in self.comp_by_char:
                    c_entry = self.comp_by_char[ch]
                    subparts = self._dict_subparts(ch)
                    if len(subparts) >= 2 and (c_entry["category"] != "Character" or not c_entry.get("components")):
                        seen.add(ch)
                        decomp = self.dict_map.get(ch, {}).get("decomposition", "")
                        unpromoted_or_empty.append(
                            f"{ch} (in '{word}', Ch.{v['chapter']}): category='{c_entry['category']}', "
                            f"components={c_entry.get('components')}, dict='{decomp}'"
                        )

        self.assertEqual(
            unpromoted_or_empty,
            [],
            "Tier 2 constituent characters of syllabus words not promoted to 'Character' or missing components:\n  - "
            + "\n  - ".join(unpromoted_or_empty),
        )

    def test_dictionary_anchored_known_component_links(self):
        """
        Check 2 (Dictionary-Anchored Dormant Link Check):
        For every non-radical entry in data/components.json with empty components=[],
        check data/static/dictionary.jsonl. If its decomposition splits into >= 2 parts
        that ALL already exist in our repository (vocabulary.json or components.json),
        flag the missing graph links (e.g., catches '故' -> ['古', '攵'] and '固' -> ['囗', '古']).
        """
        all_known = set(self.vocab_by_char.keys()) | set(self.comp_by_char.keys())
        missing_links = []

        for c in self.comps:
            ch = c["character"]
            if c.get("category") == "Radical" or ch in self.ATOMIC_BASE_CHARS:
                continue
            if not c.get("components"):
                subparts = self._dict_subparts(ch)
                if len(subparts) >= 2 and all(p in all_known for p in subparts):
                    decomp = self.dict_map.get(ch, {}).get("decomposition", "")
                    dedup_parts = list(dict.fromkeys(subparts))
                    missing_links.append(
                        f"{ch} ({c['category']}, '{c.get('english')}'): components=[] but dict='{decomp}' "
                        f"has all parts in DB: {dedup_parts}"
                    )

        self.assertEqual(
            missing_links,
            [],
            "Components with empty components=[] whose dictionary decomposition parts all exist in DB:\n  - "
            + "\n  - ".join(missing_links),
        )

    def test_syllabus_decomposition_completeness(self):
        """
        Check 3 (Syllabus Word Decomposition Completeness):
        1. Every multi-character syllabus item must decompose into its constituent Hanzi characters.
        2. Every single-character syllabus item (unless a Radical or in ATOMIC_BASE_CHARS)
           must have non-empty 1-level building block components.
        """
        multi_char_issues = []
        single_char_issues = []

        for v in self.vocab:
            word = v["character"]
            hanzi = [c for c in word if "\u4e00" <= c <= "\u9fff"]
            actual = v.get("components", [])

            if len(hanzi) >= 2:
                dedup = list(dict.fromkeys(hanzi))
                if actual not in (hanzi, dedup):
                    multi_char_issues.append(
                        f"Ch.{v['chapter']} {word} ({v['category']}): components={actual}, expected={dedup}"
                    )
            elif len(hanzi) == 1:
                ch = hanzi[0]
                if ch not in self.radicals and ch not in self.ATOMIC_BASE_CHARS:
                    subparts = self._dict_subparts(ch)
                    if len(subparts) >= 2 and not actual:
                        decomp = self.dict_map.get(ch, {}).get("decomposition", "")
                        single_char_issues.append(
                            f"Ch.{v['chapter']} {ch}: components=[], dict='{decomp}'"
                        )

        all_issues = multi_char_issues + single_char_issues
        self.assertEqual(
            all_issues,
            [],
            f"Syllabus decomposition gaps ({len(multi_char_issues)} multi-char, {len(single_char_issues)} single-char):\n  - "
            + "\n  - ".join(all_issues),
        )


if __name__ == "__main__":
    unittest.main()
