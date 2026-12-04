import json
import sqlite3

import pytest

from dfm_agent.parser.eprj2 import parse, path_points


def project(tmp_path, records, footprint=()):
    path = tmp_path / "geometry.eprj2"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE documents (uuid TEXT, docType INTEGER, dataStr TEXT)")
        db.execute("INSERT INTO documents VALUES (?,?,?)", ("pcb", 3, "\n".join(map(json.dumps, records))))
        db.execute("CREATE TABLE components (uuid TEXT, docType INTEGER, dataStr TEXT)")
        db.execute("INSERT INTO components VALUES (?,?,?)", ("fp", 4, "\n".join(map(json.dumps, footprint))))
    return path


def test_rectangle_is_four_edges_in_track_coordinates(tmp_path):
    b = parse(
        project(
            tmp_path,
            [
                ["POLY", "outline", 0, "", 11, 10, ["R", 0, 0, 100, 80, 0, 0], 0],
                ["LINE", "line", 0, "N", 1, 10, -10, 90, -70, 5, 0],
            ],
        )
    )
    assert len(b.board_outline[0]) == 5
    for actual, expected in zip(
        b.board_outline[0], [(0, 0), (2.54, 0), (2.54, -2.032), (0, -2.032), (0, 0)], strict=False
    ):
        assert actual == pytest.approx(expected)
    assert all(-2.032 <= p[1] <= 0 for p in b.tracks[0].points)


def test_native_path_lines_and_signed_arcs():
    ring = path_points([0, 0, "L", 10, 0, "ARC", 180, 10, 20, "L", 0, 20, 0, 0])[0]
    assert ring[0] == ring[-1]
    assert max(x for x, y in ring) == pytest.approx(0.508)
    circle = path_points(["CIRCLE", 10, 20, 5])[0]
    assert min(x for x, y in circle) == pytest.approx(0.127)
    assert max(y for x, y in circle) == pytest.approx(0.635)
    with pytest.raises(ValueError):
        path_points([0, 0, "UNKNOWN", 10, 20])


def test_outline_line_and_arc_are_not_copper_tracks(tmp_path):
    b = parse(
        project(tmp_path, [["LINE", "a", 0, "", 11, 0, 0, 100, 0, 5, 0], ["ARC", "b", 0, "", 11, 100, 0, 0, 0, 180, 5]])
    )
    assert not b.tracks
    assert len(b.board_outline) == 2
    assert max(p[1] for p in b.board_outline[1]) == pytest.approx(1.27)


def test_pad_fields_instance_rotation_bottom_mirror_and_nets(tmp_path):
    pad = ["PAD", "pad", 0, "", 1, "1", 20, 10, 0, ["ROUND", 5, 5], ["RECT", 20, 10], []]
    rs = [
        ["COMPONENT", "top", 0, 1, 100, -100, 90, {}, 0],
        ["COMPONENT", "bottom", 0, 2, 200, -100, 90, {}, 0],
        ["ATTR", "a", 0, "top", 3, 0, 0, "Footprint", "fp", 0, 0],
        ["ATTR", "b", 0, "bottom", 4, 0, 0, "Footprint", "fp", 0, 0],
        ["PAD_NET", "top", "1", "TOP", "pad"],
        ["PAD_NET", "bottom", "1", "BOTTOM", "pad"],
        ["PAD", "standalone", 0, "FREE", 12, "", 50, -50, 0, ["ROUND", 6, 6], ["ELLIPSE", 10, 10], []],
    ]
    b = parse(project(tmp_path, rs, [pad]))
    free, top, bottom = b.pads
    assert free.component is None and free.hole == pytest.approx(0.1524)
    assert free.width == pytest.approx(0.254)
    assert top.xy == pytest.approx((90 * 0.0254, -80 * 0.0254))
    assert bottom.xy == pytest.approx((210 * 0.0254, -80 * 0.0254))
    assert (top.net, bottom.net) == ("TOP", "BOTTOM")
    assert (top.layer, bottom.layer) == (1, 2)
    assert (top.width, top.height) == pytest.approx((0.254, 0.508))


def test_silk_font_fields_visible_attributes_and_document_filter(tmp_path):
    def attr(layer, show_key, show_value):
        return [
            "ATTR",
            "a",
            0,
            "part",
            layer,
            10,
            -10,
            "Designator",
            "R1",
            show_key,
            show_value,
            "Arial",
            40,
            6,
            0,
            0,
            3,
            0,
            0,
            0,
            0,
            0,
        ]

    rs = [
        ["STRING", "s", 0, 3, 20, -20, "Silk", "Arial", 50, 7, 0, 0, 3, 0, 0, 0, 0, 0],
        ["STRING", "doc", 0, 13, 5000, 5000, "Tutorial", "Arial", 120, 10, 0, 0, 3, 0, 0, 0, 0, 0],
        attr(3, 0, 0),
        attr(3, 0, 1),
        attr(4, 1, 0),
        attr(13, 0, 1),
    ]
    b = parse(project(tmp_path, rs))
    assert [t.text for t in b.texts] == ["Silk", "R1", "Designator: "]
    assert b.texts[0].height == pytest.approx(1.27)
    assert b.texts[0].width == pytest.approx(0.1778)
    assert b.texts[1].height == pytest.approx(1.016)


