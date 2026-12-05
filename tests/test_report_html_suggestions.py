"""Recorded suggestions stay visible, including failed or unconfirmed moves."""

from copy import deepcopy
from html.parser import HTMLParser

import pytest

from dfm_agent.models import Board
from dfm_agent.report_html import _fix_results_html, create_multi_report, create_report


@pytest.fixture
def result():
    return {
        "manual_suggestions": [{
            "rule_id": "copper_to_board_edge", "object": "track:7", "status": "computed",
            "reason": "建议 <检查> & 复核",
            "move": {"target": "track:7", "delta_mm": [-0.254, 0.508], "delta_mil": [-10, 20]},
        }],
        "verification": {"actions": [], "violations_before": 1, "violations_after": 1},
        "writeback": {},
    }


def render(result, tmp_path, findings=()):
    return _fix_results_html(result, {"violations": list(findings)}, tmp_path / "missing.json", None)[1]


def test_computed_suggestion_uses_recorded_geometry_and_matching_measurement(result, tmp_path):
    html = render(result, tmp_path, [
        {"rule_id": "drill_to_board_edge", "object": "track:7", "measured_mm": 99, "threshold_mm": 100},
        {"rule_id": "copper_to_board_edge", "object": "track:7", "measured_mm": 0.046, "threshold_mm": 0.3},
    ])
    assert html.count('class="rule-card suggestion-card"') == 1
    assert "0.046 mm / 0.3 mm" in html
    assert "Δx：-0.254000 mm / -10.000000 mil" in html
    assert "Δy：0.508000 mm / 20.000000 mil" in html
    assert "computed（已计算）" in html
    assert "移动对象：track:7" in html
    assert "建议 &lt;检查&gt; &amp; 复核" in html
    assert "已确认并应用" not in html


def test_unavailable_and_unknown_rule_are_visible_without_findings(result, tmp_path):
    result["manual_suggestions"] = [{
        "rule_id": "custom_<rule>", "object": "pad:<8>", "status": "unavailable",
        "reason": "缺少 <几何>", "measured_mm": 0.19, "threshold_mm": 0.27,
    }]
    html = render(result, tmp_path)
    assert "custom_&lt;rule&gt;" in html and "pad:&lt;8&gt;" in html
    assert "不可计算：缺少 &lt;几何&gt;" in html
    assert "0.19 mm / 0.27 mm" in html
    assert "Δx：— / —" in html and "Δy：— / —" in html


@pytest.mark.parametrize("outcome", ["applied", "gate", "rollback", "writer", "missing", "remaining"])
def test_accept_moves_confirmation_requires_writeback_evidence(result, tmp_path, outcome):
    original = {"rule_id": "copper_to_board_edge", "target": "track:7",
                "action": "manual_review", "reason": "人工调整"}
    result["plan"] = {"actions": [original]}
    action = dict(original, action="move", status="applied", reason="连通性通过")
    result["verification"].update(actions=[action], remaining_violations=[])
    result["writeback"]["output"] = "copy.eprj2"
    if outcome == "gate":
        action.update(action="manual_review", status="manual_review", reason="连通性闸门：<拒绝>")
    elif outcome == "rollback":
        action.update(status="rolled_back", reason="审计回退 <拒绝>")
    elif outcome == "writer":
        result["writeback"]["manual_actions"] = [dict(action, reason="写回闸门 <拒绝>")]
    elif outcome == "missing":
        del result["writeback"]["output"]
    elif outcome == "remaining":
        result["verification"]["remaining_violations"] = [
            {"rule_id": "copper_to_board_edge", "object": "track:7"}]
    html = render(result, tmp_path)
    if outcome == "applied":
        assert "已确认并应用" in html
    else:
        assert "已确认并应用" not in html
        if outcome in {"gate", "rollback", "writer"}:
            assert "被闸门拒绝：" in html and "&lt;拒绝&gt;" in html
        elif outcome == "missing":
            assert "应用待确认" in html
        else:
            assert "写回复检仍有本条违规" in html


