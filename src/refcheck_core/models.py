"""Typed domain models for RefCheck-GB7714."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any


class StandardMode(StrEnum):
    """Supported Chinese national bibliography standards."""

    GB2015 = "2015"
    GB2025 = "2025"


class Severity(StrEnum):
    """Issue severity levels."""

    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


class VerificationStatus(StrEnum):
    """Outcome of online metadata authenticity verification."""

    UNCHECKED = "unchecked"
    VERIFIED = "verified"
    MISMATCH = "mismatch"
    SUSPECT_HALLUCINATION = "suspect_hallucination"
    NOT_FOUND = "not_found"
    RATE_LIMITED = "rate_limited"
    ERROR = "error"


@dataclass
class RuleConfig:
    """Configurable rule profile supporting GB/T 7714-2015, 2025, and university presets."""

    name: str = "GB/T 7714-2025 默认标准"
    standard: StandardMode = StandardMode.GB2025
    require_doi_for_electronic: bool = True
    require_pages_for_journal: bool = True
    require_volume_or_issue_for_journal: bool = True
    require_city_for_monograph: bool = True
    require_terminal_period: bool = True
    enforce_english_author_case: bool = True
    enforce_punctuation_width: bool = True
    allow_fullwidth_punctuation_in_2025: bool = True
    max_authors_before_et_al: int = 3
    require_et_al_language_match: bool = True
    require_double_slash_for_conference: bool = True
    forbid_initials_dot: bool = True
    check_page_range_dash: bool = True

    @classmethod
    def for_standard(cls, standard: StandardMode) -> RuleConfig:
        if standard == StandardMode.GB2015:
            return cls(
                name="GB/T 7714-2015 国家标准",
                standard=StandardMode.GB2015,
                require_doi_for_electronic=False,
                allow_fullwidth_punctuation_in_2025=False,
            )
        return cls(
            name="GB/T 7714-2025 国家标准",
            standard=StandardMode.GB2025,
            require_doi_for_electronic=True,
            allow_fullwidth_punctuation_in_2025=True,
        )

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RuleConfig:
        std_raw = str(data.get("standard", "2025"))
        std = StandardMode.GB2015 if std_raw == "2015" else StandardMode.GB2025
        base = cls.for_standard(std)
        for key, value in data.items():
            if key == "standard":
                continue
            if hasattr(base, key):
                setattr(base, key, value)
        return base


@dataclass
class ReferenceItem:
    """One parsed reference entry from a Word document, BibTeX file, or text list."""

    index: int
    raw_text: str
    declared_number: int | None = None
    paragraph_index: int | None = None
    language: str = "unknown"  # "zh" | "en" | "unknown"
    doc_type: str | None = None  # e.g., "J", "M", "C", "D", "EB/OL", "J/OL", "DS/OL", "PP"
    authors_raw: str = ""
    title: str = ""
    source_raw: str = ""
    year: str | None = None
    volume: str | None = None
    issue: str | None = None
    pages: str | None = None
    doi: str | None = None
    url: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Issue:
    """Single rule violation or audit finding on a reference or citation."""

    code: str
    severity: Severity
    clause: str
    message: str
    suggestion: str = ""
    auto_fixable: bool = False
    ref_index: int | None = None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["severity"] = self.severity.value
        return d


@dataclass
class VerificationResult:
    """Result of cross-checking a reference against CrossRef / OpenAlex metadata."""

    ref_index: int
    status: VerificationStatus = VerificationStatus.UNCHECKED
    provider: str = ""
    matched_title: str = ""
    matched_doi: str = ""
    matched_year: str = ""
    matched_volume: str = ""
    matched_issue: str = ""
    matched_pages: str = ""
    matched_journal: str = ""
    title_similarity: float = 0.0
    discrepancies: list[str] = field(default_factory=list)
    missing_fields_found: dict[str, str] = field(default_factory=dict)
    raw_note: str = ""

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["status"] = self.status.value
        return d


@dataclass
class InTextCitationReport:
    """Cross-reference audit between in-text citation markers [n] and bibliography list."""

    cited_numbers: list[int] = field(default_factory=list)
    bibliography_numbers: list[int] = field(default_factory=list)
    uncited_references: list[int] = field(default_factory=list)
    dangling_citations: list[int] = field(default_factory=list)
    duplicate_numbers: list[int] = field(default_factory=list)
    non_sequential_numbers: list[int] = field(default_factory=list)
    out_of_order_first_citations: list[int] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "cited_numbers": self.cited_numbers,
            "bibliography_numbers": self.bibliography_numbers,
            "uncited_references": self.uncited_references,
            "dangling_citations": self.dangling_citations,
            "duplicate_numbers": self.duplicate_numbers,
            "non_sequential_numbers": self.non_sequential_numbers,
            "out_of_order_first_citations": self.out_of_order_first_citations,
            "issues": [i.to_dict() for i in self.issues],
        }


@dataclass
class CheckReport:
    """Full audit report for a document or reference list."""

    source_path: str
    standard: StandardMode
    preset_name: str
    references: list[ReferenceItem] = field(default_factory=list)
    issues_by_ref: dict[int, list[Issue]] = field(default_factory=dict)
    fixed_texts: dict[int, str] = field(default_factory=dict)
    verifications: dict[int, VerificationResult] = field(default_factory=dict)
    citation_report: InTextCitationReport | None = None

    @property
    def total_references(self) -> int:
        return len(self.references)

    @property
    def all_issues(self) -> list[Issue]:
        out: list[Issue] = []
        for idx in sorted(self.issues_by_ref):
            out.extend(self.issues_by_ref[idx])
        if self.citation_report:
            out.extend(self.citation_report.issues)
        return out

    @property
    def error_count(self) -> int:
        return sum(1 for i in self.all_issues if i.severity == Severity.ERROR)

    @property
    def warning_count(self) -> int:
        return sum(1 for i in self.all_issues if i.severity == Severity.WARNING)

    @property
    def auto_fixable_count(self) -> int:
        return sum(1 for i in self.all_issues if i.auto_fixable)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_path": self.source_path,
            "standard": self.standard.value,
            "preset_name": self.preset_name,
            "summary": {
                "total_references": self.total_references,
                "error_count": self.error_count,
                "warning_count": self.warning_count,
                "auto_fixable_count": self.auto_fixable_count,
            },
            "references": [r.to_dict() for r in self.references],
            "issues_by_ref": {
                str(k): [i.to_dict() for i in v] for k, v in self.issues_by_ref.items()
            },
            "fixed_texts": {str(k): v for k, v in self.fixed_texts.items()},
            "verifications": {
                str(k): v.to_dict() for k, v in self.verifications.items()
            },
            "citation_report": self.citation_report.to_dict() if self.citation_report else None,
        }
