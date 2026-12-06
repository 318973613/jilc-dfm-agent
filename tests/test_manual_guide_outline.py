"""Actionable outline repairs use the final rule evidence without editing the board."""

from copy import deepcopy

import pytest

from dfm_agent.manual_guide import build_guide, render_html, render_markdown
from dfm_agent.models import Board, Text
from dfm_agent.rules.engine import check


def test_minimal_open_outline_endpoints_length_and_priority_notice():
    board = Board(board_outline=[[(0, 0), (20, 0)], [(20, 20), (20, 0)],
                                 [(20, 20), (0, 20), (0, 9.35)]])
    original = deepcopy(board)
    evidence = next(v for v in check(board)["violations"] if v["rule_id"] == "unclosed_board_outline")
    guide = build_guide(board)
    item = next(i for i in guide["items"] if i["rule_id"] == "unclosed_board_outline")
    assert board == original
    assert all(item[key] == value for key, value in evidence.items())
    gap, = item["outline_gaps"]
    assert {tuple(p["mm"]) for p in gap["endpoints"]} == {(0, 0), (0, 9.35)}
    for endpoint in gap["endpoints"]:
        assert endpoint["mil"] == pytest.approx([x / .0254 for x in endpoint["mm"]])
    assert gap["length_mm"] == pytest.approx(9.35)
    assert gap["length_mil"] == pytest.approx(9.35 / .0254)
    steps = "\n".join(item["manual_steps"])
    assert "在嘉立创EDA板框层（Board Outline）选中相邻板框线段→补画/延长线段连接两端点→" in steps
    assert "确认板框闭合后重新运行 DFM 检查；闭合前板内外判断与部分规则结果不可靠" in steps
    warning, = guide["summary"]["warnings"]
    markdown = render_markdown(guide)
    html = render_html([guide])
    assert markdown.index(f"> **⚠ {warning}**") < markdown.index("修复试算前")
    assert html.index(f"⚠ {warning}") < html.index('class="metrics"')
    assert 'role="alert"' in html
    for rendered in (markdown, html):
        assert "自由端点 A" in rendered and "自由端点 B" in rendered
        assert "(0, 9.35) mm / (0, 368.110236) mil" in rendered
        assert "(0, 0) mm / (0, 0) mil" in rendered
        assert "缺口长度（两端点直线距离）：9.35 mm（368.110236 mil）" in rendered


def test_every_open_chain_is_shown_without_truncation_or_closed_cutouts():
    paths = [[(i * 10, 0), (i * 10 + 3, 4)] for i in range(7)]
    board = Board(board_outline=[*paths, [(100, 0), (101, 0), (101, 1), (100, 0)]])
    guide = build_guide(board)
    item, = guide["items"]
    assert len(item["outline_gaps"]) == item["open_chain_count"] == 7
    assert item["closed_ring_count"] == 1
    for rendered in (render_markdown(guide), render_html([guide])):
        assert rendered.count("自由端点 A") == rendered.count("自由端点 B") == 7
        assert rendered.count("缺口长度（两端点直线距离）：5 mm") == 7
        assert all(f"缺口 {i}：" in rendered for i in range(1, 8))


@pytest.mark.parametrize("outline", [[], [[(0, 0), (20, 0), (20, 20), (0, 20), (0, 0)]]])
def test_no_unclosed_warning_for_missing_or_closed_outline(outline):
    guide = build_guide(Board(board_outline=outline))
    assert guide["summary"]["warnings"] == []
    assert "⚠" not in render_markdown(guide)
    assert 'role="alert"' not in render_html([guide])


def test_silk_edge_steps_identify_layer_actual_boundary_and_recheck():
    # The 1.2 mm text envelope cannot fit a 1.3 mm board with 0.2 mm margins.
    board = Board(board_outline=[[(0, 0), (20, 0), (20, 1.3), (0, 1.3), (0, 0)]],
                  texts=[Text(3, (5, .1), "R", .2, 1)])
    original = deepcopy(board)
    evidence, = check(board)["violations"]
    assert evidence["rule_id"] == "silk_on_board_edge"
    guide = build_guide(board)
    item, = guide["items"]
    assert board == original
    assert guide["violations_before"] == guide["total"] == 1
    assert guide["summary"]["categories"] == {"silk_on_board_edge": 1}
    assert all(item[key] == value for key, value in evidence.items())
    assert "2 mm 内无安全候选" in "；".join(item["cannot_auto_fix"])
    steps = "\n".join(item["manual_steps"])
    assert "丝印层选中该文字/线条→向板内移动或缩短线条" in steps
    assert "实际字形/线条边界到板框层（Board Outline）的间距≥0.2 mm" in steps
    assert "重新运行 DFM 检查" in steps
    assert "包围盒近似" in steps


def test_silk_edge_safe_translation_leaves_no_manual_item():
    board = Board(board_outline=[[(0, 0), (20, 0), (20, 20), (0, 20), (0, 0)]],
                  texts=[Text(3, (5, .1), "R", .2, 1)])
    original = deepcopy(board)
    evidence, = check(board)["violations"]
    assert evidence["rule_id"] == "silk_on_board_edge"
    guide = build_guide(board)
    assert board == original
    assert guide["violations_before"] == 1
    assert guide["total"] == 0
    assert guide["items"] == []
    assert "silk_on_board_edge" not in guide["summary"]["categories"]
