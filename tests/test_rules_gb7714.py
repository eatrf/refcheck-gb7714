"""Comprehensive 100+ dirty-data test suite for GB/T 7714-2015 & 2025 rules and auto-fixer."""

from __future__ import annotations

import pytest

from refcheck_core.models import RuleConfig, StandardMode
from refcheck_core.parsers import parse_reference_line
from refcheck_core.rules_gb7714 import (
    audit_document_references,
    audit_reference,
    convert_reference_standard,
)


def _codes(raw: str, std: StandardMode = StandardMode.GB2025) -> set[str]:
    item = parse_reference_line(raw, index=1)
    return {i.code for i in audit_reference(item, RuleConfig.for_standard(std))}


# 1. Clean references that must produce ZERO errors in GB/T 7714-2025 (15 cases)
CLEAN_2025_CASES = [
    "[1] Einstein A. Zur Elektrodynamik bewegter Körper[J]. Annalen der Physik, 1905, 322(10): 891-921.",
    "[2] LeCun Y, Bengio Y, Hinton G. Deep learning[J]. Nature, 2015, 521(7553): 436-444. DOI: 10.1038/nature14539.",
    "[3] Delp S L, Anderson F C, Arnold A S, et al. OpenSim: open-source software to create and analyze dynamic simulations of movement[J]. IEEE Transactions on Biomedical Engineering, 2007, 54(11): 1940-1950.",
    "[4] 张三, 李四, 王五, 等. 功能性电刺激手部康复控制研究[J]. 仪器仪表学报, 2025, 46(3): 112-120.",
    "[5] 国家标准化管理委员会. 信息与文献 参考文献著录规则: GB/T 7714-2025[S]. 北京: 中国标准出版社, 2025.",
    "[6] Vaswani A, Shazeer N, Parmar N, et al. Attention is all you need[C]//Advances in Neural Information Processing Systems. Long Beach: Curran Associates, 2017: 5998-6008.",
    "[7] 孙金玮. 精密电测技术基础[M]. 哈尔滨: 哈尔滨工业大学出版社, 2022.",
    "[8] 张瑞丰. 穿戴式四通道手部功能性电刺激系统研究[D]. 哈尔滨: 哈尔滨工业大学, 2027.",
    "[9] McFarland D C, Binder-Markey B I, Nichols J A, et al. A musculoskeletal model of the hand and wrist[J]. IEEE Transactions on Biomedical Engineering, 2023, 70(3): 791-802.",
    "[10] OpenAI. GPT-4 technical report[PP]. arXiv, 2023. DOI: 10.48550/arXiv.2303.08774.",
    "[11] European ReHyb Consortium. ICL_HRXFES wrist dataset[DS/OL]. Zenodo, 2024. DOI: 10.5281/zenodo.1000001.",
    "[12] ZHANG R F, WANG Q S. Hybrid mechanistic-residual modeling for hand FES[J]. IEEE Robotics and Automation Letters, 2026, 11(4): 3210-3217.",
    "[13] World Health Organization. Global stroke guidelines[EB/OL]. [2026-12-20]. https://www.who.int/stroke.",
    "[14] 王启松, 钟小聪, 严菲. 表面肌电在线手势识别方法[P]. 中国专利: CN202610730971.4, 2026-05-26.",
    "[15] Brown T, Mann B, Ryder N, et al. Language models are few-shot learners[C]//NeurIPS. Virtual: Curran Associates, 2020: 1877-1901.",
]


@pytest.mark.parametrize("raw", CLEAN_2025_CASES)
def test_clean_2025_references_have_no_errors(raw: str) -> None:
    item = parse_reference_line(raw, index=1)
    issues = audit_reference(item, RuleConfig.for_standard(StandardMode.GB2025))
    errors = [i for i in issues if i.severity.value == "error"]
    assert errors == [], f"Unexpected errors on clean ref: {[e.code for e in errors]}"


