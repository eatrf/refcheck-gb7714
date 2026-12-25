"""Parsers for Word (.docx), BibTeX (.bib), plain text references, and in-text citations."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from docx import Document

from refcheck_core.models import InTextCitationReport, Issue, ReferenceItem, Severity

# Heading patterns marking bibliography start & end in Chinese/English theses
BIB_START_RE = re.compile(
    r"^\s*(参\s*考\s*文\s*献|references?|bibliography)\s*$",
    re.IGNORECASE,
)
BIB_END_RE = re.compile(
    r"^\s*(致\s*谢|附\s*录|攻读.*期间|科研成果|学术成果|作者简介|个人简历|独创性声明|授权书|acknowledg?ments?|appendix)\b",
    re.IGNORECASE,
)

# Leading reference numbering: [1], 【1】, 1., (1)
LEADING_NUM_RE = re.compile(r"^\s*(?:\[(\d+)\]|【(\d+)】|\((\d+)\)|(\d+)\s*[.、．])\s*")

# Document type code like [J], [M], [C], [EB/OL], [DS/OL], [PP], [PP/OL], plus fullwidth ［J］
DOC_TYPE_RE = re.compile(
    r"[\[\［]\s*([A-Za-z]{1,2}(?:\s*/\s*[A-Za-z]{2})?)\s*[\]\］]"
)

DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s,;；，。\]\)\"'>]+)", re.IGNORECASE)
URL_RE = re.compile(r"(https?://[^\s,，;；\]\)\"'>]+)", re.IGNORECASE)
YEAR_RE = re.compile(r"\b((?:19|20)\d{2})\b")
VOL_ISSUE_PAGES_RE = re.compile(
    r"(?:19|20)\d{2}\s*[,，]\s*(\d{1,5})\s*(?:[\(（]\s*([A-Za-z0-9\-/]+)\s*[\)）])?\s*[:：]\s*([A-Za-z]?\d+(?:\s*[-–—~]\s*[A-Za-z]?\d+)?)"
)
ISSUE_ONLY_PAGES_RE = re.compile(
    r"(?:19|20)\d{2}\s*[\(（]\s*([A-Za-z0-9\-/]+)\s*[\)）]\s*[:：]\s*([A-Za-z]?\d+(?:\s*[-–—~]\s*[A-Za-z]?\d+)?)"
)
PAGES_ONLY_RE = re.compile(
    r"[:：]\s*([A-Za-z]?\d{1,6}(?:\s*[-–—~]\s*[A-Za-z]?\d{1,6})?)(?:\s*[.。]|$|\s*\[|\s*DOI|\s*doi|\s*https?)"
)

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
LATIN_RE = re.compile(r"[A-Za-z]")

# In-text citation brackets: [1], [2, 5], [3-6], [1, 3–5, 8]
INTEXT_BRACKET_RE = re.compile(r"\[(\s*\d+(?:\s*[-–—~]\s*\d+)?(?:\s*[,，、]\s*\d+(?:\s*[-–—~]\s*\d+)?)*\s*)\]")


def detect_language(text: str) -> str:
    """Infer whether a reference entry is Chinese ('zh') or English ('en')."""
    # Strip trailing access notes / type markers before language check
    clean = DOC_TYPE_RE.sub(" ", text)
    cjk_count = len(CJK_RE.findall(clean))
    latin_count = len(LATIN_RE.findall(clean))
    if cjk_count >= 2:
        return "zh"
    if latin_count >= 6:
        return "en"
    return "zh" if cjk_count > 0 else "unknown"


def parse_reference_line(
    raw_text: str,
    index: int,
    paragraph_index: int | None = None,
) -> ReferenceItem:
    """Parse a single reference string into structured fields."""
    text = raw_text.strip()
    declared_num: int | None = None
    body = text

    m_num = LEADING_NUM_RE.match(text)
    if m_num:
        for grp in m_num.groups():
            if grp is not None:
                declared_num = int(grp)
                break
        body = text[m_num.end() :].strip()

    doc_type: str | None = None
    authors_raw = ""
    title = ""
    source_raw = ""

    m_type = DOC_TYPE_RE.search(body)
    if m_type:
        doc_type = re.sub(r"\s+", "", m_type.group(1)).upper()
        before_type = body[: m_type.start()].strip()
        source_raw = body[m_type.end() :].lstrip(".。:： ").strip()

        # Split authors vs title accurately:
        # 1) If author block ends with "et al." / "et. al." / "et al", keep it inside authors_raw.
        et_split = re.search(r"(\bet\.?\s+al\.?)(?=\s+[\u4e00-\u9fffA-Za-z\"“《0-9])", before_type, re.IGNORECASE)
        if et_split:
            authors_raw = before_type[: et_split.end(1)].strip()
            title = before_type[et_split.end(1) :].lstrip(".。． ").strip()
        else:
            # 2) Match the author-title separator period followed by a real title start
            #    (Chinese char, quote, digit, 2+ letter word, or English article "A/I " + lowercase word)
            #    while NOT splitting inside initials like "S. L." or "F. C."
            split_match = re.search(
                r"[.。．]+\s+(?=(?:[\u4e00-\u9fff\"“《0-9]|[A-Za-z]{2,}|[Aa]\s+[a-z]{2,}))",
                before_type,
            )
            if not split_match:
                split_match = re.search(r"[.。．](?=[\u4e00-\u9fff\"“《])", before_type)
            if split_match:
                # Preserve trailing double-dot ("A..") on authors_raw so E005 catches redundant initial dot
                dot_span = split_match.group(0).strip()
                extra_dot = "." if len(dot_span) >= 2 else ""
                authors_raw = before_type[: split_match.start()].strip() + extra_dot
                title = before_type[split_match.end() :].strip()
            else:
                title = before_type
    else:
        # Best-effort fallback when [J]/[M] is missing
        parts = re.split(r"[.。]\s+", body, maxsplit=2)
        if len(parts) >= 2:
            authors_raw = parts[0].strip()
            title = parts[1].strip()
            source_raw = parts[2].strip() if len(parts) > 2 else ""
        else:
            title = body

    # Extract DOI, URL, year, volume, issue, pages from source/body
    doi_m = DOI_RE.search(body)
    doi = doi_m.group(1).rstrip(".") if doi_m else None

    url_m = URL_RE.search(body)
    url = url_m.group(1).rstrip(".") if url_m else None

    # Strip DOI/URL before volume/issue/page extraction so "DOI: 10.1109/..." is never misparsed as pages
    source_no_ids = URL_RE.sub("", DOI_RE.sub("", source_raw or body))
    source_no_ids = re.sub(r"\bDOI\s*[:：]?\s*", "", source_no_ids, flags=re.IGNORECASE)

    year_m = YEAR_RE.search(source_no_ids or body)
    year = year_m.group(1) if year_m else None

    volume: str | None = None
    issue: str | None = None
    pages: str | None = None

    vip = VOL_ISSUE_PAGES_RE.search(source_no_ids)
    if vip:
        volume = vip.group(1)
        issue = vip.group(2)
        pages = re.sub(r"\s+", "", vip.group(3))
    else:
        iop = ISSUE_ONLY_PAGES_RE.search(source_no_ids)
        if iop:
            issue = iop.group(1)
            pages = re.sub(r"\s+", "", iop.group(2))
        else:
            # Check for volume(issue) without pages
            vi_only = re.search(
                r"(?:19|20)\d{2}\s*[,，]\s*(\d{1,5})\s*(?:[\(（]\s*([A-Za-z0-9\-/]+)\s*[\)）])?",
                source_no_ids,
            )
            if vi_only:
                volume = vi_only.group(1)
                issue = vi_only.group(2)
            else:
                i_only = re.search(
                    r"(?:19|20)\d{2}\s*[\(（]\s*([A-Za-z0-9\-/]+)\s*[\)）]",
                    source_no_ids,
                )
                if i_only:
                    issue = i_only.group(1)
            p_m = PAGES_ONLY_RE.search(source_no_ids)
            if p_m:
                pages = re.sub(r"\s+", "", p_m.group(1))

    lang = detect_language(f"{authors_raw} {title}")

    return ReferenceItem(
        index=index,
        raw_text=text,
        declared_number=declared_num,
        paragraph_index=paragraph_index,
        language=lang,
        doc_type=doc_type,
        authors_raw=authors_raw,
        title=title,
        source_raw=source_raw,
        year=year,
        volume=volume,
        issue=issue,
        pages=pages,
        doi=doi,
        url=url,
    )


def parse_text_references(text: str) -> list[ReferenceItem]:
    """Parse newline-separated reference entries from plain text."""
    items: list[ReferenceItem] = []
    idx = 1
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or BIB_START_RE.match(stripped):
            continue
        items.append(parse_reference_line(stripped, index=idx))
        idx += 1
    return items


def parse_docx_references(docx_path: str | Path) -> tuple[list[ReferenceItem], list[str]]:
    """Extract reference items (with paragraph indices) and body paragraphs from a Word .docx."""
    doc = Document(str(docx_path))
    paragraphs = doc.paragraphs

    bib_start_idx: int | None = None
    for i, p in enumerate(paragraphs):
        txt = p.text.strip()
        if BIB_START_RE.match(txt):
            bib_start_idx = i
            break

    # Fallback: if no explicit heading, check if the document itself is just a reference list
    if bib_start_idx is None:
        numbered_indices = [
            i for i, p in enumerate(paragraphs) if LEADING_NUM_RE.match(p.text.strip())
        ]
        if numbered_indices and len(numbered_indices) >= max(1, int(0.5 * sum(1 for p in paragraphs if p.text.strip()))):
            refs: list[ReferenceItem] = []
            idx = 1
            for i, p in enumerate(paragraphs):
                txt = p.text.strip()
                if not txt:
                    continue
                refs.append(parse_reference_line(txt, index=idx, paragraph_index=i))
                idx += 1
            return refs, []
        return [], [p.text for p in paragraphs if p.text.strip()]

    body_paragraphs = [
        p.text for p in paragraphs[:bib_start_idx] if p.text.strip()
    ]

    refs = []
    idx = 1
    for i in range(bib_start_idx + 1, len(paragraphs)):
        p = paragraphs[i]
        txt = p.text.strip()
        if not txt:
            continue
        style_name = (p.style.name or "").lower() if p.style else ""
        if BIB_END_RE.match(txt) or (
            ("heading 1" in style_name or "标题 1" in style_name) and not LEADING_NUM_RE.match(txt)
        ):
            break
        refs.append(parse_reference_line(txt, index=idx, paragraph_index=i))
        idx += 1

    return refs, body_paragraphs


def parse_bibtex_file(bib_path: str | Path) -> list[ReferenceItem]:
    """Lightweight dependency-free BibTeX parser converting entries into ReferenceItems."""
    content = Path(bib_path).read_text(encoding="utf-8", errors="replace")
    entry_pattern = re.compile(r"@(\w+)\s*\{\s*([^,]+)\s*,(.*?)\n\s*\}", re.DOTALL)
    field_pattern = re.compile(r"(\w+)\s*=\s*(?:\{((?:[^{}]|\{[^{}]*\})*)\}|\"([^\"]*)\"|(\d+))")

    type_map = {
        "article": "J",
        "inproceedings": "C",
        "conference": "C",
        "book": "M",
        "phdthesis": "D",
        "mastersthesis": "D",
        "techreport": "R",
        "misc": "EB/OL",
        "online": "EB/OL",
        "dataset": "DS/OL",
        "preprint": "PP",
    }

    items: list[ReferenceItem] = []
    for idx, match in enumerate(entry_pattern.finditer(content), start=1):
        entry_type = match.group(1).lower()
        body = match.group(3)
        fields_dict: dict[str, str] = {}
        for fm in field_pattern.finditer(body):
            key = fm.group(1).lower()
            val = fm.group(2) or fm.group(3) or fm.group(4) or ""
            fields_dict[key] = re.sub(r"\s+", " ", val.replace("{", "").replace("}", "")).strip()

        doc_type = type_map.get(entry_type, "Z")
        author = fields_dict.get("author", "")
        title = fields_dict.get("title", "")
        journal = fields_dict.get("journal") or fields_dict.get("booktitle") or fields_dict.get("publisher") or ""
        year = fields_dict.get("year")
        volume = fields_dict.get("volume")
        issue = fields_dict.get("number")
        pages = fields_dict.get("pages")
        doi = fields_dict.get("doi")
        url = fields_dict.get("url")

        # Synthesize a GB-like raw line for unified auditing
        vol_part = ""
        if year:
            vol_part = year
            if volume:
                vol_part += f", {volume}"
            if issue:
                vol_part += f"({issue})"
            if pages:
                vol_part += f": {pages.replace('--', '-')}"
        sep = "//" if doc_type == "C" else ". "
        raw_parts = [f"[{idx}] {author}. {title}[{doc_type}]{sep}{journal}"]
        if vol_part:
            raw_parts.append(f", {vol_part}")
        if doi:
            raw_parts.append(f". DOI: {doi}")
        elif url:
            raw_parts.append(f". {url}")
        raw_text = "".join(raw_parts) + "."

        items.append(
            ReferenceItem(
                index=idx,
                raw_text=raw_text,
                declared_number=idx,
                language=detect_language(f"{author} {title}"),
                doc_type=doc_type,
                authors_raw=author,
                title=title,
                source_raw=f"{journal}, {vol_part}".strip(", "),
                year=year,
                volume=volume,
                issue=issue,
                pages=pages.replace("--", "-") if pages else None,
                doi=doi,
                url=url,
            )
        )
    return items


def extract_intext_citations(body_paragraphs: list[str], max_plausible_ref: int = 500) -> list[int]:
    """Extract ordered in-text numeric citation references such as [1], [2, 4], [3-6]."""
    ordered: list[int] = []
    for para in body_paragraphs:
        for match in INTEXT_BRACKET_RE.finditer(para):
            inner = match.group(1).strip()
            tokens = [t.strip() for t in re.split(r"[,，、]", inner) if t.strip()]
            # Skip mathematical intervals like [0, 1] or [0, 100]
            if any(t == "0" or t.startswith("0-") or t.startswith("0–") for t in tokens):
                continue
            for token in tokens:
                range_m = re.match(r"^(\d+)\s*[-–—~]\s*(\d+)$", token)
                if range_m:
                    lo, hi = int(range_m.group(1)), int(range_m.group(2))
                    if 1 <= lo < hi <= max_plausible_ref and (hi - lo) <= 30:
                        ordered.extend(range(lo, hi + 1))
                elif token.isdigit():
                    num = int(token)
                    if 1 <= num <= max_plausible_ref:
                        ordered.append(num)
    return ordered


def audit_intext_citations(
    references: list[ReferenceItem],
    body_paragraphs: list[str],
) -> InTextCitationReport:
    """Cross-check bibliography numbering against in-text citations."""
    cited_seq = extract_intext_citations(body_paragraphs)
    cited_unique: list[int] = []
    seen_cited: set[int] = set()
    for n in cited_seq:
        if n not in seen_cited:
            seen_cited.add(n)
            cited_unique.append(n)

    bib_nums = [r.declared_number if r.declared_number is not None else r.index for r in references]
    bib_counts = Counter(bib_nums)
    duplicates = sorted(n for n, c in bib_counts.items() if c > 1)
    bib_set = set(bib_nums)

    expected_seq = list(range(1, len(references) + 1))
    non_seq = sorted(set(expected_seq) ^ bib_set) if bib_nums != expected_seq else []

    uncited = sorted(bib_set - seen_cited) if cited_seq else []
    dangling = sorted(seen_cited - bib_set) if cited_seq else []

    out_of_order: list[int] = []
    max_so_far = 0
    for n in cited_unique:
        if n < max_so_far:
            out_of_order.append(n)
        else:
            max_so_far = n

    issues: list[Issue] = []
    if duplicates:
        issues.append(
            Issue(
                code="C001_DUPLICATE_BIB_NUMBER",
                severity=Severity.ERROR,
                clause="GB/T 7714 顺序编码制",
                message=f"文末参考文献存在重复编号：{duplicates}",
                suggestion="检查并重新连续编号，确保每条参考文献编号唯一。",
            )
        )
    if non_seq:
        issues.append(
            Issue(
                code="C002_NON_SEQUENTIAL_BIB_NUMBER",
                severity=Severity.ERROR,
                clause="GB/T 7714 顺序编码制",
                message=f"文末参考文献编号不连续（涉及编号：{non_seq[:10]}）",
                suggestion="请检查是否存在跳号、漏号或编号格式未被识别的条目。",
            )
        )
    if dangling:
        issues.append(
            Issue(
                code="C003_DANGLING_CITATION",
                severity=Severity.ERROR,
                clause="GB/T 7714 正文与文末对应",
                message=f"正文引用了文末不存在的参考文献编号：{dangling}",
                suggestion="补充缺失的文末参考文献条目，或修正正文中的错误引用序号。",
            )
        )
    if uncited:
        issues.append(
            Issue(
                code="C004_UNCITED_REFERENCE",
                severity=Severity.WARNING,
                clause="GB/T 7714 正文与文末对应",
                message=f"文末存在正文未引用的参考文献编号：{uncited}",
                suggestion="确认是否遗漏正文标注，或删除未实际引用的冗余文献。",
            )
        )
    if out_of_order:
        issues.append(
            Issue(
                code="C005_OUT_OF_ORDER_CITATION",
                severity=Severity.WARNING,
                clause="GB/T 7714 顺序编码制",
                message=f"正文首次出现顺序存在倒序引用（编号：{out_of_order[:10]}）",
                suggestion="顺序编码制要求按正文首次出现先后顺序从 [1] 起依次递增编号。",
            )
        )

    return InTextCitationReport(
        cited_numbers=cited_unique,
        bibliography_numbers=bib_nums,
        uncited_references=uncited,
        dangling_citations=dangling,
        duplicate_numbers=duplicates,
        non_sequential_numbers=non_seq,
        out_of_order_first_citations=out_of_order,
        issues=issues,
    )
