"""GB/T 7714-2015 & GB/T 7714-2025 dual-standard rule engine and deterministic auto-fixer."""

from __future__ import annotations

import re

from refcheck_core.models import (
    CheckReport,
    Issue,
    ReferenceItem,
    RuleConfig,
    Severity,
    StandardMode,
)
from refcheck_core.parsers import (
    DOI_RE,
    URL_RE,
    audit_intext_citations,
    parse_reference_line,
)

# Valid GB/T 7714 document type codes
VALID_BASE_TYPES_2015 = {"M", "C", "G", "N", "J", "D", "R", "S", "P", "DB", "CP", "EB", "A", "Z", "CM", "DS", "MT", "OL"}
VALID_BASE_TYPES_2025 = VALID_BASE_TYPES_2015 | {"PP"}  # GB/T 7714-2025 adds Preprint [PP]
VALID_CARRIERS = {"MT", "DK", "CD", "OL"}

# Known special mixed-case Western surnames preserved when converting from ALL-CAPS -> 2025 Title Case
KNOWN_MIXED_SURNAMES: dict[str, str] = {
    "LECUN": "LeCun",
    "MACDONALD": "MacDonald",
    "MCDONALD": "McDonald",
    "MCFARLAND": "McFarland",
    "MCKINNEY": "McKinney",
    "DEJONG": "DeJong",
    "VANDER": "van der",
    "VON": "von",
    "DELA": "de la",
    "O'CONNOR": "O'Connor",
}

# Match English author token: SURNAME + initials, e.g., "EINSTEIN A" or "Einstein A B" or "LeCun Y"
EN_AUTHOR_ALLCAPS_RE = re.compile(
    r"(?<![A-Za-z])([A-Z]{3,}(?:[-'][A-Z]{2,})?)(\s+[A-Z](?:\.|\b)(?:\s+[A-Z](?:\.|\b))*)"
)
EN_AUTHOR_TITLECASE_RE = re.compile(
    r"(?<![A-Za-z])([A-Z][A-Za-z]*[a-z][A-Za-z]*(?:[-'][A-Za-z]+)?)(\s+[A-Z](?:\.|\b)(?:\s+[A-Z](?:\.|\b))*)"
)

# Detect initials with trailing dots like "Einstein A." or "Delp S. L." or "Vaswani A.,"
INITIAL_DOT_RE = re.compile(r"(?:[A-Za-z]{2,}\s+|(?<=\s))([A-Z])\.(?=\s*(?:[,，.]|\s+[A-Z]\.?|\s+et\b|$))")

# Detect Chinese Pinyin surname + given initials (e.g., "ZHANG R F" or "LI J N") so we don't misclassify Pinyin in 2025!
# Note: Under GB/T 7714-2025, Chinese authors in English papers follow GB/T 28039 (surname uppercase or title case per journal),
# while clearly Western 4+ letter surnames (EINSTEIN, HINTON, BENGIO, VASWANI, DELP, HEATH, etc.) must be Title Case.
COMMON_PINYIN_SURNAMES = {
    "ZHANG", "WANG", "LI", "ZHAO", "LIU", "CHEN", "YANG", "HUANG", "ZHOU", "WU",
    "XU", "SUN", "MA", "ZHU", "HU", "GUO", "HE", "LIN", "GAO", "LUO",
    "ZHENG", "LIANG", "XIE", "SONG", "TANG", "HAN", "FENG", "YU", "DONG", "XIAO",
    "CHENG", "CAO", "YUAN", "DENG", "FU", "SHEN", "ZENG", "PENG", "LV", "SU",
    "LU", "JIANG", "CAI", "JIA", "DING", "WEI", "XUE", "YE", "YAN", "PAN",
    "DU", "DAI", "XIA", "ZHONG", "TIAN", "REN", "FAN", "FANG", "SHI", "YAO",
    "TAN", "SHENG", "ZOU", "XIONG", "JIN", "HAO", "KONG", "BAI", "CUI", "KANG",
    "MAO", "QIU", "QIN", "GU", "HOU", "SHAO", "MENG", "LONG", "WAN", "DUAN",
    "LEI", "QIAN", "YIN", "YI", "CHANG", "QIAO", "WEN", "NI", "ZHUANG",
}