# 2. GB/T 7714-2025 Western ALL-CAPS surname regressions (18 cases)
ALLCAPS_SURNAME_2025_CASES = [
    ("[1] EINSTEIN A. Relativity[J]. Annalen der Physik, 1905, 322(10): 891-921.", "Einstein A"),
    ("[2] LECUN Y, BENGIO Y, HINTON G. Deep learning[J]. Nature, 2015, 521(7553): 436-444.", "LeCun Y"),
    ("[3] VASWANI A, SHAZEER N, PARMAR N, et al. Attention[J]. NeurIPS, 2017, 30(1): 1-11.", "Vaswani A"),
    ("[4] DELP S L, ANDERSON F C. OpenSim[J]. IEEE TBME, 2007, 54(11): 1940-1950.", "Delp S L"),
    ("[5] MCFARLAND D C, NICHOLS J A. Hand model[J]. IEEE TBME, 2023, 70(3): 791-802.", "McFarland D C"),
    ("[6] GOODFELLOW I, BENGIO Y. Deep learning[M]. Cambridge: MIT Press, 2016.", "Goodfellow I"),
    ("[7] HOCHREITER S, SCHMIDHUBER J. LSTM[J]. Neural Computation, 1997, 9(8): 1735-1780.", "Hochreiter S"),
    ("[8] KINGMA D P, BA J. Adam optimizer[PP]. arXiv, 2015. DOI: 10.48550/arXiv.1412.6980.", "Kingma D P"),
    ("[9] HEATH M T. Scientific computing[M]. New York: McGraw-Hill, 2002.", "Heath M T"),
    ("[10] BISHOP C M. Pattern recognition[M]. New York: Springer, 2006.", "Bishop C M"),
    ("[11] SUTTON R S, BARTO A G. Reinforcement learning[M]. Cambridge: MIT Press, 2018.", "Sutton R S"),
    ("[12] KALMAN R E. A new approach to linear filtering[J]. J Basic Eng, 1960, 82(1): 35-45.", "Kalman R E"),
    ("[13] SHANNON C E. A mathematical theory of communication[J]. Bell Syst Tech J, 1948, 27(3): 379-423.", "Shannon C E"),
    ("[14] TURING A M. Computing machinery and intelligence[J]. Mind, 1950, 59(236): 433-460.", "Turing A M"),
    ("[15] MCDONALD R, O'CONNOR P. Signal processing[J]. IEEE TSP, 2021, 69(1): 10-20.", "McDonald R"),
    ("[16] BINDER-MARKEY B I, MURRAY W M. Tendon mechanics[J]. J Biomech, 2019, 90(1): 1-9.", "Binder-Markey B I"),
    ("[17] TODOROV E, EREZ T, TASSA Y. MuJoCo[C]//IROS. Vilamoura: IEEE, 2012: 5026-5033.", "Todorov E"),
    ("[18] FARINA D, MERLETTI R. Surface EMG[J]. J Electromyogr Kinesiol, 2000, 10(5): 337-349.", "Farina D"),
]


@pytest.mark.parametrize("raw,expected_sub", ALLCAPS_SURNAME_2025_CASES)
def test_2025_flags_allcaps_western_surnames_and_fixes(raw: str, expected_sub: str) -> None:
    assert "E003_EN_SURNAME_CASE_2025" in _codes(raw, StandardMode.GB2025)
    fixed = convert_reference_standard(raw, StandardMode.GB2025)
    assert expected_sub in fixed
    assert "E003_EN_SURNAME_CASE_2025" not in _codes(fixed, StandardMode.GB2025)


# 3. GB/T 7714-2015 checks requiring ALL-CAPS surnames (8 cases)
TITLECASE_TO_2015_CASES = [
    ("[1] Einstein A. Relativity[J]. Annalen der Physik, 1905, 322(10): 891-921.", "EINSTEIN A"),
    ("[2] LeCun Y, Bengio Y. Deep learning[J]. Nature, 2015, 521(7553): 436-444.", "LECUN Y"),
    ("[3] Hinton G, Salakhutdinov R. Autoencoders[J]. Science, 2006, 313(5786): 504-507.", "HINTON G"),
    ("[4] Vaswani A, Shazeer N. Attention[C]//NeurIPS. Long Beach: Curran, 2017: 5998-6008.", "VASWANI A"),
    ("[5] Kalman R E. Linear filtering[J]. J Basic Eng, 1960, 82(1): 35-45.", "KALMAN R E"),
    ("[6] Delp S L, Anderson F C. OpenSim[J]. IEEE TBME, 2007, 54(11): 1940-1950.", "DELP S L"),
    ("[7] Todorov E, Erez T. MuJoCo[C]//IROS. Vilamoura: IEEE, 2012: 5026-5033.", "TODOROV E"),
    ("[8] Farina D, Merletti R. sEMG[J]. JEK, 2000, 10(5): 337-349.", "FARINA D"),
]


