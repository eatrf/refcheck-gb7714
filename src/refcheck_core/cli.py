"""Command-line interface for RefCheck-GB7714."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from refcheck_core.models import RuleConfig, StandardMode
from refcheck_core.parsers import (
    parse_bibtex_file,
    parse_docx_references,
    parse_text_references,
)
from refcheck_core.reporter import render_json_report, render_markdown_report
from refcheck_core.rules_gb7714 import audit_document_references, convert_reference_standard
from refcheck_core.verifier import MetadataVerifier


def _load_input(path: Path):
    suffix = path.suffix.lower()
    if suffix == ".docx":
        return parse_docx_references(path)
    if suffix == ".bib":
        return parse_bibtex_file(path), []
    text = path.read_text(encoding="utf-8", errors="replace")
    return parse_text_references(text), []


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="refcheck",
        description="Local-first GB/T 7714-2025/2015 reference linter & metadata verifier.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check", help="Audit a .docx, .bib, or .txt reference file.")
    p_check.add_argument("input", type=Path, help="Path to .docx, .bib, or .txt file")
    p_check.add_argument("--std", choices=["2015", "2025"], default="2025", help="Target GB/T 7714 edition")
    p_check.add_argument("--rules", type=Path, default=None, help="Optional JSON rule preset override")
    p_check.add_argument("--verify", action="store_true", help="Enable CrossRef/OpenAlex metadata verification")
    p_check.add_argument("--mailto", default="refcheck-user@example.com", help="Email for CrossRef Polite Pool")
    p_check.add_argument("--openalex-key", default=None, help="Optional personal OpenAlex BYOK API key")
    p_check.add_argument("--report", type=Path, default=None, help="Output report path (.md or .json)")
    p_check.add_argument("--format", choices=["md", "json"], default=None, help="Report format")

    p_conv = sub.add_parser("convert", help="Convert reference text lines between GB/T 7714-2015 and 2025.")
    p_conv.add_argument("input", type=Path, help="Input .txt or .docx file")
    p_conv.add_argument("--to", choices=["2015", "2025"], default="2025", help="Target standard edition")
    p_conv.add_argument("--out", type=Path, default=None, help="Optional output .txt file")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "check":
        input_path: Path = args.input
        if not input_path.exists():
            print(f"Error: file not found: {input_path}", file=sys.stderr)
            return 2

        if args.rules:
            cfg = RuleConfig.from_dict(json.loads(args.rules.read_text(encoding="utf-8")))
        else:
            std = StandardMode.GB2015 if args.std == "2015" else StandardMode.GB2025
            cfg = RuleConfig.for_standard(std)

        refs, body = _load_input(input_path)
        report = audit_document_references(
            refs, body_paragraphs=body, config=cfg, source_path=str(input_path)
        )

        if args.verify and refs:
            verifier = MetadataVerifier(mailto=args.mailto, openalex_api_key=args.openalex_key)
            report.verifications = asyncio.run(verifier.verify_batch(refs))

        fmt = args.format
        if fmt is None:
            fmt = "json" if (args.report and args.report.suffix.lower() == ".json") else "md"
        output_text = render_json_report(report) if fmt == "json" else render_markdown_report(report)

        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(output_text, encoding="utf-8")
            print(
                f"Checked {report.total_references} refs | Errors: {report.error_count} | "
                f"Warnings: {report.warning_count} | Report saved to: {args.report}"
            )
        else:
            print(output_text)
        return 0

    if args.command == "convert":
        input_path = args.input
        if not input_path.exists():
            print(f"Error: file not found: {input_path}", file=sys.stderr)
            return 2
        std = StandardMode.GB2015 if args.to == "2015" else StandardMode.GB2025
        cfg = RuleConfig.for_standard(std)
        refs, _ = _load_input(input_path)
        converted = [convert_reference_standard(r.raw_text, std, cfg) for r in refs]
        out_str = "\n".join(converted) + ("\n" if converted else "")
        if args.out:
            args.out.write_text(out_str, encoding="utf-8")
            print(f"Converted {len(converted)} references to GB/T 7714-{std.value}: {args.out}")
        else:
            print(out_str)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
