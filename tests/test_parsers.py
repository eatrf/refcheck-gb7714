"""Tests for .docx, .bib, plain text parsers, and in-text citation cross-checking."""

from __future__ import annotations

from pathlib import Path

from docx import Document

from refcheck_core.parsers import (
    audit_intext_citations,
    extract_intext_citations,
    parse_bibtex_file,
    parse_docx_references,
    parse_reference_line,
    parse_text_references,
)


def test_parse_english_journal_with_doi() -> None:
    line = "[2] LeCun Y, Bengio Y, Hinton G. Deep learning[J]. Nature, 2015, 521(7553): 436-444. DOI: 10.1038/nature14539."
    item = parse_reference_line(line, index=2)
    assert item.declared_number == 2
    assert item.language == "en"
    assert item.doc_type == "J"
    assert item.year == "2015"
    assert item.volume == "521"
    assert item.issue == "7553"
    assert item.pages == "436-444"
    assert item.doi == "10.1038/nature14539"


def test_parse_chinese_journal_fullwidth_number() -> None:
    line = "【3】张伟，李强，王敏，等。基于多模态反馈的手部功能性电刺激康复系统研究[J]。仪器仪表学报，2025，46(3)：112-120。"
    item = parse_reference_line(line, index=3)
    assert item.declared_number == 3
    assert item.language == "zh"
    assert item.doc_type == "J"
    assert item.year == "2025"
    assert item.volume == "46"
    assert item.issue == "3"
    assert item.pages == "112-120"


def test_parse_text_skips_heading() -> None:
    text = """参考文献
    [1] 张三. 标题一[J]. 某期刊, 2024, 10(2): 1-10.
    [2] 李四. 标题二[M]. 北京: 科学出版社, 2023.
    """
    items = parse_text_references(text)
    assert len(items) == 2
    assert items[0].declared_number == 1
    assert items[1].doc_type == "M"


def test_extract_intext_citations_ranges_and_ignores_years() -> None:
    paras = [
        "引言中首次引用经典文献[1]，随后结合多篇综述[2, 4-6]及年份说明[2025]。",
        "讨论部分再次引用[3]与范围[7–9]，不含零值区间[0, 1]。",
    ]
    seq = extract_intext_citations(paras)
    assert seq == [1, 2, 4, 5, 6, 3, 7, 8, 9]


def test_audit_intext_citations_detects_all_anomalies() -> None:
    refs = parse_text_references(
        "\n".join(
            [
                "[1] A. T1[J]. J, 2020, 1(1): 1-2.",
                "[2] B. T2[J]. J, 2020, 1(1): 3-4.",
                "[2] C. T3[J]. J, 2020, 1(1): 5-6.",
                "[4] D. T4[J]. J, 2020, 1(1): 7-8.",
            ]
        )
    )
    body = ["正文引用了[1]、[4]、[2]，并错误引用了不存在的[9]。"]
    report = audit_intext_citations(refs, body)
    codes = {i.code for i in report.issues}
    assert "C001_DUPLICATE_BIB_NUMBER" in codes
    assert "C002_NON_SEQUENTIAL_BIB_NUMBER" in codes
    assert "C003_DANGLING_CITATION" in codes
    assert "C005_OUT_OF_ORDER_CITATION" in codes
    assert report.dangling_citations == [9]
    assert report.duplicate_numbers == [2]


def test_parse_docx_references_with_body_and_acknowledgments(tmp_path: Path) -> None:
    doc = Document()
    doc.add_heading("第一章 绪论", level=1)
    doc.add_paragraph("国内外学者开展了广泛研究[1-2]。")
    doc.add_heading("参 考 文 献", level=1)
    doc.add_paragraph("[1] Einstein A. On electrodynamics[J]. Annalen der Physik, 1905, 322(10): 891-921.")
    doc.add_paragraph("[2] 张三. 仪器工程基础[M]. 北京: 高等教育出版社, 2024.")
    doc.add_heading("致谢", level=1)
    doc.add_paragraph("感谢导师指导。")

    p = tmp_path / "sample_thesis.docx"
    doc.save(str(p))

    refs, body = parse_docx_references(p)
    assert len(refs) == 2
    assert len(body) == 2
    assert refs[0].paragraph_index is not None
    assert refs[1].paragraph_index == refs[0].paragraph_index + 1


def test_parse_bibtex_file(tmp_path: Path) -> None:
    bib = tmp_path / "refs.bib"
    bib.write_text(
        """@article{lecun2015deep,
  author = {LeCun, Yann and Bengio, Yoshua and Hinton, Geoffrey},
  title = {Deep learning},
  journal = {Nature},
  year = {2015},
  volume = {521},
  number = {7553},
  pages = {436--444},
  doi = {10.1038/nature14539}
}
""",
        encoding="utf-8",
    )
    items = parse_bibtex_file(bib)
    assert len(items) == 1
    assert items[0].doc_type == "J"
    assert items[0].doi == "10.1038/nature14539"
    assert items[0].pages == "436-444"