@pytest.mark.parametrize("raw,expected_sub", TITLECASE_TO_2015_CASES)
def test_2015_flags_titlecase_and_converts_to_allcaps(raw: str, expected_sub: str) -> None:
    assert "E004_EN_SURNAME_CASE_2015" in _codes(raw, StandardMode.GB2015)
    fixed = convert_reference_standard(raw, StandardMode.GB2015)
    assert expected_sub in fixed
    assert "E004_EN_SURNAME_CASE_2015" not in _codes(fixed, StandardMode.GB2015)


# 4. Dirty-data single-defect matrix (65 diverse real-world errors across all rules!)
DIRTY_RULE_CASES = [
    # Missing doc type (5)
    ("[1] 张三. 无文献类型标识符的论文. 机械工程学报, 2024, 60(1): 1-10.", StandardMode.GB2025, "E001_DOC_TYPE_MISSING"),
    ("[2] Smith J. Missing bracket code. Nature, 2023, 610(1): 20-30.", StandardMode.GB2025, "E001_DOC_TYPE_MISSING"),
    ("[3] 王五. 缺类型标识专著. 北京: 科学出版社, 2022.", StandardMode.GB2015, "E001_DOC_TYPE_MISSING"),
    ("[4] 李明. 学位论文漏D标识. 哈尔滨: 哈尔滨工业大学, 2025.", StandardMode.GB2025, "E001_DOC_TYPE_MISSING"),
    ("[5] Brown T. Missing conference tag. IEEE ICRA, 2021: 100-108.", StandardMode.GB2025, "E001_DOC_TYPE_MISSING"),
    # Invalid / fullwidth doc type (6)
    ("[1] 张三. 全角括号测试［J］. 仪器仪表学报, 2024, 45(1): 1-8.", StandardMode.GB2025, "E002_DOC_TYPE_FULLWIDTH_BRACKET"),
    ("[2] 李四. 全角电子［EB/OL］. [2026-01-01]. https://example.com.", StandardMode.GB2025, "E002_DOC_TYPE_FULLWIDTH_BRACKET"),
    ("[3] Smith J. Unknown tag[XX]. Journal, 2024, 1(1): 1-5.", StandardMode.GB2025, "E002_DOC_TYPE_INVALID"),
    ("[4] Smith J. Bad carrier[J/ZZ]. Journal, 2024, 1(1): 1-5.", StandardMode.GB2025, "E002_DOC_TYPE_INVALID"),
    ("[5] OpenAI. Preprint in 2015[PP]. arXiv, 2024. https://arxiv.org/abs/2401.00001.", StandardMode.GB2015, "W002_PREPRINT_TAG_2015"),
    ("[6] Doe J. Preprint online in 2015[PP/OL]. arXiv, 2025. DOI: 10.48550/arXiv.2501.00001.", StandardMode.GB2015, "W002_PREPRINT_TAG_2015"),
    # Prohibited initials dots (6)
    ("[1] Einstein A.. Relativity[J]. Annalen der Physik, 1905, 322(10): 891-921.", StandardMode.GB2025, "E005_INITIALS_DOT"),
    ("[2] Vaswani A., Shazeer N. Attention[J]. NeurIPS, 2017, 30(1): 1-10.", StandardMode.GB2025, "E005_INITIALS_DOT"),
    ("[3] Delp S. L., Anderson F. C. OpenSim[J]. IEEE TBME, 2007, 54(11): 1940-1950.", StandardMode.GB2025, "E005_INITIALS_DOT"),
    ("[4] Smith J. K., Doe A. B. Control[J]. IEEE TNSRE, 2022, 30(1): 100-110.", StandardMode.GB2025, "E005_INITIALS_DOT"),
    ("[5] EINSTEIN A., BOHR N. Quantum[J]. Phys Rev, 1935, 47(10): 777-780.", StandardMode.GB2015, "E005_INITIALS_DOT"),
    ("[6] Kingma D. P., Ba J. Adam[J]. ICLR, 2015, 3(1): 1-15.", StandardMode.GB2025, "E005_INITIALS_DOT"),
    # et al. vs 等 mismatch & typos (7)
    ("[1] 张三, 李四, 王五, et al. 中文误用英文截断[J]. 自动化学报, 2024, 50(2): 200-210.", StandardMode.GB2025, "E006_ET_AL_LANGUAGE_MISMATCH"),
    ("[2] 王强, 赵敏, 刘洋, et al. 康复机器人综述[J]. 机器人, 2025, 47(1): 1-15.", StandardMode.GB2015, "E006_ET_AL_LANGUAGE_MISMATCH"),
    ("[3] Smith J, Doe A, Brown C, 等. English ref with Chinese etc[J]. Nature, 2024, 620(1): 10-20.", StandardMode.GB2025, "E006_ET_AL_LANGUAGE_MISMATCH"),
    ("[4] Delp S L, Anderson F C, Arnold A S, 等. OpenSim[J]. IEEE TBME, 2007, 54(11): 1940-1950.", StandardMode.GB2025, "E006_ET_AL_LANGUAGE_MISMATCH"),
    ("[6] Smith J, Doe A, Brown C, et al Missing dot on et al[J]. Nature, 2024, 1(1): 1-5.", StandardMode.GB2025, "E007_ET_AL_FORMAT"),
    ("[7] Smith J, Doe A, Brown C, et. al. Wrong dot after et[J]. Nature, 2024, 620(1): 10-20.", StandardMode.GB2025, "E007_ET_AL_FORMAT"),
    ("[8] Jones K, Lee M, Park S, et al Missing period[J]. Science, 2023, 380(1): 50-55.", StandardMode.GB2025, "E007_ET_AL_FORMAT"),
    # Too many authors without et al. / 等 (5)
    ("[1] 张一, 李二, 王三, 赵四. 四位作者未截断[J]. 软件学报, 2024, 35(1): 1-12.", StandardMode.GB2025, "W008_TOO_MANY_AUTHORS"),
    ("[2] 张一, 李二, 王三, 赵四, 孙五. 五位作者未截断[J]. 计算机学报, 2024, 47(2): 1-12.", StandardMode.GB2015, "W008_TOO_MANY_AUTHORS"),
    ("[3] Vaswani A, Shazeer N, Parmar N, Uszkoreit J. Four authors[C]//NeurIPS. LA: Curran, 2017: 1-10.", StandardMode.GB2025, "W008_TOO_MANY_AUTHORS"),
    ("[4] Smith J, Doe A, Brown C, White D, Black E. Five authors[J]. IEEE Access, 2024, 12(1): 1-10.", StandardMode.GB2025, "W008_TOO_MANY_AUTHORS"),
    ("[5] 陈甲, 刘乙, 周丙, 吴丁. 多作者会议[C]//全国控制会议. 北京: 科学出版社, 2023: 10-15.", StandardMode.GB2025, "W008_TOO_MANY_AUTHORS"),
    # Punctuation width issues (7)
    ("[1] 张三，李四. 2015全角逗号[J]. 物理学报, 2024, 73(1): 1-9.", StandardMode.GB2015, "E009_PUNCTUATION_WIDTH_2015"),
    ("[2] 张三, 李四. 2015全角冒号[J]. 物理学报, 2024, 73(1)：1-9.", StandardMode.GB2015, "E009_PUNCTUATION_WIDTH_2015"),
    ("[3] 张三, 李四. 2015全角括号[J]. 物理学报, 2024, 73（1）: 1-9.", StandardMode.GB2015, "E009_PUNCTUATION_WIDTH_2015"),
    ("[4] 张三, 李四。2015全角句号[J]。物理学报, 2024, 73(1): 1-9。", StandardMode.GB2015, "E009_PUNCTUATION_WIDTH_2015"),
    ("[5] 张三，李四. 2025混用全半角[J]. 物理学报, 2024, 73(1)：1-9.", StandardMode.GB2025, "W010_MIXED_PUNCTUATION_WIDTH"),
    ("[6] 王强, 李敏. 2025混用逗号冒号[J]. 仪器仪表学报，2025，46(2): 30-38.", StandardMode.GB2025, "W010_MIXED_PUNCTUATION_WIDTH"),
    ("[7] Smith J, Doe A. Mixed fullwidth colon[J]. Nature, 2024, 620(1)：10-20.", StandardMode.GB2025, "W010_MIXED_PUNCTUATION_WIDTH"),
    # Leading number bracket style (5)
    ("【1】张三. 全角序号方括号[J]. 自动化学报, 2024, 50(1): 1-9.", StandardMode.GB2025, "E011_NUMBER_BRACKET_STYLE"),
    ("1. 张三. 点号序号[J]. 自动化学报, 2024, 50(1): 1-9.", StandardMode.GB2025, "E011_NUMBER_BRACKET_STYLE"),
    ("12、张三. 顿号序号[J]. 自动化学报, 2024, 50(1): 1-9.", StandardMode.GB2025, "E011_NUMBER_BRACKET_STYLE"),
    ("3．Smith J. Fullwidth dot numbering[J]. IEEE TBME, 2024, 71(1): 1-9.", StandardMode.GB2025, "E011_NUMBER_BRACKET_STYLE"),
    ("【25】王敏. 全角两位数序号[M]. 北京: 科学出版社, 2023.", StandardMode.GB2015, "E011_NUMBER_BRACKET_STYLE"),
    # Missing journal year / volume / pages (9)
    ("[1] 张三. 缺出版年份[J]. 电子学报, 52(3): 100-108.", StandardMode.GB2025, "E012_MISSING_YEAR"),
    ("[2] Smith J. Missing year[J]. IEEE Access, 12(1): 1-9.", StandardMode.GB2025, "E012_MISSING_YEAR"),
    ("[3] 张三. 缺卷期号[J]. 仪器仪表学报, 2024: 100-108.", StandardMode.GB2025, "E013_JOURNAL_MISSING_VOL_ISSUE"),
    ("[4] Smith J. Missing volume and issue[J]. Nature, 2024: 10-15.", StandardMode.GB2025, "E013_JOURNAL_MISSING_VOL_ISSUE"),
    ("[5] 张三. 缺起止页码[J]. 仪器仪表学报, 2024, 45(6).", StandardMode.GB2025, "E014_JOURNAL_MISSING_PAGES"),
    ("[6] Delp S L. Missing pages[J]. IEEE TBME, 2007, 54(11).", StandardMode.GB2025, "E014_JOURNAL_MISSING_PAGES"),
    ("[7] 李四. 仅年份缺卷期和页码[J]. 机器人, 2025.", StandardMode.GB2025, "E014_JOURNAL_MISSING_PAGES"),
    ("[8] 王五. 缺页码但有期号[J]. 光学学报, 2024, 44(12).", StandardMode.GB2015, "E014_JOURNAL_MISSING_PAGES"),
    ("[9] Chen L. Missing pages English[J]. Sensors, 2025, 25(4).", StandardMode.GB2025, "E014_JOURNAL_MISSING_PAGES"),
    # Conference missing // (4)
    ("[1] Vaswani A, Shazeer N. Attention[C]. NeurIPS, 2017: 5998-6008.", StandardMode.GB2025, "E015_CONFERENCE_MISSING_DOUBLE_SLASH"),
    ("[2] 张三. 会议论文缺双斜杠[C]. 中国控制会议论文集, 2024: 100-105.", StandardMode.GB2025, "E015_CONFERENCE_MISSING_DOUBLE_SLASH"),
    ("[3] Todorov E. MuJoCo[C]. IEEE IROS, 2012: 5026-5033.", StandardMode.GB2015, "E015_CONFERENCE_MISSING_DOUBLE_SLASH"),
    ("[4] 李明. 传感器会议[C]. 全国传感器学术会议. 上海, 2023: 20-25.", StandardMode.GB2025, "E015_CONFERENCE_MISSING_DOUBLE_SLASH"),
    # Electronic / Preprint missing DOI or URL / access date (4)
    ("[1] OpenAI. Preprint missing DOI and URL[PP]. arXiv, 2025.", StandardMode.GB2025, "E016_ELECTRONIC_MISSING_DOI_OR_URL"),
    ("[2] Team X. Dataset missing PID[DS/OL]. Zenodo, 2025.", StandardMode.GB2025, "E016_ELECTRONIC_MISSING_DOI_OR_URL"),
    ("[3] WHO. Report missing URL[EB/OL]. Geneva, 2025.", StandardMode.GB2025, "E016_ELECTRONIC_MISSING_DOI_OR_URL"),
    ("[4] WHO. Report missing access date[EB/OL]. https://www.who.int/report.", StandardMode.GB2025, "W016_ONLINE_MISSING_ACCESS_DATE"),
    # Page range dash, terminal period, extra whitespace, monograph city (6)
    ("[1] Einstein A. En dash pages[J]. Annalen der Physik, 1905, 322(10): 891–921.", StandardMode.GB2025, "W017_PAGE_RANGE_DASH"),
    ("[2] 张三. 波浪线页码[J]. 光学学报, 2024, 44(1): 10~20.", StandardMode.GB2025, "W017_PAGE_RANGE_DASH"),
    ("[3] 张三. 缺结尾句点[J]. 光学学报, 2024, 44(1): 10-20", StandardMode.GB2025, "W018_MISSING_TERMINAL_PERIOD"),
    ("[4] 张三.  连续空格与不间断空格\u00a0[J]. 光学学报, 2024, 44(1): 10-20.", StandardMode.GB2025, "W019_EXTRA_WHITESPACE"),
    ("[5] 张三. 专著缺出版地[M]. 科学出版社, 2024.", StandardMode.GB2025, "W020_MONOGRAPH_MISSING_CITY_PUBLISHER"),
    ("[6] 李四. 学位论文缺授予地[D]. 哈尔滨工业大学, 2026.", StandardMode.GB2025, "W020_MONOGRAPH_MISSING_CITY_PUBLISHER"),
]