def test_pour_boundary_and_cached_copper_are_distinct(tmp_path):
    path = project(
        tmp_path, [["POUR", "pour", 0, "GND", 1, 0.2, "name", 0, [["R", 0, 0, 100, 100, 0, 0]], ["SOLID", 6], 0, 0]]
    )
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE coppers (path TEXT,dataStr TEXT)")
        db.execute(
            "INSERT INTO coppers VALUES (?,?)",
            ("pcb_0", json.dumps(["POURED", "fill", "pour", 0, True, [[1, -1, "L", 9, -1, 9, -9, 1, -9, 1, -1]]])),
        )
        db.execute(
            "INSERT INTO coppers VALUES (?,?)",
            ("other_0", json.dumps(["POURED", "fill", "pour", 0, True, [[0, 0, "L", 90, 0, 0, 90, 0, 0]]])),
        )
    pour = parse(path).pours[0]
    assert pour["filled"] is False
    assert pour["points"][0][2] == pytest.approx((2.54, -2.54))
    assert len(pour["fill_points"]) == 1
    assert pour["fill_points"][0][0][0] == pytest.approx((0.254, -0.254))


def test_rotated_rounded_rectangle_and_negative_arc():
    ring = path_points(["R", 0, 0, 100, 50, 90, 0])[0]
    for actual, expected in zip(ring, [(0, 0), (0, 2.54), (1.27, 2.54), (1.27, 0), (0, 0)], strict=False):
        assert actual == pytest.approx(expected, abs=1e-8)
    rounded = path_points(["R", 0, 0, 100, 50, 0, 0, 10])[0]
    assert rounded[0] == rounded[-1] and len(rounded) > 5
    assert all(0 <= x <= 2.54 and -1.27 <= y <= 0 for x, y in rounded)
    arc = path_points([0, 0, "ARC", -180, 20, 0])[0]
    assert max(y for x, y in arc) == pytest.approx(0.254)


def test_ngon_dimensions_do_not_use_vertex_count_as_height(tmp_path):
    b = parse(project(tmp_path, [["PAD", "hex", 0, "N", 12, "1", 0, 0, 0, None, ["NGON", 60, 6], []]]))
    assert b.pads[0].width == b.pads[0].height == pytest.approx(1.524)


def test_fill_teardrop_and_silkscreen_image_legacy_fields(tmp_path):
    fill = ["FILL", "fill-1", 0, "GND", 1, 0.2, 0, [[0, 0, "L", 40, 0, 40, 40, 0, 40, 0, 0]], 0]
    teardrop = ["TEARDROP", "td-1", "GND", 1, [40, 0, "L", 50, 0, 50, 10, 40, 10, 40, 0], 0]
    image = ["IMAGE", "img-1", 0, 3, 640, -2140, 937.5327, 157.4803, 0, 0, []]
    non_silk = ["IMAGE", "img-2", 0, 1, 0, 0, 100, 100, 0, 0, []]
    b = parse(project(tmp_path, [fill, teardrop, image, non_silk]))
    assert [(p.kind, p.net, p.layer, p.source_id) for p in b.copper_polygons] == [
        ("fill", "GND", 1, "fill-1"),
        ("teardrop", "GND", 1, "td-1"),
    ]
    assert b.copper_polygons[0].rings[0][1] == pytest.approx((40 * 0.0254, 0))
    assert b.copper_polygons[1].rings[0][0] == pytest.approx((40 * 0.0254, 0))
    assert b.silkscreen_images == b.parser_info["silkscreen_images"] == 1
    assert b.parser_info["unknown_primitives"] == {}


def test_footprint_fill_uses_component_rotation_translation_and_bottom_layer(tmp_path):
    fill = ["FILL", "fp-fill", 0, "", 1, 0.2, 0, [[0, 0, "L", 10, 0, 10, 5, 0, 5, 0, 0]], 0]
    rs = [
        ["COMPONENT", "top", 0, 1, 100, 200, 90, {}, 0],
        ["COMPONENT", "bottom", 0, 2, 100, 200, 90, {}, 0],
        ["ATTR", "at", 0, "top", 3, 0, 0, "Footprint", "fp", 0, 0],
        ["ATTR", "ab", 0, "bottom", 4, 0, 0, "Footprint", "fp", 0, 0],
    ]
    b = parse(project(tmp_path, rs, [fill]))
    top, bottom = b.copper_polygons
    assert (top.layer, bottom.layer) == (1, 2)
    assert top.rings[0][0] == pytest.approx((100 * 0.0254, 200 * 0.0254))
    assert top.rings[0][1] == pytest.approx((100 * 0.0254, 200 * 0.0254 + 10 * 0.0254))
    assert top.rings[0][2] == pytest.approx((100 * 0.0254 - 5 * 0.0254, 200 * 0.0254 + 10 * 0.0254))
    assert bottom.rings[0][2] == pytest.approx((100 * 0.0254 + 5 * 0.0254, 200 * 0.0254 + 10 * 0.0254))
