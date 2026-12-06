"""Hole task coverage, intent and writer evidence must survive every renderer."""

import json
import subprocess
import sys
from collections import Counter
from copy import deepcopy

import pytest

from dfm_agent.manual_guide import build_guide, render_html, render_markdown
from dfm_agent.models import Board, Pad, Via
from dfm_agent.rules.castellated import candidates
from dfm_agent.rules.engine import check

OUTLINE = [[(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]]
RULES = {"min_pth_annular_ring", "drill_to_board_edge", "pth_hole_spacing"}


def pad(xy=(0, 5), hole=.75, shape="ROUND", component=None):
    p = Pad("GND", 12, xy, "ROUND", hole + .2, hole + .2, hole, component)
    p.plated, p.hole_shape = True, shape
    return p


def coverage(board, **options):
    original = deepcopy(vars(board))
    expected = check(board)["violations"]
    guide = build_guide(board, as_is=True, **options)
    assert guide["total"] == len(expected)
    assert Counter((v["rule_id"], v["object"]) for v in expected) == Counter(
        (v["rule_id"], v["object"]) for v in guide["items"])
    wanted = Counter((v["rule_id"], v["object"]) for v in expected if v["rule_id"] in RULES)
    assert Counter((v["rule_id"], v["object"]) for c in guide["hole_cards"] for v in c["items"]) == wanted
    assert guide["hole_coverage_count"] == sum(wanted.values())
    assert sum(c["coverage_count"] for c in guide["hole_cards"]) == sum(wanted.values())
    assert vars(board) == original
    return guide


def test_half_hole_merged_and_all_original_evidence_in_three_formats():
    board = Board(pads=[pad()], board_outline=OUTLINE)
    guide = coverage(board)
    assert guide["hole_card_count"] == 1 and guide["hole_coverage_count"] == 2
    card = guide["hole_cards"][0]
    assert card["castellated_candidate"]
    text = " ".join(card["manual_steps"])
    assert "下单选择半孔工艺" in text and "--process-option castellated" in text
    assert "向板内移动" not in text
    assert all(i["suggestion"]["status"] != "computed" for i in card["items"])
    for output in [render_markdown(guide), render_html([guide]), json.dumps(guide, ensure_ascii=False)]:
        assert "min_pth_annular_ring" in output and "drill_to_board_edge" in output
        assert "--process-option castellated" in output
    assert render_html([guide]).count('<details class="finding"') == 1
    assert render_markdown(guide).count("### 1.") == 1


def test_recognition_is_reused_and_not_inferred_from_hint(monkeypatch):
    import dfm_agent.manual_guide as module

    board = Board(pads=[pad()])  # no closed outline, cannot prove intent
    calls = []

    def identify(b):
        calls.append(b)
        return candidates(b)

    monkeypatch.setattr(module, "candidates", identify)
    guide = coverage(board)
    assert calls == [board]
    assert not any(c["castellated_candidate"] for c in guide["hole_cards"])


def test_spacing_connects_holes_without_duplicate_findings_and_handles_via():
    board = Board(pads=[pad((4, 5), component="J1"), pad((5, 5), component="J1")],
                  vias=[Via(.5, .8, "GND", (4, 6))], board_outline=OUTLINE)
    guide = coverage(board)
    assert guide["hole_card_count"] == 1
    text = " ".join(guide["hole_cards"][0]["manual_steps"])
    assert "同组件内部孔距不能靠整组件平移修复" in text
    assert "中心距" in text and "不是已验证的可执行位移" in text


@pytest.mark.parametrize("shape,offset", [("SLOT", False), ("ROUND", True), ("UNKNOWN", False)])
def test_uncertain_ring_does_not_get_round_formula(shape, offset):
    p = pad((4, 5), shape=shape)
    if offset:
        p.hole_xy = (4.1, 5)
    guide = coverage(Board(pads=[p]))
    text = " ".join(guide["hole_cards"][0]["manual_steps"])
    assert "D≥d+2r=" not in text
    assert "不能套同心圆孔公式" in text


def test_round_ring_dimensions_and_mechanical_edge_advice():
    guide = coverage(Board(pads=[pad((.3, 5))], board_outline=OUTLINE))
    text = " ".join(guide["hole_cards"][0]["manual_steps"])
    assert "D≥d+2r=1.25 mm" in text
    assert "孔径" in text and "安装孔修改位置/坐标" in text and "机械" in text


def test_writer_refusal_overrides_applied_plan_without_losing_ring():
    audit = {"writeback": {"manual_actions": [{
        "target": "pad:0", "action": "increase_pad_size", "reason": "共享封装多实例：拒绝联动修改"}]},
        "verification": {"actions": [{"target": "pad:0", "status": "applied"}]}}
    guide = coverage(Board(pads=[pad()], board_outline=OUTLINE), writer_audit=audit)
    item = next(i for i in guide["items"] if i["rule_id"] == "min_pth_annular_ring")
    assert item["repair_status"] == "落盘仍未修：写回被拒"
    assert item["cannot_auto_fix"] == ["共享封装多实例：拒绝联动修改"]
    for text in [render_markdown(guide), render_html([guide])]:
        assert "共享封装多实例" in text and "落盘仍未修" in text
    with pytest.raises(ValueError, match="as_is"):
        build_guide(Board(), writer_audit=audit)
    with pytest.raises(ValueError, match="accept_moves"):
        build_guide(Board(), as_is=True, accept_moves="")


def test_cli_current_state_and_writer_audit_path_validation(tmp_path):
    source = tmp_path / "board.json"
    Board(pads=[pad((4, 5))]).to_json(source)
    audit = tmp_path / "audit.json"
    audit.write_text(json.dumps({"writeback": {"output": str(source), "manual_actions": [{
        "target": "pad:0", "action": "increase_pad_size", "reason": "共享封装多实例拒绝"}]}}))
    command = [sys.executable, "-B", "-m", "dfm_agent", "guide", str(source), "--as-is",
               "--writer-audit", str(audit)]
    for fmt in ["json", "md", "html"]:
        result = subprocess.run([*command, "--format", fmt], capture_output=True, text=True, check=True)
        assert "共享封装多实例拒绝" in result.stdout
        assert "落盘仍未修" in result.stdout
        if fmt == "json":
            guide = json.loads(result.stdout)["pcbs"][0]
            assert guide["state"] == "input_check" and guide["hole_coverage_count"] == 1
    audit.write_text(json.dumps({"writeback": {"output": str(tmp_path / "other.json")}}))
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode != 0 and "输出路径与输入工程不一致" in result.stderr
