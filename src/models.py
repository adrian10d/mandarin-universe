"""Strict Pydantic v2 data models enforcing canonical schema and field order across JSON stores."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

VocabCategory = Literal["Vocabulary", "Proper Noun", "Phrases"]
ComponentCategory = Literal["Radical", "Component", "Character"]
BreakerSeverity = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
VerdictStatus = Literal["PASS", "FAIL"]
VisualIssueType = Literal["clipped_stroke", "wrong_character", "wrong_padding", "blank_or_smudged", "other"]

BOOK_ID_PATTERN = r"^[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*$"
LEGACY_BOOK_CHAPTERS: dict[str, range] = {
    "1-1": range(1, 6),
    "1-2": range(6, 11),
}


def validate_book_chapter_bounds(book: str, chapter: int) -> None:
    """Rejects chapters outside closed legacy book ranges ('1-1': 1..5, '1-2': 6..10)."""
    expected_range = LEGACY_BOOK_CHAPTERS.get(book)
    if expected_range is not None and chapter not in expected_range:
        start = expected_range.start
        end = expected_range.stop - 1
        msg = f"Chapter {chapter} is outside closed legacy book '{book}' range ({start}..{end})."
        raise ValueError(msg)


class ChapterRef(BaseModel):
    """Frozen, hashable, total-ordered composite (book, chapter) reference."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    book: str = Field(min_length=1, pattern=BOOK_ID_PATTERN)
    chapter: int = Field(ge=1)

    @model_validator(mode="after")
    def _validate_legacy_bounds(self) -> ChapterRef:
        validate_book_chapter_bounds(self.book, self.chapter)
        return self

    @property
    def key(self) -> str:
        """Canonical short reference string, e.g. '1-2:10'."""
        return f"{self.book}:{self.chapter}"

    @property
    def status_key(self) -> str:
        """Canonical chapter map key in ingestion_status.json, e.g. '1-2:chapter_10'."""
        return f"{self.book}:chapter_{self.chapter}"

    @property
    def anki_tag(self) -> str:
        """Hierarchical Anki tag, e.g. 'Book_1-1::Chapter_01'."""
        return f"Book_{self.book}::Chapter_{self.chapter:02d}"

    @property
    def sort_key(self) -> tuple[tuple[tuple[int, int, str], ...], str, int]:
        """Natural sort key across numeric/alphanumeric multi-segment book IDs and chapter."""
        parts = tuple((0, int(seg), "") if seg.isdigit() else (1, 0, seg.lower()) for seg in self.book.split("-"))
        return (parts, self.book, self.chapter)

    def __lt__(self, other: object) -> bool:
        """Orders references by natural numeric/alphanumeric book segments, then chapter."""
        if not isinstance(other, ChapterRef):
            return NotImplemented
        return self.sort_key < other.sort_key

    def __le__(self, other: object) -> bool:
        """Orders references with less-than-or-equal semantics."""
        if not isinstance(other, ChapterRef):
            return NotImplemented
        return self.sort_key <= other.sort_key

    def __gt__(self, other: object) -> bool:
        """Orders references with greater-than semantics."""
        if not isinstance(other, ChapterRef):
            return NotImplemented
        return self.sort_key > other.sort_key

    def __ge__(self, other: object) -> bool:
        """Orders references with greater-than-or-equal semantics."""
        if not isinstance(other, ChapterRef):
            return NotImplemented
        return self.sort_key >= other.sort_key

    @classmethod
    def parse(cls, value: str | ChapterRef | dict[str, object]) -> ChapterRef:
        """Parses '<book>:<chapter>', '<book>:chapter_<chapter>', dict, or ChapterRef."""
        if isinstance(value, ChapterRef):
            return value
        if isinstance(value, dict):
            return cls.model_validate(value)
        raw = value.strip()
        if ":" not in raw:
            msg = f"Invalid chapter reference '{value}': expected '<book>:<chapter>'."
            raise ValueError(msg)
        book_part, ch_part = raw.split(":", 1)
        ch_clean = ch_part.strip().removeprefix("chapter_")
        if not ch_clean.isdigit():
            msg = f"Invalid chapter number in '{value}'."
            raise ValueError(msg)
        return cls(book=book_part.strip(), chapter=int(ch_clean))


class VocabEntry(BaseModel):
    """Canonical 11-field syllabus vocabulary entry stored in data/vocabulary.json."""

    model_config = ConfigDict(extra="forbid", strict=True)

    character: str = Field(min_length=1)
    pinyin: str = Field(min_length=1)
    english: str = Field(min_length=1)
    book: str = Field(min_length=1, pattern=BOOK_ID_PATTERN)
    chapter: int = Field(ge=1)
    category: VocabCategory
    part_of_speech: str = ""
    stroke_url: str = ""
    timestamp: str = ""
    jpg_path: str = ""
    components: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_legacy_bounds(self) -> VocabEntry:
        validate_book_chapter_bounds(self.book, self.chapter)
        return self


