"""Structured Markdown and JSON report rendering for RefCheck-GB7714."""

from __future__ import annotations

import json

from refcheck_core.models import CheckReport, Severity, VerificationStatus


def render_markdown_report(report: CheckReport) -> str:
    """Render a clean, human-readable Markdown audit report."""
    lines: list[str] = [
        "# RefCheck-GB7714 参考文献体检报告",
        "",
        f"- **检测文件**：`{report.source_path}`",
        f"- **执行标准**：`GB/T 7714-{report.standard.value}`（规则集：{report.preset_name}）",
        f"- **参考文献总数**：{report.total_references} 条",
        f"- **检出问题统计**：错误（Error）**{report.error_count}** 项 ｜ 警告（Warning）**{report.warning_count}** 项 ｜ 可一键自动修复 **{report.auto_fixable_count}** 项",
        "",
    ]

    if report.citation_report and report.citation_report.issues:
        lines.append("## 一、正文引用与文末编号交叉核验")
        lines.append("")
        for issue in report.citation_report.issues:
            badge = "ERROR" if issue.severity == Severity.ERROR else "WARN"
            lines.append(f"- **[{badge}] `{issue.code}`**：{issue.message}")
            if issue.suggestion:
                lines.append(f"  - 建议：{issue.suggestion}")
        lines.append("")

    lines.append("## 二、逐条参考文献格式与真伪审计明细")
    lines.append("")

    for ref in report.references:
        ref_issues = report.issues_by_ref.get(ref.index, [])
        ver = report.verifications.get(ref.index)
        has_ver_flag = ver is not None and ver.status in {
            VerificationStatus.MISMATCH,
            VerificationStatus.SUSPECT_HALLUCINATION,
        }
        status_label = "通过" if (not ref_issues and not has_ver_flag) else f"{len(ref_issues)} 项格式问题"
        lines.append(f"### [{ref.declared_number or ref.index}] {status_label}")
        lines.append(f"> 原文：{ref.raw_text}")

        for issue in ref_issues:
            tag = "错误" if issue.severity == Severity.ERROR else "警告"
            fix_tag = "（可自动修复）" if issue.auto_fixable else ""
            lines.append(f"- **[{tag}] `{issue.code}`**（{issue.clause}）：{issue.message}{fix_tag}")
            if issue.suggestion:
                lines.append(f"  - 修改建议：{issue.suggestion}")

        if ver is not None and ver.status != VerificationStatus.UNCHECKED:
            lines.append(
                f"- **联网真伪核验（{ver.provider or 'N/A'}）**：`{ver.status.value}`"
                + (f"（题名相似度 {ver.title_similarity:.0%}）" if ver.matched_title else "")
            )
            for disc in ver.discrepancies:
                lines.append(f"  - 异常：{disc}")
            if ver.missing_fields_found:
                backfill = ", ".join(f"{k}={v}" for k, v in ver.missing_fields_found.items())
                lines.append(f"  - 可补全缺失字段：{backfill}")
            if ver.raw_note:
                lines.append(f"  - 备注：{ver.raw_note}")

        if ref.index in report.fixed_texts:
            lines.append(f"- **自动修复建议稿**：`{report.fixed_texts[ref.index]}`")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def render_json_report(report: CheckReport) -> str:
    """Serialize CheckReport to indented UTF-8 JSON."""
    return json.dumps(report.to_dict(), ensure_ascii=False, indent=2)