ACCESS_DATE_RE = re.compile(r"\[\s*(?:19|20)\d{2}-\d{2}-\d{2}\s*\]")
FULLWIDTH_PUNCT_RE = re.compile(r"[，：；（）【】［］。]")
BAD_ET_AL_RE = re.compile(r"\b(?:et\.?\s+al(?!\.)|et\.\s*al\.)", re.IGNORECASE)
PAGE_BAD_DASH_RE = re.compile(r"([:：]\s*[A-Za-z]?\d+)\s*([–—~～])\s*([A-Za-z]?\d+)")


def _smart_title_surname(surname_upper: str) -> str:
    """Convert an ALL-CAPS Western surname to proper GB/T 7714-2025 Title Case."""
    if surname_upper in KNOWN_MIXED_SURNAMES:
        return KNOWN_MIXED_SURNAMES[surname_upper]
    if "-" in surname_upper:
        return "-".join(_smart_title_surname(part) for part in surname_upper.split("-"))
    if "'" in surname_upper:
        parts = surname_upper.split("'")
        return "'".join(p.capitalize() for p in parts)
    if surname_upper.startswith("MC") and len(surname_upper) >= 4:
        return "Mc" + surname_upper[2:].capitalize()
    return surname_upper.capitalize()


def _is_valid_doc_type(code: str, std: StandardMode) -> bool:
    allowed = VALID_BASE_TYPES_2025 if std == StandardMode.GB2025 else VALID_BASE_TYPES_2015
    if "/" in code:
        parts = code.split("/")
        return len(parts) == 2 and parts[0] in allowed and parts[1] in VALID_CARRIERS
    return code in allowed


def _split_authors(authors_raw: str) -> list[str]:
    if not authors_raw.strip():
        return []
    parts = [p.strip() for p in re.split(r"[,，、;；]", authors_raw) if p.strip()]
    return [p for p in parts if not re.match(r"^(?:等|et\.?\s*al\.?)$", p, re.IGNORECASE)]


