from html.parser import HTMLParser
from pathlib import Path
import subprocess
import sys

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
    result = subprocess.run([sys.executable, "-m", "dfm_agent", "report", str(source),
                             "--profile", "2layer", "--edge", "cnc", "-o", str(output)],
                            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True)
    assert "HTML 报告已写入" in result.stdout
    assert "<!doctype html>" in output.read_text(encoding="utf-8")


def test_multi_report_disambiguates_duplicate_names_and_escapes_source(tmp_path):
    from dfm_agent.models import Track
    from dfm_agent.report_html import create_multi_report
    boards = [Board(tracks=[Track(.08, 1, 'N', [(0, 0), (1, 0)])]) for _ in range(2)]
    for index, board in enumerate(boards, 1):
        board.pcb_name = 'PCB <重复>'
        board.pcb_index = index
    source = tmp_path / r'project\1<&.epro2'
    destination = create_multi_report(boards, source, tmp_path / 'multi.html')
    text = destination.read_text(encoding='utf-8')
    assert 'PCB：PCB &lt;重复&gt; (1)' in text
    assert 'PCB：PCB &lt;重复&gt; (2)' in text
    assert r'project\1&lt;&amp;.epro2' in text


def test_report_discloses_trial_limit_and_keeps_all_findings(tmp_path):
    from dfm_agent.models import Track
    board = Board(tracks=[Track(.08, 1, str(i), [(0, i * 2), (1, i * 2)])
                          for i in range(7)])
    output = create_report(board, 'limited.json', tmp_path / 'limited.html', max_auto_fix=4)
    text = output.read_text(encoding='utf-8')
    assert '每板最多自动试算 4 项候选' in text
    assert '超出的 3 项需人工复核' in text
    parser = ReportParser()
    parser.feed(text)
    assert parser.findings == 7


def test_report_defaults_to_unlimited_and_multi_budget_is_per_pcb(tmp_path):
    from dfm_agent.models import Track
    from dfm_agent.report_html import create_multi_report
    board = Board(tracks=[Track(.08, 1, str(i), [(0, i * 3), (1, i * 3)])
                          for i in range(12)])
    text = create_report(board, 'unlimited.json', tmp_path / 'unlimited.html').read_text()
    assert text.count('通过：内存副本复验完成') == 12
    assert '每板最多自动试算' not in text
    text = create_multi_report([board, board], 'multi.json', tmp_path / 'multi-limit.html',
                               max_auto_fix=1).read_text()
    assert text.count('通过：内存副本复验完成') == 2
    assert text.count('超出的 11 项需人工复核') == 2
