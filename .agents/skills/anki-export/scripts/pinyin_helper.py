#!/usr/bin/env python3
"""
pinyin_helper.py
Re-exports canonical Pinyin tokenization and numbered conversion utilities from .agents/scripts/shared.py.
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "scripts")))
from shared import (  # noqa: E402, F401
    remove_accents,
    tone_to_tone3,
    convert_to_numbered,
    split_pinyin_syllables,
)