def audit_reference(ref: ReferenceItem, config: RuleConfig | None = None) -> list[Issue]:
    """Run all applicable GB/T 7714-2015/2025 rules on a single ReferenceItem."""
    cfg = config or RuleConfig.for_standard(StandardMode.GB2025)
    issues: list[Issue] = []
    raw = ref.raw_text

    def add(
        code: str,
        severity: Severity,
        clause: str,
        message: str,
        suggestion: str = "",
        auto_fixable: bool = False,
    ) -> None:
        issues.append(
            Issue(
                code=code,
                severity=severity,
                clause=clause,
                message=message,
                suggestion=suggestion,
                auto_fixable=auto_fixable,
                ref_index=ref.index,
            )
        )

    # 1. Leading numbering style check
    if re.match(r"^\s*【\d+】", raw) or re.match(r"^\s*\d+\s*[.、．]\s*", raw):
        add(
            "E011_NUMBER_BRACKET_STYLE",
            Severity.ERROR,
            f"GB/T 7714-{cfg.standard.value} 顺序编码制",
            "参考文献序号未使用半角方括号格式（如 [1]）",
            f"建议统一修改为 [{ref.declared_number or ref.index}] 开头。",
            auto_fixable=True,
        )

    # 2. Extra / non-breaking whitespace
    if "\u00a0" in raw or "\t" in raw or "  " in raw:
        add(
            "W019_EXTRA_WHITESPACE",
            Severity.WARNING,
            f"GB/T 7714-{cfg.standard.value} 排版规范",
            "条目中包含连续空格、制表符或不间断空格（NBSP）",
            "清洗多余空白字符，统一为单个半角空格。",
            auto_fixable=True,
        )

    # 3. Document type marker check
    if not ref.doc_type:
        add(
            "E001_DOC_TYPE_MISSING",
            Severity.ERROR,
            f"GB/T 7714-{cfg.standard.value} 附录 B",
            "缺少文献类型标识符（如 [J]、[M]、[C]、[D]、[EB/OL]）",
            "请根据文献类型在题名后补充标准标识符，例如期刊文章加 [J]、预印本加 [PP]。",
        )
    else:
        if "［" in raw or "］" in raw:
            add(
                "E002_DOC_TYPE_FULLWIDTH_BRACKET",
                Severity.ERROR,
                f"GB/T 7714-{cfg.standard.value} 标点规范",
                f"文献类型标识符 [{ref.doc_type}] 使用了全角方括号［］",
                f"将全角方括号改为半角 [{ref.doc_type}]。",
                auto_fixable=True,
            )
        if not _is_valid_doc_type(ref.doc_type, cfg.standard):
            if ref.doc_type in {"PP", "PP/OL"} and cfg.standard == StandardMode.GB2015:
                add(
                    "W002_PREPRINT_TAG_2015",
                    Severity.WARNING,
                    "GB/T 7714-2015 vs 2025 差异",
                    f"标识符 [{ref.doc_type}] 为 2025 新国标新增预印本标识，2015 版通常按 [EB/OL] 或 [J/OL] 著录",
                    "若学校仍执行 2015 版，建议核对是否需改为 [EB/OL]；若执行 2025 版请切换至 2025 标准。",
                )
            else:
                add(
                    "E002_DOC_TYPE_INVALID",
                    Severity.ERROR,
                    f"GB/T 7714-{cfg.standard.value} 附录 B",
                    f"非标准文献类型标识符：[{ref.doc_type}]",
                    "请检查是否为标准代码（J/M/C/D/R/S/P/N/EB/OL/DS/OL/PP 等）。",
                )

    # 4. Western author surname capitalization (2025 vs 2015 headline rule!)
    if cfg.enforce_english_author_case and ref.language == "en" and ref.authors_raw:
        if cfg.standard == StandardMode.GB2025:
            bad_caps = [
                m.group(1)
                for m in EN_AUTHOR_ALLCAPS_RE.finditer(ref.authors_raw)
                if m.group(1) not in COMMON_PINYIN_SURNAMES
            ]
            if bad_caps:
                samples = ", ".join(f"{s}→{_smart_title_surname(s)}" for s in bad_caps[:3])
                add(
                    "E003_EN_SURNAME_CASE_2025",
                    Severity.ERROR,
                    "GB/T 7714-2025 8.1.2（新国标变化）",
                    f"2025 新国标已取消西文作者姓氏全大写，检测到旧版全大写姓氏：{', '.join(bad_caps[:4])}",
                    f"按 2025 新国标改为首字母大写（如 {samples}）。",
                    auto_fixable=True,
                )
        else:
            non_caps = [m.group(1) for m in EN_AUTHOR_TITLECASE_RE.finditer(ref.authors_raw)]
            if non_caps:
                samples = ", ".join(f"{s}→{s.upper()}" for s in non_caps[:3])
                add(
                    "E004_EN_SURNAME_CASE_2015",
                    Severity.ERROR,
                    "GB/T 7714-2015 8.1.2",
                    f"2015 版要求西文作者姓氏全部大写，检测到非全大写姓氏：{', '.join(non_caps[:4])}",
                    f"按 2015 版改为全大写（如 {samples}），或切换至 GB/T 7714-2025 校验。",
                    auto_fixable=True,
                )

    # 5. Prohibited periods after abbreviated given-name initials ("Einstein A." -> "Einstein A")
    if cfg.forbid_initials_dot and ref.language == "en" and ref.authors_raw:
        if INITIAL_DOT_RE.search(ref.authors_raw):
            add(
                "E005_INITIALS_DOT",
                Severity.ERROR,
                f"GB/T 7714-{cfg.standard.value} 8.1.2",
                "英文作者缩写名后包含多余缩写点（如 A. / J.）",
                "GB/T 7714 规定欧美著者名缩写为首字母且省略缩写点（如 Einstein A）。",
                auto_fixable=True,
            )

    # 6. "等" vs "et al." language matching & formatting
    if cfg.require_et_al_language_match and ref.authors_raw:
        has_zh_et = bool(re.search(r"[,，\s]等\b|等$", ref.authors_raw))
        has_en_et = bool(re.search(r"\bet\.?\s*al\.?", ref.authors_raw, re.IGNORECASE))
        if ref.language == "zh" and has_en_et:
            add(
                "E006_ET_AL_LANGUAGE_MISMATCH",
                Severity.ERROR,
                f"GB/T 7714-{cfg.standard.value} 8.1.2",
                "中文参考文献误用了英文 'et al.'",
                "中文文献超过 3 位作者时应使用“等”。",
                auto_fixable=True,
            )
        elif ref.language == "en" and has_zh_et:
            add(
                "E006_ET_AL_LANGUAGE_MISMATCH",
                Severity.ERROR,
                f"GB/T 7714-{cfg.standard.value} 8.1.2",
                "英文参考文献误用了中文“等”",
                "西文文献超过 3 位作者时应使用 'et al.'。",
                auto_fixable=True,
            )
        if BAD_ET_AL_RE.search(ref.authors_raw):
            add(
                "E007_ET_AL_FORMAT",
                Severity.ERROR,
                f"GB/T 7714-{cfg.standard.value} 8.1.2",
                "'et al.' 拼写或标点错误（缺少结尾句点或误写为 et. al.）",
                "规范写法为 'et al.'。",
                auto_fixable=True,
            )

    # 7. More than 3 authors listed without truncation
    authors_list = _split_authors(ref.authors_raw)
    if (
        cfg.max_authors_before_et_al > 0
        and len(authors_list) > cfg.max_authors_before_et_al
        and not re.search(r"(?:等|\bet\s+al\.)", ref.authors_raw, re.IGNORECASE)
    ):
        sev = Severity.WARNING if cfg.standard == StandardMode.GB2025 else Severity.ERROR
        add(
            "W008_TOO_MANY_AUTHORS",
            sev,
            f"GB/T 7714-{cfg.standard.value} 8.1.2",
            f"作者列举了 {len(authors_list)} 位（超过 {cfg.max_authors_before_et_al} 位未截断）",
            f"建议保留前 {cfg.max_authors_before_et_al} 位作者并加“{'等' if ref.language == 'zh' else 'et al.'}”。",
            auto_fixable=True,
        )

    # 8. Punctuation width consistency (2015 halfwidth vs 2025 fullwidth/consistency)
    if cfg.enforce_punctuation_width:
        # Remove URL/DOI before checking punctuation
        check_span = URL_RE.sub("", DOI_RE.sub("", raw))
        if cfg.standard == StandardMode.GB2015:
            found_fw = set(FULLWIDTH_PUNCT_RE.findall(check_span))
            if found_fw:
                add(
                    "E009_PUNCTUATION_WIDTH_2015",
                    Severity.ERROR,
                    "GB/T 7714-2015 标点规范",
                    f"2015 版要求使用半角标点，检测到全角标点：{' '.join(sorted(found_fw))}",
                    "将中文全角逗号、冒号、括号、句号统一替换为标准半角标点并补齐后置空格。",
                    auto_fixable=True,
                )
        else:
            # In 2025, fullwidth connecting commas/colons are permitted; flag messy mixing inside the same entry
            has_fw_cc = bool(re.search(r"[，：]", check_span))
            has_hw_cc = bool(re.search(r"[,:]", re.sub(r"\bhttps?://\S+", "", check_span)))
            if has_fw_cc and has_hw_cc:
                add(
                    "W010_MIXED_PUNCTUATION_WIDTH",
                    Severity.WARNING,
                    "GB/T 7714-2025 标点一致性",
                    "同一条目内混用了全角（，：）与半角（,:）连接标点",
                    "建议按目标期刊/高校规范统一条目内逗号与冒号的全半角风格。",
                    auto_fixable=True,
                )

    # 9. Journal-specific required fields ([J] / [J/OL])
    base_type = ref.doc_type.split("/")[0] if ref.doc_type else None
    is_online = bool(ref.doc_type and "/OL" in ref.doc_type)

    if base_type == "J":
        if not ref.year:
            add(
                "E012_MISSING_YEAR",
                Severity.ERROR,
                f"GB/T 7714-{cfg.standard.value} 4.2",
                "期刊论文缺少出版年份",
                "补充 4 位出版年份，如 2025, 12(3): 45-52。",
            )
        if cfg.require_volume_or_issue_for_journal and not (ref.volume or ref.issue):
            add(
                "E013_JOURNAL_MISSING_VOL_ISSUE",
                Severity.ERROR,
                f"GB/T 7714-{cfg.standard.value} 4.2",
                "期刊论文缺少卷号或期号",
                "补充卷(期)信息，例如 2025, 42(3): 101-110（可通过联网核验自动补全）。",
            )
        if cfg.require_pages_for_journal and not ref.pages and not is_online:
            add(
                "E014_JOURNAL_MISSING_PAGES",
                Severity.ERROR,
                f"GB/T 7714-{cfg.standard.value} 4.2",
                "期刊论文缺少起止页码或文章编号",
                "补充页码（如 : 123-130）或电子文章号（如 : e10234）。",
            )

    # 10. Conference proceedings double-slash check ([C])
    if base_type == "C" and cfg.require_double_slash_for_conference:
        if "//" not in raw:
            add(
                "E015_CONFERENCE_MISSING_DOUBLE_SLASH",
                Severity.ERROR,
                f"GB/T 7714-{cfg.standard.value} 4.3",
                "会议析出文献 [C] 缺少析出符号 '//'",
                "规范格式为：作者. 题名[C]//会议录名称. 出版地: 出版者, 年份: 页码。",
            )

    # 11. Monograph / Thesis publication city check ([M] / [D])
    if base_type in {"M", "D"} and cfg.require_city_for_monograph:
        if not re.search(r"[\u4e00-\u9fffA-Za-z]+\s*[:：]\s*[\u4e00-\u9fffA-Za-z]+", ref.source_raw):
            add(
                "W020_MONOGRAPH_MISSING_CITY_PUBLISHER",
                Severity.WARNING,
                f"GB/T 7714-{cfg.standard.value} 4.1",
                f"文献 [{ref.doc_type}] 疑似缺少“出版地: 出版者/授予单位”结构",
                "示例：北京: 科学出版社, 2024. 或 哈尔滨: 哈尔滨工业大学, 2025.",
            )

    # 12. Electronic resource (/OL) & Preprint ([PP]) DOI/URL/Access Date
    if is_online or base_type in {"EB", "DS", "PP"}:
        if cfg.require_doi_for_electronic and not (ref.doi or ref.url):
            add(
                "E016_ELECTRONIC_MISSING_DOI_OR_URL",
                Severity.ERROR,
                f"GB/T 7714-{cfg.standard.value} 8.10",
                f"电子资源/预印本 [{ref.doc_type}] 缺少获取和访问路径（URL 或 DOI）",
                "GB/T 7714-2025 强化电子资源持久标识符要求，请补充 DOI 或完整访问链接。",
            )
        if is_online and not ACCESS_DATE_RE.search(raw) and not ref.doi:
            add(
                "W016_ONLINE_MISSING_ACCESS_DATE",
                Severity.WARNING,
                f"GB/T 7714-{cfg.standard.value} 8.9",
                "联机文献 [/OL] 未标注引用日期（如 [2026-12-26]）",
                "若无稳定 DOI，建议在出版年后补充 [YYYY-MM-DD] 引用日期。",
            )

    # 13. Page range dash style (en-dash/em-dash/tilde -> hyphen '-')
    if cfg.check_page_range_dash and PAGE_BAD_DASH_RE.search(raw):
        add(
            "W017_PAGE_RANGE_DASH",
            Severity.WARNING,
            f"GB/T 7714-{cfg.standard.value} 标点规范",
            "页码起止范围使用了非标准连接符（– / — / ~）",
            "GB/T 7714 要求页码范围使用半角连字符 '-'（如 123-130）。",
            auto_fixable=True,
        )

    # 14. Terminal period check
    if cfg.require_terminal_period:
        stripped_end = raw.rstrip()
        ends_with_url_or_doi = bool(
            (ref.url and stripped_end.endswith(ref.url))
            or (ref.doi and stripped_end.endswith(ref.doi))
        )
        if stripped_end and not stripped_end.endswith((".", "。")) and not ends_with_url_or_doi:
            add(
                "W018_MISSING_TERMINAL_PERIOD",
                Severity.WARNING,
                f"GB/T 7714-{cfg.standard.value} 标点规范",
                "参考文献条目末尾缺少结束句点 '.'",
                "在条目末尾补充半角句点 '.'。",
                auto_fixable=True,
            )

    return issues


