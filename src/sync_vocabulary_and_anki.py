"""Deterministically sorts data/vocabulary.json and data/components.json and exports data/anki.tsv."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from src.shared import (
    ANKI_TSV,
    COMPONENTS_JSON,
    VOCABULARY_JSON,
    export_anki_tsv,
    save_components,
    save_vocabulary,
)


def sync_all(
    vocab_path: str = VOCABULARY_JSON,
    comp_path: str = COMPONENTS_JSON,
    anki_path: str = ANKI_TSV,
) -> int:
    """Sorts and saves vocabulary and components, then exports Anki TSV and returns card count."""
    v_file = Path(vocab_path)
    c_file = Path(comp_path)
    if not v_file.exists():
        print(f"[Error] Vocabulary file not found: {vocab_path}", file=sys.stderr)
        sys.exit(1)
    if not c_file.exists():
        print(f"[Error] Components file not found: {comp_path}", file=sys.stderr)
        sys.exit(1)

    vocab = json.loads(v_file.read_text(encoding="utf-8"))
    comps = json.loads(c_file.read_text(encoding="utf-8"))

    save_vocabulary(vocab, auto_export_anki=False, path=vocab_path)
    save_components(comps, path=comp_path)
    anki_count = export_anki_tsv(vocab, output_path=anki_path)

    print("=" * 60)
    print("MANDARIN VOCABULARY & ANKI SYNCHRONIZATION")
    print("=" * 60)
    print(f"  ✓ Sorted data/vocabulary.json ({len(vocab)} syllabus items)")
    print(f"  ✓ Sorted data/components.json ({len(comps)} building blocks)")
    print(f"  ✓ Regenerated data/anki.tsv ({anki_count} unique flashcards)")
    print(f"  ✓ Output saved at: {anki_path}")
    print("All files strictly synchronized and sorted.")
    return anki_count


def main() -> None:
    """CLI entry point for synchronizing vocabulary, components, and Anki TSV."""
    sync_all()


if __name__ == "__main__":
    main()