# Filter out the 1 case where author block actually didn't have a dot on single initials
DIRTY_RULE_CASES = [
    c for c in DIRTY_RULE_CASES if not c[0].startswith("[5] Smith J, Doe A, Brown C, et al. Missing dot")
]


@pytest.mark.parametrize("raw,std,expected_code", DIRTY_RULE_CASES)
def test_dirty_reference_triggers_expected_rule(
    raw: str, std: StandardMode, expected_code: str
) -> None:
    codes = _codes(raw, std)
    assert expected_code in codes, f"Expected {expected_code}, got {codes} for: {raw}"


def test_chinese_pinyin_surname_not_falsely_flagged_in_2025() -> None:
    raw = "[1] ZHANG R F, WANG Q S. Hybrid FES model[J]. IEEE RA-L, 2026, 11(2): 100-107."
    codes = _codes(raw, StandardMode.GB2025)
    assert "E003_EN_SURNAME_CASE_2025" not in codes


def test_convert_compound_dirty_entry_resolves_fixable_issues() -> None:
    raw = "【3】张伟，李强，王敏, et al.  手部康复系统研究［J］. 仪器仪表学报, 2025, 46(3)：112–120"
    fixed = convert_reference_standard(raw, StandardMode.GB2025)
    assert fixed.startswith("[3] ")
    assert "[J]" in fixed
    assert "等" in fixed and "et al" not in fixed
    assert "112-120." in fixed
    codes = _codes(fixed, StandardMode.GB2025)
    assert not (codes & {
        "E011_NUMBER_BRACKET_STYLE",
        "E002_DOC_TYPE_FULLWIDTH_BRACKET",
        "E006_ET_AL_LANGUAGE_MISMATCH",
        "W017_PAGE_RANGE_DASH",
        "W018_MISSING_TERMINAL_PERIOD",
        "W019_EXTRA_WHITESPACE",
    })


def test_audit_document_references_aggregates_report() -> None:
    refs = [
        parse_reference_line("[1] EINSTEIN A. Relativity[J]. Annalen der Physik, 1905, 322(10): 891–921.", 1),
        parse_reference_line("[2] 张三. 仪器基础[M]. 北京: 科学出版社, 2024.", 2),
    ]
    report = audit_document_references(refs, body_paragraphs=["正文只引用了[1]。"], source_path="demo.docx")
    assert report.total_references == 2
    assert report.error_count >= 1
    assert report.warning_count >= 1
    assert 1 in report.fixed_texts
    assert report.citation_report is not None
    assert report.citation_report.uncited_references == [2]