def convert_reference_standard(
    raw_text: str,
    target: StandardMode,
    config: RuleConfig | None = None,
) -> str:
    """Apply safe deterministic formatting fixes and 2015 <-> 2025 conversion to one reference."""
    cfg = config or RuleConfig.for_standard(target)
    text = raw_text.strip()

    # 1. Clean whitespace & NBSP
    text = text.replace("\u00a0", " ").replace("\t", " ")
    text = re.sub(r" {2,}", " ", text)

    # 2. Normalize leading numbering to [n]
    m_fw_num = re.match(r"^【(\d+)】\s*", text)
    if m_fw_num:
        text = f"[{m_fw_num.group(1)}] " + text[m_fw_num.end() :]
    else:
        m_dot_num = re.match(r"^(\d+)\s*[.、．]\s*", text)
        if m_dot_num:
            text = f"[{m_dot_num.group(1)}] " + text[m_dot_num.end() :]

    # 3. Fix fullwidth brackets on doc type
    text = re.sub(r"［\s*([A-Za-z/]+)\s*］", lambda m: f"[{m.group(1).upper()}]", text)

    # Parse to locate author block accurately
    item = parse_reference_line(text, index=1)

    # 4. Fix author block (surname case, initials dots, et al. / 等, >3 truncation)
    if item.authors_raw:
        new_authors = item.authors_raw
        if cfg.forbid_initials_dot and item.language == "en":
            new_authors = re.sub(
                r"(?<=\s)([A-Z])\.(?=\s*(?:[,，.]|\s+[A-Z]\.?|\s+et\b|$))",
                r"\1",
                new_authors,
            )

        if cfg.enforce_english_author_case and item.language == "en":
            if target == StandardMode.GB2025:
                def _to_2025(m: re.Match[str]) -> str:
                    sn = m.group(1)
                    if sn in COMMON_PINYIN_SURNAMES:
                        return m.group(0)
                    return _smart_title_surname(sn) + m.group(2)

                new_authors = EN_AUTHOR_ALLCAPS_RE.sub(_to_2025, new_authors)
            else:
                new_authors = EN_AUTHOR_TITLECASE_RE.sub(
                    lambda m: m.group(1).upper() + m.group(2), new_authors
                )

        # Fix et al. typos & language mismatch
        new_authors = re.sub(r"\bet\.?\s+al\.?", "et al.", new_authors, flags=re.IGNORECASE)
        if item.language == "zh":
            new_authors = re.sub(r"\bet\s+al\.", "等", new_authors)
        elif item.language == "en":
            new_authors = re.sub(r"([,，\s])等\b", r"\1et al.", new_authors)

        # Truncate >max_authors if configured and not already truncated
        authors_list = _split_authors(new_authors)
        if (
            cfg.max_authors_before_et_al > 0
            and len(authors_list) > cfg.max_authors_before_et_al
            and not re.search(r"(?:等|\bet\s+al\.)", new_authors)
        ):
            sep = ", "
            suffix = "等" if item.language == "zh" else "et al."
            new_authors = sep.join(authors_list[: cfg.max_authors_before_et_al]) + f", {suffix}"

        if new_authors != item.authors_raw:
            text = text.replace(item.authors_raw, new_authors, 1)

    # 5. Normalize page range dash
    text = PAGE_BAD_DASH_RE.sub(r"\1-\3", text)

    # 6. Punctuation normalization (preserving URLs & DOIs)
    placeholders: list[tuple[str, str]] = []

    def _mask(pattern: re.Pattern[str], s: str) -> str:
        def _rep(m: re.Match[str]) -> str:
            key = f"__URLMASK{len(placeholders)}__"
            placeholders.append((key, m.group(0)))
            return key

        return pattern.sub(_rep, s)

    masked = _mask(re.compile(r"https?://\S+", re.IGNORECASE), text)
    masked = _mask(re.compile(r"\b10\.\d{4,9}/\S+", re.IGNORECASE), masked)

    if target == StandardMode.GB2015 or not cfg.allow_fullwidth_punctuation_in_2025:
        trans = str.maketrans({"，": ", ", "：": ": ", "；": "; ", "（": "(", "）": ")", "。": ". "})
        masked = masked.translate(trans)
        masked = re.sub(r" {2,}", " ", masked).strip()
        masked = re.sub(r"\s+([,.:;)])", r"\1", masked)
    else:
        # In 2025 mode, resolve mixed width by normalizing to consistent halfwidth standard metadata punctuation
        # (unless user explicitly keeps fullwidth) — safest for mixed CN/EN theses:
        has_fw = bool(re.search(r"[，：]", masked))
        has_hw = bool(re.search(r"[,:]", masked))
        if has_fw and has_hw:
            trans = str.maketrans({"，": ", ", "：": ": ", "；": "; ", "（": "(", "）": ")", "。": ". "})
            masked = masked.translate(trans)
            masked = re.sub(r" {2,}", " ", masked).strip()
            masked = re.sub(r"\s+([,.:;)])", r"\1", masked)

    for key, orig in placeholders:
        masked = masked.replace(key, orig)
    text = masked

    # 7. Terminal period (if not ending with URL/DOI)
    if cfg.require_terminal_period:
        ends_url_doi = bool(
            (item.url and text.endswith(item.url)) or (item.doi and text.endswith(item.doi))
        )
        if text and not text.endswith(".") and not ends_url_doi:
            if text.endswith("。"):
                text = text[:-1] + "."
            else:
                text = text + "."

    return text


def audit_document_references(
    references: list[ReferenceItem],
    body_paragraphs: list[str] | None = None,
    config: RuleConfig | None = None,
    source_path: str = "<input>",
) -> CheckReport:
    """Run full reference & in-text citation audit and compute safe auto-fix candidates."""
    cfg = config or RuleConfig.for_standard(StandardMode.GB2025)
    issues_by_ref: dict[int, list[Issue]] = {}
    fixed_texts: dict[int, str] = {}

    for ref in references:
        ref_issues = audit_reference(ref, cfg)
        issues_by_ref[ref.index] = ref_issues
        fixed = convert_reference_standard(ref.raw_text, cfg.standard, cfg)
        if fixed != ref.raw_text:
            fixed_texts[ref.index] = fixed

    citation_report = (
        audit_intext_citations(references, body_paragraphs)
        if body_paragraphs is not None and len(body_paragraphs) > 0
        else None
    )

    return CheckReport(
        source_path=source_path,
        standard=cfg.standard,
        preset_name=cfg.name,
        references=references,
        issues_by_ref=issues_by_ref,
        fixed_texts=fixed_texts,
        citation_report=citation_report,
    )
