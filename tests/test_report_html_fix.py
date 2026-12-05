"""Fix-result fixtures come from the public CLI on a repository-generated PCB."""

import hashlib
import json
import subprocess
import sys
from copy import deepcopy
from html.parser import HTMLParser
from pathlib import Path

import pytest

from dfm_agent.parser import parse
from dfm_agent.quickstart import generate_demo
from dfm_agent.report_html import create_multi_report, create_report
from dfm_agent.rules.engine import check

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def applied_demo(tmp_path_factory):
    directory = tmp_path_factory.mktemp("report-fix")
    source = generate_demo(directory / "demo.eprj2")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    completed = subprocess.run(
        [sys.executable, "-m", "dfm_agent", "fix", str(source), "--apply",
         "-o", str(directory / "fixed.eprj2"), "--format", "json"],
        cwd=ROOT, capture_output=True, text=True, check=True, timeout=60,
    )
    result_path = directory / "fix_apply.json"
    result_path.write_text(completed.stdout, encoding="utf-8")
    assert hashlib.sha256(source.read_bytes()).hexdigest() == digest
    return source, json.loads(completed.stdout), result_path, digest


class FixRows(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.states = []
        self.groups = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "tr" and "data-fix-status" in attrs:
            self.states.append(attrs["data-fix-status"])
        if "data-fix-rule" in attrs:
            self.groups.append((attrs["data-fix-rule"], attrs["data-fix-tier"]))
        assert not attrs.get("src")
        assert tag != "link"


def test_real_apply_result_counts_statuses_and_hash(applied_demo, tmp_path, monkeypatch):
    source, result, result_path, digest = applied_demo
    board = parse(source)

    def no_trial(*args, **kwargs):
        pytest.fail("reading a recorded result must not run another repair trial")

    monkeypatch.setattr("dfm_agent.report_html.plan", no_trial)
    html = create_report(board, source, tmp_path / "result.html", fix_result=result_path,
                         source_sha256=digest).read_text()
    rows = FixRows(html)
    assert sorted(rows.states) == ["manual_review", "manual_review", "written", "written"]
    assert set(rows.groups) == {(v["rule_id"], v["tier"]) for v in check(board)["violations"]}
    assert '原文件 SHA-256 是否不变：<strong>是</strong>' in html
    assert '修前 → 修后：<strong>4 → 2</strong>' in html
    assert '写回项数：<strong>2</strong>' in html
    assert "离线结果，桌面 DRC 待验证" in html
    assert "内存试算 · 未写回工程" not in html
    for action in result["verification"]["actions"]:
        assert action["reason"] in html
    assert 'data-fix-status-filter' in html and 'data-fix-rule-filter' in html and 'data-fix-tier-filter' in html
    assert 'row.dataset.fixStatus !== status.value' in html
    assert 'card.dataset.fixRule !== rule.value' in html
    assert 'card.dataset.fixTier !== tier.value' in html
    assert '<noscript>' in html and ' hidden' not in html


def test_cli_fixed_accepts_apply_json(applied_demo, tmp_path):
    source, _, result_path, _ = applied_demo
    output = tmp_path / "cli.html"
    subprocess.run(
        [sys.executable, "-m", "dfm_agent", "report", str(source), "--fixed", str(result_path), "-o", str(output)],
        cwd=ROOT, capture_output=True, text=True, check=True, timeout=60,
    )
    html = output.read_text()
    assert len(FixRows(html).states) == 4
    assert "无法确认（缺少修前 SHA-256 或原文件）" in html


def test_result_uses_verification_reason_and_writeback_rejection(applied_demo, tmp_path):
    source, original, _, _ = applied_demo
    result = deepcopy(original)
    actions = result["verification"]["actions"]
    actions[0].update(status="rolled_back", reason="回滚：复检新增 <间距> & 风险")
    result["writeback"]["manual_actions"] = [
        {"target": "via:0", "action": "increase_via_diameter", "reason": "写回不支持 <VIA>"},
    ]
    html = create_report(parse(source), source, tmp_path / "reject.html", fix_result=result).read_text()
    assert sorted(FixRows(html).states) == ["manual_review"] * 3 + ["rolled_back"]
    assert "回滚：复检新增 &lt;间距&gt; &amp; 风险" in html
    assert "写回不支持 &lt;VIA&gt;" in html
    assert '写回项数：<strong>0</strong>' in html
    assert '<VIA>' not in html


@pytest.mark.parametrize("missing", ["output", "remaining", "action", "still_present"])
def test_incomplete_confirmation_never_claims_written(applied_demo, tmp_path, missing):
    source, original, _, _ = applied_demo
    result = deepcopy(original)
    if missing == "output":
        result["writeback"]["output"] = None
    elif missing == "remaining":
        del result["verification"]["remaining_violations"]
    elif missing == "action":
        result["verification"]["actions"] = []
    else:
        result["verification"]["remaining_violations"] = check(parse(source))["violations"]
    html = create_report(parse(source), source, tmp_path / "incomplete.html", fix_result=result).read_text()
    assert FixRows(html).states == ["manual_review"] * 4
    assert '写回项数：<strong>0</strong>' in html


def test_hash_mismatch_and_dry_run_rejected(applied_demo, tmp_path):
    source, original, _, _ = applied_demo
    html = create_report(parse(source), source, tmp_path / "changed.html", fix_result=original,
                         source_sha256="0" * 64).read_text()
    assert "否（原文件与修前基准不同）" in html
    result = deepcopy(original)
    del result["writeback"]
    with pytest.raises(ValueError, match="fix --apply"):
        create_report(parse(source), source, tmp_path / "dry.html", fix_result=result)


def test_grouped_result_matches_names_and_keeps_filters_per_board(applied_demo, tmp_path):
    source, result, _, digest = applied_demo
    boards = [parse(source), parse(source)]
    for index, board in enumerate(boards, 1):
        board.pcb_name = "重复"
        board.pcb_index = index
    grouped = {"pcbs": [{"name": f"重复 ({i})", "check": result} for i in (2, 1)]}
    html = create_multi_report(boards, source, tmp_path / "multi.html", fix_result=grouped,
                               source_sha256=digest).read_text()
    assert len(FixRows(html).states) == 8
    assert html.count('id="pcb-1-fix-results"') == html.count('id="pcb-2-fix-results"') == 1
    assert "document.querySelectorAll('.fix-results').forEach" in html
    grouped["pcbs"][0]["name"] = "其他板"
    with pytest.raises(ValueError, match="无法唯一匹配"):
        create_multi_report(boards, source, tmp_path / "invalid.html", fix_result=grouped)
