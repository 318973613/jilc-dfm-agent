import json
import re
import subprocess
import sys
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

from dfm_agent.models import Board
from dfm_agent.report_html import create_report
from dfm_agent.rules.engine import check

ROOT = Path(__file__).resolve().parents[1]


class ReportParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.findings = 0
        self.inline_svg = 0
        self.offline_label = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "tr" and (attrs.get("id") or "").startswith("finding-"):
            self.findings += 1
        if tag == "svg":
            self.inline_svg += 1

    def handle_data(self, data):
        if "离线模板" in data:
            self.offline_label = True


def test_report_html_has_inline_svg_and_one_row_per_check_finding(tmp_path):
    source = ROOT / "tests/fixtures/bad_board.json"
    board = Board.from_json(source)
    destination = create_report(board, source, tmp_path / "report.html")
    parser = ReportParser()
    parser.feed(destination.read_text(encoding="utf-8"))
    assert parser.inline_svg == 1
    assert parser.findings == len(check(board)["violations"])


def test_report_agent_without_key_uses_marked_offline_template(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    source = ROOT / "tests/fixtures/bad_board.json"
    board = Board.from_json(source)
    destination = create_report(board, source, tmp_path / "agent.html", agent=True)
    parser = ReportParser()
    parser.feed(destination.read_text(encoding="utf-8"))
    assert parser.offline_label
    assert "尚未配置 API 密钥" not in destination.read_text(encoding="utf-8")
    assert "当前未配置 API 密钥" in destination.read_text(encoding="utf-8")


def test_report_cli_writes_html(tmp_path):
    source = ROOT / "tests/fixtures/bad_board.json"
    output = tmp_path / "cli-report.html"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "dfm_agent",
            "report",
            str(source),
            "--profile",
            "2layer",
            "--edge",
            "cnc",
            "-o",
            str(output),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    assert "HTML 报告已写入" in result.stdout
    assert "<!doctype html>" in output.read_text(encoding="utf-8")


def test_multi_report_disambiguates_duplicate_names_and_escapes_source(tmp_path):
    from dfm_agent.models import Track
    from dfm_agent.report_html import create_multi_report

    boards = [Board(tracks=[Track(0.08, 1, "N", [(0, 0), (1, 0)])]) for _ in range(2)]
    for index, board in enumerate(boards, 1):
        board.pcb_name = "PCB <重复>"
        board.pcb_index = index
    source = tmp_path / r"project\1<&.epro2"
    destination = create_multi_report(boards, source, tmp_path / "multi.html")
    text = destination.read_text(encoding="utf-8")
    assert "PCB：PCB &lt;重复&gt; (1)" in text
    assert "PCB：PCB &lt;重复&gt; (2)" in text
    assert r"project\1&lt;&amp;.epro2" in text


def test_report_discloses_trial_limit_and_keeps_all_findings(tmp_path):
    from dfm_agent.models import Track

    board = Board(tracks=[Track(0.08, 1, str(i), [(0, i * 2), (1, i * 2)]) for i in range(7)])
    output = create_report(board, "limited.json", tmp_path / "limited.html", max_auto_fix=4)
    text = output.read_text(encoding="utf-8")
    assert "每板最多自动试算 4 项候选" in text
    assert "超出的 3 项需人工复核" in text
    parser = ReportParser()
    parser.feed(text)
    assert parser.findings == 7


def test_report_defaults_to_unlimited_and_multi_budget_is_per_pcb(tmp_path):
    from dfm_agent.models import Track
    from dfm_agent.report_html import create_multi_report

    board = Board(tracks=[Track(0.08, 1, str(i), [(0, i * 3), (1, i * 3)]) for i in range(12)])
    text = create_report(board, "unlimited.json", tmp_path / "unlimited.html").read_text()
    assert text.count("通过：内存副本复验完成") == 12
    assert "每板最多自动试算" not in text
    text = create_multi_report([board, board], "multi.json", tmp_path / "multi-limit.html", max_auto_fix=1).read_text()
    assert text.count("通过：内存副本复验完成") == 2
    assert text.count("超出的 11 项需人工复核") == 2


class ComparisonParser(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.counts = {}
        self.row = None
        self.cell = None
        self.cells = []
        self.ids = []
        self.modified = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.ids.append(attrs["id"])
        if attrs.get("data-modified") == "true":
            self.modified.append(attrs["id"])
        if tag == "tr" and "data-before" in attrs:
            self.row = attrs["data-rule"]
            self.cells = []
        if tag in ("td", "th") and self.row is not None:
            self.cell = ""

    def handle_data(self, data):
        if self.cell is not None:
            self.cell += data

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.cells.append(self.cell)
            self.cell = None
        if tag == "tr" and self.row is not None:
            self.counts[self.row] = tuple(map(int, self.cells[1:3]))
            self.row = None


def assert_comparison_counts(html, before, after):
    parser = ComparisonParser(html)
    a = Counter(v["rule_id"] for v in before["violations"])
    b = Counter(v["rule_id"] for v in after["violations"])
    assert parser.counts == {
        **{rule: (a[rule], b[rule]) for rule in a.keys() | b.keys()},
        "total": (sum(a.values()), sum(b.values())),
    }
    assert len(parser.ids) == len(set(parser.ids))
    return parser


def test_report_fixed_compares_persisted_values_and_rechecks(tmp_path):
    from dfm_agent.models import Pad, Text, Track, Via

    before = Board(
        tracks=[Track(0.08, 1, "N", [(0, 0), (3, 0)])],
        vias=[Via(0.1, 0.2, "N", (10, 10))],
        pads=[Pad("N", 1, (20, 20), "RECT", 0.4, 0.4, 0.3)],
        texts=[Text(3, (30, 30), "<script>", 0.05, 0.5)],
    )
    after = Board.from_dict(before.to_dict())
    after.tracks[0].width = 0.3
    after.vias[0].diameter = 0.7
    after.pads[0].width = 0.9
    after.texts[0].height = 1.5
    fixed = tmp_path / "fixed.json"
    after.to_json(fixed)
    output = create_report(
        before,
        "original.json",
        tmp_path / "comparison.html",
        fixed=fixed,
        profile="4layer",
        edge="vcut",
        process="fpc",
        max_auto_fix=0,
    )
    html = output.read_text(encoding="utf-8")
    parser = assert_comparison_counts(
        html,
        check(before, profile="4layer", edge="vcut", process="fpc"),
        check(after, profile="4layer", edge="vcut", process="fpc"),
    )
    assert set(parser.modified) == {
        f"{side}-{kind}-0" for side in ("before", "after") for kind in ("track", "via", "pad", "text")
    }
    assert "0.08 mm → 0.3 mm" in html
    assert 'data-field="diameter"' in html and 'data-field="height"' in html
    assert "修复前后对比" in html and "复检结果：" in html
    assert "<script>" not in html
    assert ".comparison-drawings{grid-template-columns:1fr}" in html
    assert before.tracks[0].width == 0.08


def test_try_report_comparison_matches_two_checks_and_writeback(tmp_path):
    from dfm_agent.parser import parse

    directory = tmp_path / "try"
    subprocess.run(
        [sys.executable, "-m", "dfm_agent", "try", "-o", str(directory)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    before = check(parse(directory / "demo.eprj2"), profile="auto")
    after = check(parse(directory / "demo_fixed.eprj2"), profile="auto")
    html = (directory / "report.html").read_text(encoding="utf-8")
    assert_comparison_counts(html, before, after)
    assert "修复前后对比" in html
    applied = json.loads((directory / "fix_apply.json").read_text(encoding="utf-8"))
    for action in applied["verification"]["actions"]:
        if action["status"] == "applied":
            assert f'data-target="{action["target"]}"' in html


def test_report_fixed_rejects_unrelated_object_geometry(tmp_path):
    import pytest

    from dfm_agent.models import Track

    before = Board(tracks=[Track(0.08, 1, "N", [(0, 0), (1, 0)])])
    after = Board(tracks=[Track(0.3, 1, "OTHER", [(0, 0), (1, 0)])])
    fixed = tmp_path / "other.json"
    after.to_json(fixed)
    with pytest.raises(ValueError, match="对象身份"):
        create_report(before, "original.json", tmp_path / "report.html", fixed=fixed)


def test_multi_comparison_matches_pcb_ids_when_copy_order_changes(tmp_path):
    import sqlite3

    from dfm_agent.parser import parse_all
    from dfm_agent.report_html import create_multi_report

    def project(path, widths):
        with sqlite3.connect(path) as db:
            db.execute("CREATE TABLE documents (uuid TEXT, docType INTEGER, display_title TEXT, dataStr TEXT)")
            for identity, width in widths:
                records = [["DOCTYPE", "PCB"], ["LINE", "line", 0, "N", 1, 0, 0, 500, 0, width]]
                db.execute(
                    "INSERT INTO documents VALUES (?, 3, ?, ?)",
                    (identity, "同名板", "\n".join(json.dumps(r) for r in records)),
                )

    source, fixed = tmp_path / "original.eprj2", tmp_path / "fixed.eprj2"
    project(source, [("a", 1), ("b", 10)])
    project(fixed, [("b", 10), ("a", 10)])
    boards = parse_all(source)
    after = {b.pcb_id: b for b in parse_all(fixed)}
    html = create_multi_report(boards, source, tmp_path / "multi.html", fixed=fixed).read_text()
    assert html.count("修复前后对比") == 2
    assert len(ComparisonParser(html).ids) == len(set(ComparisonParser(html).ids))
    sections = html.split('<section class="pcb-report">')[1:]
    for board, section in zip(boards, sections, strict=False):
        assert_comparison_counts(section, check(board), check(after[board.pcb_id]))
    assert "未检测到已写回的尺寸变化" in html


def test_report_is_self_contained_without_external_assets(tmp_path):
    board = Board.from_json(ROOT / "tests/fixtures/bad_board.json")
    html = create_report(board, "offline.json", tmp_path / "offline.html").read_text()

    class Assets(HTMLParser):
        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            assert tag not in {"iframe", "link"}
            assert not attrs.get("src")
            if tag in {"image", "use"}:
                reference = attrs.get("href", attrs.get("xlink:href", ""))
                assert not reference or reference.startswith(("#", "data:"))

    Assets().feed(html)
    assert "@import" not in html
    # SVG gradients, filters and clips reference local fragments, never the network.
    references = re.findall(r"url\((.*?)\)", html, re.IGNORECASE)
    assert references
    assert all(re.fullmatch(r"#[A-Za-z_][\w.-]*", ref.strip()) for ref in references)
    assert "<style>" in html and '<svg ' in html


def test_report_filter_contains_every_rule_and_preserves_no_js_findings(tmp_path):
    board = Board.from_json(ROOT / "tests/fixtures/bad_board.json")
    html = create_report(board, "filters.json", tmp_path / "filters.html").read_text()
    report = check(board)
    assert '<select data-rule-filter>' in html
    assert '<option value="">全部规则</option>' in html
    for rule in {v["rule_id"] for v in report["violations"]}:
        assert f'<option value="{rule}">' in html
        assert f'data-finding-rule="{rule}"' in html
    assert '<noscript>' in html
    assert ' hidden' not in html
    parser = ReportParser()
    parser.feed(html)
    assert parser.findings == len(report["violations"])


def test_report_supports_dark_mode_print_and_chinese_fonts(tmp_path):
    html = create_report(Board(), "empty.json", tmp_path / "empty.html").read_text()
    assert '@media(prefers-color-scheme:dark)' in html
    assert '@media print' in html
    assert '"PingFang SC"' in html and '"Microsoft YaHei"' in html
    assert '整改通过率 100%' in html
    assert '未发现违规' in html
    assert '<details><summary>规则来源与阈值' in html


def test_manual_suggestions_visible_without_automatic_actions():
    from dfm_agent.report_html import _fix_html

    item = {"object": "pad:0", "rule_id": "min_clearance", "status": "unavailable", "reason": "人工检查 <焊盘>"}
    html = _fix_html({"actions": [], "manual_suggestions": [item]}, {"actions": []})
    assert "人工处理建议" in html
    assert "人工检查 &lt;焊盘&gt;" in html


def test_report_shows_red_and_yellow_tier_metrics_and_tier_filter_buttons(tmp_path):
    board = Board.from_json(ROOT / "tests/fixtures/bad_board.json")
    report = check(board)
    html = create_report(board, "tiers.json", tmp_path / "tiers.html").read_text(encoding="utf-8")
    counts = Counter(v.get("tier", "below_recommended") for v in report["violations"])

    assert 'data-tier-count="below_limit">' in html
    assert f'data-tier-count="below_limit"><span>低于加工极限</span> <strong>{counts["below_limit"]}</strong>' in html
    assert (
        f'data-tier-count="below_recommended"><span>低于推荐</span> '
        f'<strong>{counts["below_recommended"]}</strong>' in html
    )
    assert 'data-tier-filter="" aria-pressed="true">全部</button>' in html
    assert 'data-tier-filter="below_limit" aria-pressed="false">仅极限</button>' in html
    assert 'data-tier-filter="below_recommended" aria-pressed="false">仅推荐</button>' in html
    assert all(f'data-tier="{v.get("tier", "below_recommended")}"' in html for v in report["violations"])


def test_report_finding_rows_show_separate_values_consequences_and_sources(tmp_path):
    board = Board.from_json(ROOT / "tests/fixtures/bad_board.json")
    report = check(board)
    html = create_report(board, "evidence.json", tmp_path / "evidence.html").read_text(encoding="utf-8")

    assert "<th>测量值</th><th>推荐值</th><th>加工极限</th><th>后果与来源</th>" in html
    for item in report["violations"]:
        assert _mm_for_test(item["measured_mm"]) in html
        assert _mm_for_test(item["threshold_mm"]) in html
        assert _mm_for_test(item["limit"]) in html
        assert item["consequence"] in html
        if item["source"].startswith("https://"):
            assert f'href="{item["source"]}"' in html
        if item.get("limit_source_url"):
            assert f'href="{item["limit_source_url"]}"' in html
    assert "官方后果原话：未收录" in html
    assert '<q>外径必须比内径大0.1mm' in html


def _mm_for_test(value):
    return "—" if value is None else f"{value:g} mm"


def test_report_tier_filter_is_client_side_combined_and_mobile_readable(tmp_path):
    board = Board.from_json(ROOT / "tests/fixtures/bad_board.json")
    html = create_report(board, "mobile.json", tmp_path / "mobile.html").read_text(encoding="utf-8")

    assert '<script type="text/javascript">' in html
    assert "card.dataset.findingRule !== select.value" in html
    assert "row.dataset.tier !== tier" in html
    assert "row.hidden = Boolean((select.value" in html
    assert "aria-pressed" in html
    assert ".findings td::before{content:attr(data-label)" in html
    assert ".findings table,.findings tbody,.findings tr,.findings td{display:block" in html
    assert "tier-filters" in html
    assert '<script src=' not in html and '<link ' not in html
