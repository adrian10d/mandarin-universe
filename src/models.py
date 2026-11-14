"""Strict Pydantic v2 data models enforcing canonical schema and field order across JSON stores."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

VocabCategory = Literal["Vocabulary", "Proper Noun", "Phrases"]
ComponentCategory = Literal["Radical", "Component", "Character"]


class VocabEntry(BaseModel):
    """Canonical 10-field syllabus vocabulary entry stored in data/vocabulary.json."""

    model_config = ConfigDict(extra="forbid", strict=True)

    character: str = Field(min_length=1)
    pinyin: str = Field(min_length=1)
    english: str = Field(min_length=1)
    chapter: int = Field(ge=1)
    category: VocabCategory
    part_of_speech: str = ""
    stroke_url: str = ""
    timestamp: str = ""
    jpg_path: str = ""
    components: list[str] = Field(default_factory=list)


class ComponentEntry(BaseModel):
    """Canonical 6-field unlearned building block entry stored in data/components.json."""

    model_config = ConfigDict(extra="forbid", strict=True)

    character: str = Field(min_length=1)
    category: ComponentCategory
    pinyin: str = Field(min_length=1)
    english: str = Field(min_length=1)
    stroke_url: str = ""
    components: list[str] = Field(default_factory=list)


class Ledger(BaseModel):
    """Persistent Notion synchronization ledger stored in status/ledger.json."""

    model_config = ConfigDict(extra="forbid", strict=True)

    notion_synced_chapters: list[int]


class ManifestEntry(BaseModel):
    """Handwriting crop manifest entry stored in class-notes/my-writing/chapter-*/manifest.json."""

    model_config = ConfigDict(extra="forbid", strict=True)

    file: str = ""
    date: str | None = None
    source_pdf: str
    char_count: int = 1
    page: int | None = None
    row: int | None = None


class EtymologyEntry(BaseModel):
    """MakeMeAHanzi character etymology metadata."""

    model_config = ConfigDict(extra="forbid", strict=True)

    type: str = ""
    hint: str = ""
    phonetic: str = ""
    semantic: str = ""


class DictionaryEntry(BaseModel):
    """Reference character entry from data/static/dictionary.jsonl."""

    model_config = ConfigDict(extra="forbid", strict=True)

    character: str = Field(min_length=1)
    definition: str = ""
    pinyin: list[str] = Field(default_factory=list)
    decomposition: str = ""
    radical: str = ""
    matches: list[list[int] | None] = Field(default_factory=list)
    etymology: EtymologyEntry | None = None


class IngestionTaskStatus(BaseModel):
    """Status details for an individual pipeline task within a chapter."""

    model_config = ConfigDict(extra="forbid", strict=True)

    status: str
    details: str
    artifact: str | None = None
    count: int | None = None
    files: list[str] | None = None
    crop_count: int | None = None
    has_manifest: bool | None = None
    unprocessed_pdfs: list[str] | None = None
    timestamps_populated: int | None = None
    total_vocab: int | None = None
    unreconciled_crops: list[str] | None = None
    missing_from_anki: list[str] | None = None


class ChapterStatusReport(BaseModel):
    """Aggregated pipeline status for a single chapter."""

    model_config = ConfigDict(extra="forbid", strict=True)

    chapter: int
    overall_status: str
    tasks: dict[str, IngestionTaskStatus]


class StatusSummary(BaseModel):
    """Global summary counts across all tracked chapters."""

    model_config = ConfigDict(extra="forbid", strict=True)

    total_chapters_tracked: int
    chapters: list[int]
    total_vocabulary_items: int
    syllabus_vocabulary_items: int
    unlearned_derivatives_items: int
    anki_export_present: bool


class IngestionStatusReport(BaseModel):
    """Top-level schema for status/ingestion_status.json."""

    model_config = ConfigDict(extra="forbid", strict=True)

    version: str
    last_updated: str
    summary: StatusSummary
    chapters: dict[str, ChapterStatusReport]
