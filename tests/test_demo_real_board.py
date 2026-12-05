"""The demo must derive all evidence from the report, including unchanged boards."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/demo"))
from real_board_scene import narration, parse_evidence  # noqa: E402

REPORT = Path(__file__).resolve().parents[1] / "docs/field-fix.md"
DOCUMENT = """# 报告
本次 3 个工程违规总数：修前 26 → 修后 11。
成功写回并经副本复检确认消除目标违规的动作共 9 项。
原文件 SHA-256 不变：3/3。
## 工程汇总
| 板子 | 格式 | 修复前 | 修复后 | 成功写回项 | 人工项 | 原文件不变 | 耗时 |
| --- | --- | ---: | --- | --- | --- | --- | ---: |
| `multi.epro2` | `.epro2` | 12（2 / 10） | 3（1 / 2）；副本已复检 | 2 项 | 人工 | 是 | 0s |
| `narrow.epro` | `.epro` | 9（3 / 6） | 3（1 / 2）；副本已复检 | 7 项 | 人工 | 是 | 0s |
| `unchanged.eprj2` | `.eprj2` | 5（1 / 4） | 5（1 / 4）；未生成副本 | 0 | 人工 | 是 | 0s |
"""


def test_real_report_is_parseable_and_self_consistent():
    evidence = parse_evidence(REPORT.read_text(encoding="utf-8"))
    assert evidence.boards
    assert evidence.count == evidence.originals == len(evidence.boards)
    assert evidence.before == sum(board.before for board in evidence.boards)
    assert evidence.after == sum(board.after for board in evidence.boards)
    assert evidence.applied == sum(board.applied for board in evidence.boards)
    assert evidence.unchanged == sum(board.unchanged for board in evidence.boards)
    assert all(0 <= board.after <= board.before and board.applied >= 0 for board in evidence.boards)


def test_parser_reads_fixture_counts_and_unchanged_boards():
    evidence = parse_evidence(DOCUMENT)
    assert (evidence.count, evidence.before, evidence.after, evidence.applied) == (3, 26, 11, 9)
    assert (evidence.unchanged, evidence.originals) == (3, 3)
    # Both fewer and more actions than eliminated violations are valid.
    assert [(b.name, b.before, b.after, b.applied, b.unchanged) for b in evidence.boards] == [
        ("multi.epro2", 12, 3, 2, True),
        ("narrow.epro", 9, 3, 7, True),
        ("unchanged.eprj2", 5, 5, 0, True),
    ]


def test_narration_uses_parsed_counts():
    evidence = parse_evidence(DOCUMENT)
    assert "这3个公开开源工程" in narration(evidence)
    assert "从26降到11" in narration(evidence)
    assert "9项写回经副本复检确认" in narration(evidence)
    assert 40 <= len(narration(evidence)) <= 60


def test_parser_ignores_later_tables():
    document = DOCUMENT + """## 其他数字
| `ignore.epro2` | `.epro2` | 999 | 999 | 0 | 无 | 是 | 0s |
"""
    assert parse_evidence(document) == parse_evidence(DOCUMENT)


@pytest.mark.parametrize("old,new", [
    ("本次 3 个", "本次 4 个"),
    ("修前 26", "修前 27"),
    ("修后 11", "修后 12"),
    ("共 9 项", "共 10 项"),
    ("不变：3/3", "不变：2/3"),
    ("不变：3/3", "不变：3/4"),
    ("；副本已复检", "；未复检"),
    (" | 是 | ", " | 否 | "),
    (" | 是 | ", " | 未知 | "),
    ("12（2 / 10）", "未知"),
    (" | 2 项 | ", " | -2 项 | "),
    (" | 人工 | 是 | 0s |", " | 是 | 0s |"),
    ("本次 3 个工程违规总数", "本次工程违规总数"),
    ("成功写回并经副本复检确认消除目标违规的动作共 9 项。", ""),
    ("原文件 SHA-256 不变：3/3。", ""),
    ("## 工程汇总", "## 没有工程表"),
])
def test_inconsistent_or_missing_evidence_rejected(old, new):
    assert old in DOCUMENT
    with pytest.raises(ValueError):
        parse_evidence(DOCUMENT.replace(old, new))


def test_increased_violations_rejected_even_when_headline_matches():
    document = DOCUMENT.replace("修后 11", "修后 21").replace("3（1 / 2）", "13（1 / 12）", 1)
    with pytest.raises(ValueError, match="Project violations increased after repair"):
        parse_evidence(document)
