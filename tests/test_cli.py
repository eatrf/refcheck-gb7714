"""End-to-end CLI tests for refcheck check and refcheck convert."""

from __future__ import annotations

import json
from pathlib import Path

from refcheck_core.cli import main


def test_cli_check_markdown_and_json_reports(tmp_path: Path) -> None:
    sample = Path(__file__).resolve().parents[1] / "examples" / "sample_dirty_refs.txt"
    md_out = tmp_path / "report.md"
    json_out = tmp_path / "report.json"

    assert main(["check", str(sample), "--std", "2025", "--report", str(md_out)]) == 0
    assert md_out.exists()
    md_text = md_out.read_text(encoding="utf-8")
    assert "RefCheck-GB7714 参考文献体检报告" in md_text
    assert "E003_EN_SURNAME_CASE_2025" in md_text

    assert main(["check", str(sample), "--std", "2025", "--report", str(json_out)]) == 0
    data = json.loads(json_out.read_text(encoding="utf-8"))
    assert data["summary"]["total_references"] == 7
    assert data["summary"]["error_count"] >= 5


def test_cli_convert_2015_to_2025(tmp_path: Path) -> None:
    sample = Path(__file__).resolve().parents[1] / "examples" / "sample_dirty_refs.txt"
    out_txt = tmp_path / "converted.txt"
    assert main(["convert", str(sample), "--to", "2025", "--out", str(out_txt)]) == 0
    lines = out_txt.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 7
    assert lines[0].startswith("[1] Einstein A")
    assert "LeCun Y" in lines[1]
    assert lines[2].startswith("[3] ") and "等" in lines[2]
