#!/usr/bin/env python3
"""
sync_vocabulary_and_anki.py
Deterministically sorts data/vocabulary.json and data/components.json,
and automatically regenerates the 4-column Anki flashcard file (data/anki.tsv) in lockstep.
"""

import json
import os
import sys

SCRIPTS_ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPTS_ROOT)
from shared import (  # noqa: E402
    VOCABULARY_JSON,
    COMPONENTS_JSON,
    ANKI_TSV,
    save_vocabulary,
    save_components,
    export_anki_tsv,
)


def main():
    if not os.path.exists(VOCABULARY_JSON):
        print(f"[Error] Vocabulary file not found: {VOCABULARY_JSON}", file=sys.stderr)
        sys.exit(1)
    if not os.path.exists(COMPONENTS_JSON):
        print(f"[Error] Components file not found: {COMPONENTS_JSON}", file=sys.stderr)
        sys.exit(1)

    with open(VOCABULARY_JSON, "r", encoding="utf-8") as f:
        vocab = json.load(f)
    with open(COMPONENTS_JSON, "r", encoding="utf-8") as f:
        comps = json.load(f)

    save_vocabulary(vocab, auto_export_anki=True)
    save_components(comps)

    anki_count = export_anki_tsv()
    print("=" * 60)
    print("MANDARIN VOCABULARY & ANKI SYNCHRONIZATION")
    print("=" * 60)
    print(f"  ✓ Sorted data/vocabulary.json ({len(vocab)} syllabus items)")
    print(f"  ✓ Sorted data/components.json ({len(comps)} building blocks)")
    print(f"  ✓ Regenerated data/anki.tsv ({anki_count} unique flashcards)")
    print(f"  ✓ Output saved at: {ANKI_TSV}")
    print("All files strictly synchronized and sorted.")


if __name__ == "__main__":
    main()