class ComponentEntry(BaseModel):
    """Canonical 6-field unlearned building block entry stored in data/components.json."""

    model_config = ConfigDict(extra="forbid", strict=True)

    character: str = Field(min_length=1)
    category: ComponentCategory
    pinyin: str = Field(min_length=1)
    english: str = Field(min_length=1)
    stroke_url: str = ""
    components: list[str] = Field(default_factory=list)


class ManifestEntry(BaseModel):
    """Handwriting crop manifest entry stored in class-notes/my-writing/chapter-*/manifest.json."""

    model_config = ConfigDict(extra="forbid", strict=True)

    file: str = ""
    date: str | None = None
    source_pdf: str
    char_count: int = 1
    page: int | None = None
    row: int | None = None


class WorksheetCropSpec(BaseModel):
    """Normalized crop specification for a single word or sub-character on a worksheet page."""

    model_config = ConfigDict(extra="forbid", strict=True)

    name: str = Field(min_length=1)
    char_count: int = Field(default=1, ge=1)
    row: int | None = Field(default=None, ge=0)
    col: int = Field(default=0, ge=0)
    page: int | None = Field(default=None, ge=1)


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
    has_contact_sheet: bool | None = None
    unprocessed_pdfs: list[str] | None = None
    timestamps_populated: int | None = None
    total_vocab: int | None = None
    unreconciled_crops: list[str] | None = None
    missing_from_anki: list[str] | None = None


class ChapterStatusReport(BaseModel):
    """Aggregated pipeline status for a single (book, chapter)."""

    model_config = ConfigDict(extra="forbid", strict=True)

    book: str = Field(min_length=1, pattern=BOOK_ID_PATTERN)
    chapter: int = Field(ge=1)
    overall_status: str
    tasks: dict[str, IngestionTaskStatus]

    @model_validator(mode="after")
    def _validate_legacy_bounds(self) -> ChapterStatusReport:
        validate_book_chapter_bounds(self.book, self.chapter)
        return self


class StatusSummary(BaseModel):
    """Global summary counts across all tracked (book, chapter) references."""

    model_config = ConfigDict(extra="forbid", strict=True)

    total_chapters_tracked: int
    chapters: list[ChapterRef]
    notion_synced_chapters: list[ChapterRef] = Field(default_factory=list)
    total_vocabulary_items: int
    syllabus_vocabulary_items: int
    unlearned_derivatives_items: int
    anki_export_present: bool


class IngestionStatusReport(BaseModel):
    """Top-level schema for ingestion_status.json."""

    model_config = ConfigDict(extra="forbid", strict=True)

    version: str
    last_updated: str
    summary: StatusSummary
    chapters: dict[str, ChapterStatusReport]


class BreakerFinding(BaseModel):
    """Single deterministic bug or regression finding reported by the Breaker agent."""

    model_config = ConfigDict(extra="forbid", strict=True)

    severity: BreakerSeverity
    file_path: str = Field(min_length=1)
    line_number: int | None = Field(default=None, ge=1)
    description: str = Field(min_length=1)
    reproducer_cmd: str = Field(min_length=1)


class BreakerVerdict(BaseModel):
    """Adversarial Breaker review verdict governed by deterministic reproducer proof."""

    model_config = ConfigDict(extra="forbid", strict=True)

    status: VerdictStatus
    summary: str = Field(min_length=1)
    findings: list[BreakerFinding] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_status_findings_consistency(self) -> BreakerVerdict:
        if self.status == "FAIL" and not self.findings:
            msg = "BreakerVerdict with status='FAIL' must include at least one finding."
            raise ValueError(msg)
        if self.status == "PASS" and self.findings:
            msg = "BreakerVerdict with status='PASS' must not include findings."
            raise ValueError(msg)
        return self


class VisualCropIssue(BaseModel):
    """Visual crop anomaly detected while inspecting a per-chapter contact sheet."""

    model_config = ConfigDict(extra="forbid", strict=True)

    index: int = Field(ge=1)
    character: str = Field(min_length=1)
    issue_type: VisualIssueType
    details: str = Field(min_length=1)


class VisualAuditVerdict(BaseModel):
    """Structured Vision QA verdict over a rendered chapter contact_sheet.png."""

    model_config = ConfigDict(extra="forbid", strict=True)

    status: VerdictStatus
    book: str = Field(min_length=1, pattern=BOOK_ID_PATTERN)
    chapter: int = Field(ge=1)
    checked_count: int = Field(ge=0)
    summary: str = Field(min_length=1)
    issues: list[VisualCropIssue] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_legacy_bounds(self) -> VisualAuditVerdict:
        validate_book_chapter_bounds(self.book, self.chapter)
        return self

    @model_validator(mode="after")
    def _validate_status_issues_consistency(self) -> VisualAuditVerdict:
        if self.status == "FAIL" and not self.issues:
            msg = "VisualAuditVerdict with status='FAIL' must include at least one issue."
            raise ValueError(msg)
        if self.status == "PASS" and self.issues:
            msg = "VisualAuditVerdict with status='PASS' must not include issues."
            raise ValueError(msg)
        return self
