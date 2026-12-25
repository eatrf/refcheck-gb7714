"""Core library for local-first GB/T 7714-2025/2015 reference auditing and verification."""

from refcheck_core.models import (
    CheckReport,
    InTextCitationReport,
    Issue,
    ReferenceItem,
    RuleConfig,
    Severity,
    StandardMode,
    VerificationResult,
    VerificationStatus,
)
from refcheck_core.parsers import (
    extract_intext_citations,
    parse_bibtex_file,
    parse_docx_references,
    parse_text_references,
)
from refcheck_core.rules_gb7714 import (
    audit_document_references,
    audit_reference,
    convert_reference_standard,
)

__all__ = [
    "CheckReport",
    "InTextCitationReport",
    "Issue",
    "ReferenceItem",
    "RuleConfig",
    "Severity",
    "StandardMode",
    "VerificationResult",
    "VerificationStatus",
    "audit_document_references",
    "audit_reference",
    "convert_reference_standard",
    "extract_intext_citations",
    "parse_bibtex_file",
    "parse_docx_references",
    "parse_text_references",
]

__version__ = "0.1.0"
