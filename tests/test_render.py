"""The preview must expose model geometry without silently repairing it."""

import copy
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace

import pytest

from dfm_agent.models import Board, Pad, Text, Track, Via
from dfm_agent.render import convert_png, render, render_svg
from dfm_agent.rules.engine import check

NS = {"s": "http://www.w3.org/2000/svg"}
FIXTURE = Path(__file__).parent / "fixtures/bad_board.json"


def test_fixture_svg_counts_and_valid_xml(tmp_path):
    board = Board.from_json(FIXTURE)
    report = check(board)
    before, report_before = copy.deepcopy(board.to_dict()), copy.deepcopy(report)
    output = render(board, tmp_path / "preview.svg", report)
    root = ET.parse(output).getroot()
    assert root.tag == f"{{{NS['s']}}}svg"
    for kind, count in (
        ("track", len(board.tracks)),
        ("via", len(board.vias)),
        ("violation", len(report["violations"])),
    ):
        assert len(root.findall(f".//*[@class='{kind}']")) == count
    assert "走线宽度不足" in output.read_text(encoding="utf-8")
    assert board.to_dict() == before
    assert report == report_before


def test_track_width_layers_and_y_direction():
    board = Board(tracks=[Track(0.08, 1, "<&", [(1, -2), (3, -4)]), Track(0.5, 2, "B", [(5, 6), (7, 8)])])
    root = ET.fromstring(render_svg(board))
    top, bottom = root.find(".//*[@id='track-0']"), root.find(".//*[@id='track-1']")
    assert top.get("stroke-width") == "0.08"
    assert bottom.get("stroke-width") == "0.5"
    assert top.get("stroke") != bottom.get("stroke")
    assert top.get("points") == "1,-2 3,-4"  # Source points are preserved.
    geometry = root.find(".//*[@id='geometry']")
    assert geometry.get("data-y-axis") == "up"
    sx, sy = map(float, geometry.get("transform").split("scale(")[1].rstrip(")").split())
    assert sx > 0 and sy == -sx
    assert top.find("s:title", NS).text.startswith("走线 0，网络 <&")


def test_pads_via_and_text_shapes_and_dimensions():
    board = Board(
        pads=[
            Pad("A", 1, (2, 3), "RECT", 2, 1),
            Pad("B", 2, (4, 5), "ELLIPSE", 3, 2, 0.6),
            Pad("C", 1, (8, 9), "OVAL", 4, 2),
            Pad("D", 1, (10, 11)),
        ],
        vias=[Via(0.3, 0.7, "V", (-1, -2))],
        texts=[Text(3, (7, -8), "中文<&\x01\n第二行", height=1.2), Text(4, (1, 2), "缺少字高", height=0)],
    )
    root = ET.fromstring(render_svg(board))
    rect = root.find(".//*[@id='pad-0']/s:rect", NS)
    assert (rect.get("x"), rect.get("y"), rect.get("width"), rect.get("height")) == ("1", "2.5", "2", "1")
    ellipse = root.find(".//*[@id='pad-1']/s:ellipse", NS)
    assert (ellipse.get("rx"), ellipse.get("ry")) == ("1.5", "1")
    assert root.find(".//*[@id='pad-1']/s:circle", NS).get("r") == "0.3"
    assert root.find(".//*[@id='pad-2']/s:rect", NS).get("rx") == "1"
    assert root.find(".//*[@id='pad-3']").get("data-geometry") == "unknown"
    via = root.findall(".//*[@id='via-0']/s:circle", NS)
    assert [n.get("r") for n in via] == ["0.35", "0.15"]
    text = root.find(".//*[@id='text-0']")
    assert text.get("font-size") == "1.2"
    assert [t.text for t in text] == ["中文<&", "第二行"]
    assert root.find(".//*[@id='text-1']").get("data-font-size-fallback") == "1mm"


def test_outline_stays_open_and_arc_replaces_parser_chord():
    arc = {"start": (0, 0), "end": (4, 0), "angle": 180, "width": 0.25, "layer": 1}
    board = Board(
        tracks=[Track(0.25, 1, "A", [(0, 0), (4, 0)])],
        arcs=[arc, dict(arc, layer=11, angle=-270)],
        board_outline=[[(0, 0), (80, 60)], [(0, 0), (0, 5), (5, 5)]],
    )
    root = ET.fromstring(render_svg(board))
    outlines = root.findall(".//*[@class='board-outline']")
    assert len(outlines) == 3
    assert root.find(".//*[@id='outline-0']").tag.endswith("polyline")
    assert root.find(".//*[@id='outline-0']").get("points") == "0,0 80,60"
    tracks = root.findall(".//*[@class='track']")
    assert len(tracks) == 1 and tracks[0].tag.endswith("path")
    assert tracks[0].get("d") == "M 0 0 A 2 2 0 0 1 4 0"
    assert " 0 1 0 " in root.find(".//*[@id='arc-1']").get("d")


