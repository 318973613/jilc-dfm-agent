"""The demo must derive all evidence from the report, including unchanged boards."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/demo"))
from real_board_scene import narration, parse_evidence  # noqa: E402

REPORT = Path(__file__).resolve().parents[1] / "docs/field-fix.md"


def test_real_report_counts_and_unchanged_boards():
    evidence = parse_evidence(REPORT.read_text(encoding="utf-8"))
    assert (evidence.count, evidence.before, evidence.after, evidence.applied) == (8, 1398, 521, 877)
    assert (evidence.unchanged, evidence.originals) == (8, 8)
    assert [(b.before, b.after) for b in evidence.boards] == [
        (402, 52), (164, 57), (145, 5), (340, 61), (7, 7), (253, 253), (4, 3), (83, 83),
    ]
    assert 40 <= len(narration(evidence)) <= 60


def test_parser_reads_changed_numbers_and_ignores_later_tables():
    document = """# 报告
本次 1 个工程违规总数：修前 12 → 修后 3。
成功写回并经副本复检确认消除目标违规的动作共 9 项。
原文件 SHA-256 不变：1/1。
## 工程汇总
| `test.epro2` | `.epro2` | 12（2 / 10） | 3（1 / 2）；副本已复检 | 9 项 | 人工 | 是 | 0s |
## 其他数字
| `ignore.epro2` | `.epro2` | 999 | 999 | 0 | 无 | 是 | 0s |
"""
    evidence = parse_evidence(document)
    assert (evidence.count, evidence.before, evidence.after, evidence.applied) == (1, 12, 3, 9)
    assert "从12降到3" in narration(evidence)
    assert len(evidence.boards) == 1


@pytest.mark.parametrize("old,new", [
    ("修前 1398", "修前 1399"),
    ("共 877 项", "共 878 项"),
    ("不变：8/8", "不变：7/8"),
    ("；副本已复检", "；未复检"),
    ("## 工程汇总", "## 没有工程表"),
])
def test_inconsistent_or_missing_evidence_rejected(old, new):
    with pytest.raises(ValueError):
        parse_evidence(REPORT.read_text(encoding="utf-8").replace(old, new))