@pytest.mark.parametrize("rejected", [False, True])
def test_clearance_pair_keeps_finding_object_and_actual_move_target(result, tmp_path, rejected):
    item = result["manual_suggestions"][0]
    item.update(rule_id="min_clearance", object="pad:0/track:7")
    action = {"rule_id": "min_clearance", "source_object": "pad:0/track:7", "target": "track:7",
              "action": "move", "status": "applied"}
    result["verification"].update(actions=[action], remaining_violations=[])
    result["writeback"]["output"] = "copy.eprj2"
    if rejected:
        result["writeback"]["manual_actions"] = [
            {"target": "track:7", "action": "move", "rule_id": "min_clearance", "reason": "写回几何不符"}]
    html = render(result, tmp_path)
    assert "pad:0/track:7" in html and "移动对象：track:7" in html
    if rejected:
        assert "被闸门拒绝：写回几何不符" in html
        assert "已确认并应用" not in html
    else:
        assert "已确认并应用" in html


def test_ordinary_manual_review_and_unrelated_move_do_not_confirm_suggestion(result, tmp_path):
    action = {"rule_id": "copper_to_board_edge", "target": "track:7", "action": "manual_review",
              "reason": "需要人工", "status": "manual_review"}
    result["plan"] = {"actions": [dict(action)]}
    result["verification"].update(actions=[action, dict(action, target="track:8", action="move", status="applied")],
                                  remaining_violations=[])
    result["writeback"]["output"] = "copy.eprj2"
    html = render(result, tmp_path)
    assert "suggestion-card" in html
    assert "已确认" not in html and "被闸门拒绝" not in html


def test_missing_unit_does_not_invent_a_conversion(result, tmp_path):
    del result["manual_suggestions"][0]["move"]["delta_mil"]
    html = render(result, tmp_path)
    assert "Δx：-0.254000 mm / —" in html
    assert "Δy：0.508000 mm / —" in html


def test_no_suggestions_keeps_existing_output_and_explicit_empty_overrides_plan(result, tmp_path):
    result["plan"] = {"manual_suggestions": deepcopy(result["manual_suggestions"])}
    del result["manual_suggestions"]
    assert "suggestion-card" in render(result, tmp_path)
    result["manual_suggestions"] = []
    empty = render(result, tmp_path)
    result.pop("plan")
    result.pop("manual_suggestions")
    assert render(result, tmp_path) == empty
    assert "suggestion-card" not in empty


class Cards(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.count = 0
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "article" and "suggestion-card" in attrs.get("class", "").split():
            self.count += 1
        assert not attrs.get("src")


def test_single_and_multi_reports_keep_suggestions_per_board(result, tmp_path, monkeypatch):
    def no_trial(*args, **kwargs):
        pytest.fail("recorded suggestions must not trigger another repair trial")

    monkeypatch.setattr("dfm_agent.report_html.plan", no_trial)
    board = Board()
    single = create_report(board, "input.json", tmp_path / "single.html", fix_result=result).read_text()
    assert Cards(single).count == 1
    other = Board()
    board.pcb_name, other.pcb_name = "A", "B"
    unavailable = deepcopy(result)
    unavailable["manual_suggestions"] = [{"rule_id": "other_rule", "object": "via:9",
                                          "status": "unavailable", "reason": "缺少板框"}]
    grouped = {"pcbs": [{"name": "B", "check": unavailable}, {"name": "A", "check": result}]}
    multi = create_multi_report([board, other], "input.json", tmp_path / "multi.html",
                                fix_result=grouped).read_text()
    assert Cards(multi).count == 2
    first, second = multi.split('id="pcb-2-fix-results"')
    assert "移动对象：track:7" in first and "缺少板框" not in first
    assert "缺少板框" in second and "移动对象：track:7" not in second