def test_pour_contours_and_unsupported_native_path():
    board = Board(
        pours=[
            {"layer": 1, "points": [(0, 0), (3, 0), (0, 3)]},
            {"layer": 2, "path": [[(4, 0), (6, 0), (6, 3)], [(4.5, 1), (5, 1), (5, 2)]]},
            {"path": ["R", 0, 0, 1000, 1000, 0, 0]},
        ]
    )
    root = ET.fromstring(render_svg(board))
    assert len(root.findall(".//*[@class='pour']")) == 2
    assert len(root.findall(".//*[@class='pour']/s:polygon", NS)) == 3
    assert "路径未归一，未绘制" in "".join(root.itertext())


def test_findings_without_location_and_empty_board():
    board = Board(vias=[Via(0.2, 0.4, "A", (1, -3))])
    report = {
        "violations": [
            {"object": "via:0", "rule_id": "min_via_hole", "severity": "error"},
            {"object": "missing:99", "rule_id": "future_rule"},
        ]
    }
    root = ET.fromstring(render_svg(board, report))
    circle = root.find(".//*[@id='violation-1']/s:circle", NS)
    assert circle.get("cx") == "1" and circle.get("cy") == "-3"
    assert root.find(".//*[@id='violation-2']") is None
    assert "（无坐标）" in "".join(root.itertext())
    empty = ET.fromstring(render_svg(Board()))
    assert "未加载检查报告" in "".join(empty.itertext())
    assert all(float(n) >= 0 for n in empty.get("viewBox").split())


def test_png_without_optional_converter(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "cairosvg", None)
    monkeypatch.setattr("dfm_agent.render.shutil.which", lambda _: None)
    svg = render(Board(), tmp_path / "preview.svg")
    assert convert_png(svg) is None
    assert svg.is_file() and not svg.with_suffix(".png").exists()


