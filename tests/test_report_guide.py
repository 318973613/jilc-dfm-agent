"""HTML guides describe only the authoritative, final remaining findings."""

import json
import subprocess
import sys
from copy import deepcopy
from html import escape
from html.parser import HTMLParser
from pathlib import Path

import pytest

from dfm_agent.manual_guide import build_guide
from dfm_agent.models import Board, Pad, Track
from dfm_agent.parser import parse
from dfm_agent.report_html import _manual_guide_html, create_report
from dfm_agent.rules.engine import check

ROOT = Path(__file__).resolve().parents[1]


class GuideParser(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.in_guide = False
        self.sections = 0
        self.items = []
        self.tags = []
        self.text = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "section" and attrs.get("class") == "manual-guide":
            self.in_guide = True
            self.sections += 1
        if self.in_guide:
            self.tags.append(tag)
            if tag == "details":
                assert "open" not in attrs
                self.items.append(attrs["data-guide-item"])

    def handle_endtag(self, tag):
        if tag == "section":
            self.in_guide = False

    def handle_data(self, data):
        if self.in_guide:
            self.text.append(data)


@pytest.mark.parametrize("project_format", ["eprj2", "eprj3"])
@pytest.mark.parametrize("moves, expected", [(None, 2), ("", 0), ("track:1", 1)])
def test_try_report_manual_guide(tmp_path, project_format, moves, expected):
    output = tmp_path / "demo"
    args = ["--accept-moves=" + moves] if moves is not None else []
    completed = subprocess.run(
        [sys.executable, "-m", "dfm_agent", "try", "--format", project_format, *args, "-o", str(output)],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True, timeout=60,
    )
    assert "请打开" in completed.stdout
    summary = json.loads((output / "summary.json").read_text(encoding="utf-8"))
    assert (summary["violations_before"], summary["violations_after"]) == (4, expected)
    assert summary["original_unchanged"]
    html = (output / "report.html").read_text(encoding="utf-8")
    parser = GuideParser(html)
    assert parser.sections == 1
    assert len(parser.items) == expected
    text = "\n".join(parser.text)
    assert "人工修复清单" in text
    if not expected:
        assert "无需人工修复" in text
        assert "table" not in parser.tags
        return
    assert "无需人工修复" not in text
    assert "按类别汇总" in text
    assert "table" in parser.tags and "ol" in parser.tags
    if moves is None:
        assert html.index("复检结果：") < html.index('<section class="manual-guide">')
    for label in ("定位", "不能自动修复的原因", "嘉立创EDA操作步骤", "加工后果"):
        assert parser.text.count(label) == expected
    # Compare content with the existing guide functions on the final geometry.
    guide = build_guide(parse(output / f"demo_fixed.{project_format}"))
    assert guide["total"] == expected
    for item in guide["items"]:
        assert item["object"] in text
        assert item["consequence"] in text
        assert all(step in text for step in item["manual_steps"])
    assert "min_track_width" not in text and "min_via_annular_ring" not in text


def test_guide_uses_persisted_remaining_without_another_trial(tmp_path, monkeypatch):
    board = Board(tracks=[Track(.08, 1, "N", [(0, 0), (2, 0)])])
    fixed = tmp_path / "fixed.json"
    board.to_json(fixed)

    def no_trial(*args, **kwargs):
        pytest.fail("manual guide must not run a second repair trial")

    monkeypatch.setattr("dfm_agent.manual_guide.plan", no_trial)
    monkeypatch.setattr("dfm_agent.manual_guide.apply_plan", no_trial)
    html = create_report(board, "source.json", tmp_path / "report.html", fixed=fixed).read_text(encoding="utf-8")
    parser = GuideParser(html)
    assert len(parser.items) == 1
    assert "无需人工修复" not in parser.text
    assert "track:0" in "\n".join(parser.text)


def test_guide_escapes_all_dynamic_text(monkeypatch):
    from dfm_agent import manual_guide
    from dfm_agent.render import RULE_NAMES

    unsafe = '\"<script>alert(1)</script>&\' &quot;'
    board = Board(tracks=[Track(.08, 1, unsafe, [(0, 0), (2, 0)])])
    board.tracks[0].source_id = unsafe
    report = check(board)
    item = report["violations"][0]
    item.update(consequence=unsafe, approximation=unsafe)
    monkeypatch.setitem(RULE_NAMES, item["rule_id"], unsafe)
    original_steps = manual_guide._steps
    monkeypatch.setattr(manual_guide, "_steps", lambda *args: [*original_steps(*args), unsafe])
    actions = [{"rule_id": item["rule_id"], "target": item["object"], "status": "manual_review", "reason": unsafe}]
    html = _manual_guide_html(board, [item], actions, report)
    assert unsafe not in html
    assert escape(unsafe, quote=True) in html
    parser = GuideParser(html)
    assert "script" not in parser.tags
    assert "\n".join(parser.text).count(unsafe) >= 5  # Rule, reason, step, consequence and approximation.
    assert unsafe in "\n".join(parser.text)


def test_unknown_remaining_is_not_reported_as_zero():
    assert _manual_guide_html(None, None, [], {}) == ""


@pytest.mark.parametrize("x", [0, .3, 4])
def test_report_reuses_joint_hole_steps_without_changing_findings(x):
    pad = Pad("GND", 12, (x, 5), "ROUND", .95, .95, .75, "J1")
    pad.plated, pad.hole_shape = True, "ROUND"
    board = Board(pads=[pad], board_outline=[[(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]])
    report = check(board)
    original = deepcopy(report)
    guide = build_guide(board, as_is=True)
    assert guide["hole_card_count"] == 1
    text = "\n".join(GuideParser(_manual_guide_html(board, report["violations"], [], report)).text)
    for item in guide["items"]:
        assert all(step in text for step in item["manual_steps"])
        assert all(reason in text for reason in item["cannot_auto_fix"])
    if guide["hole_cards"][0]["castellated_candidate"]:
        assert "向板内移动" not in text
        assert "下单选择半孔工艺" in text
    assert report == original


def test_zero_auto_budget_keeps_auto_fixable_findings_in_guide(tmp_path):
    board = Board(tracks=[Track(.08, 1, "N", [(0, 0), (2, 0)])])
    html = create_report(board, "source.json", tmp_path / "limited.html", max_auto_fix=0).read_text(encoding="utf-8")
    assert len(GuideParser(html).items) == 1
