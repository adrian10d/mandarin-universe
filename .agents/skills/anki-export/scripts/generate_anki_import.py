#!/usr/bin/env python3
"""
generate_anki_import.py
Exports learned syllabus vocabulary from data/vocabulary.json into a 4-column TSV file
(data/anki.tsv) with syllable-based numbered Pinyin.
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "scripts")))
from shared import ANKI_TSV, export_anki_tsv  # noqa: E402

count = export_anki_tsv()
print(f"Successfully created a single unified import file with {count} words.")
print(f"File saved at: {ANKI_TSV}")