def test_png_cairosvg_and_no_overwrite(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setitem(sys.modules, "cairosvg", SimpleNamespace(svg2png=lambda **kw: calls.append(kw)))
    svg = tmp_path / "preview.svg"
    assert convert_png(svg) == svg.with_suffix(".png")
    assert calls == [{"url": str(svg), "write_to": str(svg.with_suffix(".png"))}]
    with pytest.raises(ValueError, match="覆盖 SVG"):
        convert_png(svg, svg)


def test_png_rsvg(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setitem(sys.modules, "cairosvg", None)
    monkeypatch.setattr("dfm_agent.render.shutil.which", lambda _: "/usr/bin/rsvg-convert")
    monkeypatch.setattr("dfm_agent.render.subprocess.run", lambda args, **kw: calls.append((args, kw)))
    svg, png = tmp_path / "in.svg", tmp_path / "out.png"
    assert convert_png(svg, png) == png
    assert calls[0][0] == ["/usr/bin/rsvg-convert", "-o", str(png), str(svg)]
    assert calls[0][1]["check"] is True


def test_default_pcb_theme_solder_mask_and_materials():
    board = Board(
        board_outline=[[(0, 0), (10, 0), (10, 8), (0, 8), (0, 0)]],
        tracks=[Track(0.2, 1, "TOP", [(1, 1), (3, 1)]), Track(0.2, 2, "BOTTOM", [(1, 2), (3, 2)])],
        pads=[Pad("P", 1, (4, 4), "RECT", 1, 2)],
        vias=[Via(0.3, 0.7, "V", (5, 5))],
        texts=[Text(3, (2, 6), "R1", height=1)],
    )
    root = ET.fromstring(render_svg(board))
    assert root.find(".//*[@id='solder-mask']/s:stop", NS).get("stop-color") == "#20563f"
    mask = root.find(".//*[@id='board-substrate']/s:path", NS)
    assert mask.get("fill") == "url(#solder-mask)"
    assert mask.get("filter") == "url(#mask-depth)"
    assert root.find(".//*[@id='track-0']").get("stroke") == "#e8bc63"
    assert root.find(".//*[@id='track-1']").get("stroke") == "#cb804b"
    assert root.find(".//*[@id='pad-0']/s:rect", NS).get("fill") == "url(#pad-gold)"
    assert root.find(".//*[@id='via-0']/s:circle[@class='drill']", NS).get("fill") == "#080f12"
    assert root.get("data-theme") == "pcb"
    assert 'svg[data-theme="pcb"] .changed-object' in root.find("s:style", NS).text
    assert root.find(".//*[@id='pcb-workspace']") is not None
    assert "mm" in "".join(root.find(".//*[@id='pcb-workspace']").itertext())
    assert 'data-modified="true"' in root.find("s:style", NS).text
    assert "#53efff" in root.find("s:style", NS).text


def test_plain_theme_preserves_legacy_appearance_and_write_api(tmp_path):
    board = Board.from_json(FIXTURE)
    root = ET.parse(render(board, tmp_path / "plain.svg", check(board), theme="plain")).getroot()
    assert root.find("s:rect", NS).get("fill") == "#ffffff"
    assert root.find(".//*[@id='track-0']").get("stroke") == "#c73535"
    assert root.find(".//*[@id='via-0']/s:circle[@class='drill']", NS).get("fill") == "#ffffff"
    assert root.find(".//*[@id='legend']").get("transform") == "translate(870 32)"
    assert root.find(".//*[@id='board-substrate']") is None
    assert root.find("s:style", NS) is None


@pytest.mark.parametrize("theme", ["pcb", "plain"])
def test_numbers_have_at_most_four_decimal_places(theme):
    import re

    noise = 0.09760000000000002
    board = Board(tracks=[Track(noise, 1, "N", [(noise, 2 / 3), (1 / 3, 4 / 3)])])
    report = {
        "violations": [{"object": "track:0", "measured_mm": noise, "threshold_mm": 1 / 3}],
        "heuristics": [{"object": "track:0", "angle_degrees": 33.333333333333336}],
    }
    svg = render_svg(board, report, theme=theme)
    assert "0.0976" in svg and "33.3333°" in svg
    assert "0.09760000000000002" not in svg
    assert not re.search(r"\d+\.\d{5,}", svg)
    assert "0.0976 / 0.3333 mm" in svg


def test_pcb_preserves_all_legacy_ids_classes_and_data_attributes():
    from dfm_agent.models import CopperPolygon

    board = Board.from_json(FIXTURE)
    board.copper_polygons.append(CopperPolygon("GND", 2, [[(1, 1), (3, 1), (2, 2)]]))
    board.pours.append({"layer": 1, "points": [(0, 0), (1, 0), (0, 1)]})
    board.pads.append(Pad("UNKNOWN", 1, (2, 3)))
    report = check(board)
    plain = ET.fromstring(render_svg(board, report, theme="plain"))
    pcb = ET.fromstring(render_svg(board, report))
    for old in plain.iter():
        if not old.get("id"):
            continue
        new = pcb.find(f".//*[@id='{old.get('id')}']")
        assert new is not None
        for name, value in old.attrib.items():
            if name == "class" or name.startswith("data-"):
                assert new.get(name) == value
    assert len([n.get("id") for n in pcb.iter() if n.get("id")]) == len(
        {n.get("id") for n in pcb.iter() if n.get("id")}
    )


def test_pcb_stitches_outline_edges_but_never_fills_open_outline():
    tracks = [
        Track(0.1, 11, "", [(0, 0), (10, 0)]),
        Track(0.1, 11, "", [(10, 8), (10, 0)]),
        Track(0.1, 11, "", [(10, 8), (0, 8), (0, 0)]),
    ]
    root = ET.fromstring(render_svg(Board(tracks=tracks)))
    assert root.find(".//*[@id='board-substrate']/s:path", NS).get("d").endswith(" Z")
    root = ET.fromstring(render_svg(Board(tracks=tracks[:2])))
    assert root.find(".//*[@id='board-substrate']") is None


def test_pcb_closed_arc_outline_and_cutout():
    board = Board(
        board_outline=[[(0, 0), (0, 4), (4, 4), (4, 0)], [(1, 1), (2, 1), (2, 2), (1, 1)]],
        arcs=[{"start": (4, 0), "end": (0, 0), "angle": -180, "layer": 11}],
    )
    root = ET.fromstring(render_svg(board))
    path = root.find(".//*[@id='board-substrate']/s:path", NS)
    assert path.get("d").count(" Z") == 2
    assert "A " in path.get("d")
    assert path.get("fill-rule") == "evenodd"


def test_pcb_violation_rings_have_number_badges():
    report = {"violations": [{"location": (1, 1), "rule_id": "min_track_width", "severity": "error"}]}
    root = ET.fromstring(render_svg(Board(), report))
    marker = root.find(".//*[@id='violation-1']")
    assert marker.get("class") == "violation"
    assert marker.get("data-rule") == "min_track_width"
    assert marker.find("s:circle", NS).get("stroke") == "#ff5b62"
    assert marker.find(".//s:animate", NS) is not None
    assert float(marker.find("s:g/s:rect", NS).get("rx")) > 0
    assert marker.find("s:g/s:text", NS).text == "1"


def test_unknown_theme_rejected():
    with pytest.raises(ValueError, match="theme"):
        render_svg(Board(), theme="unknown")
