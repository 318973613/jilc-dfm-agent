"""Drill findings retain their geometry and wall measurements in both previews."""

import copy
import xml.etree.ElementTree as ET

import pytest

from dfm_agent.models import Board, Pad, Via
from dfm_agent.render import render_svg
from dfm_agent.report_html import create_report
from dfm_agent.rules.engine import check

NS = {"s": "http://www.w3.org/2000/svg"}
OUTLINE = [[(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]]


def assert_annotations(root, report):
    for rule, name in (
        ("via_hole_spacing", "过孔孔间距不足"),
        ("pth_hole_spacing", "焊盘孔间距不足"),
        ("drill_to_board_edge", "孔壁到板边距离不足"),
    ):
        findings = [v for v in report["violations"] if v["rule_id"] == rule]
        for finding in findings:
            index = report["violations"].index(finding) + 1
            group = root.find(f".//*[@id='violation-{index}']")
            assert group.get("data-rule") == rule
            assert name in group.find("s:title", NS).text
            line = group.find("s:line[@class='drill-distance']", NS)
            coords = [float(line.get(attr)) for attr in ("x1", "y1", "x2", "y2")]
            if rule == "drill_to_board_edge":
                assert coords == pytest.approx([0.35, 5, 0, 5])
            else:
                points = [o["location"] for o in finding["objects"]]
                assert coords == pytest.approx([*points[0], *points[1]])
            text = group.find(".//s:text[@class='drill-measurement']", NS)
            assert text.text == f"{finding['measured_mm']:g} mm"
            assert text.get("fill") == line.get("stroke")
            assert "scale(1 -1)" in group.find("s:g", NS).get("transform")


@pytest.mark.parametrize("pair", ["via-via", "pad-pad", "via-pad"])
def test_drill_svg_and_html_annotations(pair, tmp_path):
    board = Board(board_outline=OUTLINE)
    for kind, xy, hole in zip(pair.split("-"), [(0.35, 5), (0.75, 5)], [0.2, 0.4], strict=True):
        if kind == "via":
            board.vias.append(Via(hole, hole + 0.4, "N", xy))
        else:
            board.pads.append(Pad("N", 12, xy, "ROUND", hole + 0.4, hole + 0.4, hole))
    report = check(board)
    spacing_rule = "via_hole_spacing" if pair == "via-via" else "pth_hole_spacing"
    assert {spacing_rule, "drill_to_board_edge"} <= {v["rule_id"] for v in report["violations"]}
    before_board, before_report = copy.deepcopy(board.to_dict()), copy.deepcopy(report)
    svg = render_svg(board, report)
    assert_annotations(ET.fromstring(svg), report)
    html = create_report(board, tmp_path / "board.json", tmp_path / "report.html").read_text(encoding="utf-8")
    embedded_svg = html[html.index("<svg") : html.index("</svg>") + len("</svg>")]
    assert_annotations(ET.fromstring(embedded_svg), report)
    for rule in (spacing_rule, "drill_to_board_edge"):
        assert f'data-rule="{rule}"' in html
    assert "孔壁到板边距离不足" in html[html.index("违规清单") :]
    assert board.to_dict() == before_board
    assert report == before_report


@pytest.mark.parametrize(
    "xy,edge,nearest",
    [
        ((2, 1), [(0, 0), (4, 4)], (1.5, 1.5)),
        ((-1, 2), [(0, 0), (4, 0)], (0, 0)),
        ((5, 2), [(0, 0), (4, 0)], (4, 0)),
        ((1, 2), [(0, 0), (0, 0)], (0, 0)),
    ],
)
def test_drill_edge_projects_onto_finite_segment(xy, edge, nearest):
    report = {"violations": [{"rule_id": "drill_to_board_edge", "location": xy, "edge_segment_mm": edge}]}
    root = ET.fromstring(render_svg(Board(), report))
    line = root.find(".//s:line[@class='drill-distance']", NS)
    assert [float(line.get(a)) for a in ("x1", "y1", "x2", "y2")] == pytest.approx([*xy, *nearest])


def test_spacing_legacy_object_references_and_missing_evidence():
    board = Board(vias=[Via(0.2, 0.6, "", (1, 2)), Via(0.4, 0.8, "", (1.4, 2))])
    report = {
        "violations": [
            {"rule_id": "via_hole_spacing", "object": "via:0/via:1", "measured_mm": 0.1},
            {"rule_id": "drill_to_board_edge", "object": "via:0"},
        ]
    }
    root = ET.fromstring(render_svg(board, report))
    assert root.find(".//*[@id='violation-1']/s:line", NS) is not None
    assert root.find(".//*[@id='violation-2']/s:circle", NS) is not None
    assert root.find(".//*[@id='violation-2']/s:line", NS) is None
