"""HTML reports keep optional angle screening separate from manufacturing findings."""

import re
import xml.etree.ElementTree as ET

from dfm_agent.models import Board, Track
from dfm_agent.report_html import create_report
from dfm_agent.rules.engine import check


def test_report_shows_heuristic_angle_and_marks_its_vertex(tmp_path):
    board = Board(
        tracks=[
            Track(0.2, 1, "N", [(0, 0), (3, 0)]),
            Track(0.2, 1, "N", [(0, 0), (3, 3)]),
        ]
    )

    findings = check(board, heuristics=True)
    assert findings["violations"] == []
    assert len(findings["heuristics"]) == 1
    html = create_report(board, "acute.json", tmp_path / "acute.html").read_text(encoding="utf-8")

    assert "违规清单（0）" in html
    assert "启发式提示（非制造违规）" in html
    assert "角度 / 筛查阈值" in html
    assert "45° / 90°" in html

    svg = re.search(r"<svg\b.*?</svg>", html, re.S).group(0)
    root = ET.fromstring(svg)
    marker = root.find(".//*[@id='heuristic-1']")
    assert marker is not None
    assert marker.get("class") == "heuristic"
    vertex = marker.find("{http://www.w3.org/2000/svg}circle")
    assert (vertex.get("cx"), vertex.get("cy")) == ("0", "0")


def test_report_without_heuristic_findings_is_byte_identical(tmp_path, monkeypatch):
    from dfm_agent import report_html
    from dfm_agent.rules.engine import check as engine_check

    board = Board()
    source = "no-heuristics.json"

    def check_without_findings(*args, **kwargs):
        kwargs["heuristics"] = False
        return engine_check(*args, **kwargs)

    def check_with_empty_screening(*args, **kwargs):
        kwargs["heuristics"] = True
        result = engine_check(*args, **kwargs)
        assert result["heuristics"] == []
        return result

    monkeypatch.setattr(report_html, "check", check_without_findings)
    baseline = create_report(board, source, tmp_path / "baseline.html").read_bytes()
    monkeypatch.setattr(report_html, "check", check_with_empty_screening)
    screened = create_report(board, source, tmp_path / "screened.html").read_bytes()

    assert screened == baseline
    assert "启发式提示".encode() not in screened
