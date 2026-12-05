import json

from dfm_agent.models import Board, CopperPolygon, Track, Via
from dfm_agent.parser.eprj2 import decode_documents
from dfm_agent.rules.engine import check

SQUARE = [(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]


def board(types=("TRACK",), layer=1, **kwargs):
    b = Board(**kwargs)
    b.parser_info = dict(regions=[dict(id="r", layer=layer, prohibit_types=types, rings=[SQUARE])])
    return b


def findings(b):
    return [v for v in check(b)["violations"] if v["rule_id"] == "keepout_violation"]


def test_crossing_trace_width_and_layer_hand_calculation():
    # Ends both outside: centerline crosses the square. Second trace's lower
    # copper edge is 10.05 - .1 = 9.95, overlapping by .05 mm.
    b = board(
        tracks=[
            Track(0.2, 1, "", [(-1, 5), (11, 5)]),
            Track(0.2, 1, "", [(2, 10.05), (8, 10.05)]),
            Track(0.2, 1, "", [(2, 10.2), (8, 10.2)]),
            Track(0.2, 2, "", [(2, 5), (8, 5)]),
        ]
    )
    v = findings(b)
    assert len(v) == 2
    assert {x["object_id"] for x in v} == {"track:0", "track:1"}
    assert all(x["severity"] == "warning" and x["region_id"] == "r" and "prodocs.lceda.cn" in x["source"] for x in v)
    b.parser_info["regions"][0]["layer"] = 12
    assert len(findings(b)) == 3


def test_via_disk_intersection_and_type_filter():
    b = board(
        types=["VIA"],
        layer=2,
        vias=[Via(0.3, 1, "", (10.4, 5)), Via(0.3, 1, "", (10.6, 5))],
        tracks=[Track(0.2, 2, "", [(1, 1), (2, 2)])],
    )
    # First via extends to x=9.9; second ends at x=10.1.
    assert [x["object_id"] for x in findings(b)] == ["via:0"]


def test_hole_empty_types_and_non_prohibit_regions():
    b = board(tracks=[Track(0.2, 1, "", [(4, 5), (6, 5)])])
    b.parser_info["regions"][0]["rings"].append([(3, 3), (7, 3), (7, 7), (3, 7), (3, 3)])
    assert findings(b) == []
    b.tracks[0].points = [(1, 1), (2, 2)]
    assert len(findings(b)) == 1
    b.parser_info["regions"][0]["prohibit_types"] = []
    assert findings(b) == []
    b.parser_info["regions"][0].update(prohibit_types=["TRACK"], region_type="OTHER")
    assert findings(b) == []


def test_fill_copper_inner_and_pour_cache_holes():
    small = [[(1, 1), (2, 1), (2, 2), (1, 2), (1, 1)]]
    b = board(
        types=["COPPER"],
        copper_polygons=[CopperPolygon("", 1, small, source_id="f")],
        pours=[dict(id="p", layer=1, filled=False, points=[SQUARE])],
    )
    assert findings(b) == []  # FILL is not POUR; an unfilled POUR is no copper.
    b.pours[0]["fill_points"] = [small, small]
    assert [x["object_id"] for x in findings(b)] == ["p"]  # deduplicate fragments
    b.parser_info["regions"][0]["prohibit_types"] = ["FILL"]
    assert [x["object_id"] for x in findings(b)] == ["f"]
    b.parser_info["regions"][0].update(prohibit_types=["INNER"], layer=12)
    b.pours[0]["layer"] = 15
    assert [x["object_id"] for x in findings(b)] == ["p"]
    # Use a real annulus whose hole fully contains this keepout.
    b.pours[0]["fill_points"] = [
        [[(-2, -2), (12, -2), (12, 12), (-2, 12), (-2, -2)], [(-1, -1), (11, -1), (11, 11), (-1, 11), (-1, -1)]]
    ]
    assert findings(b) == []


def test_parser_to_rule_preserves_native_ids_and_component_origin():
    rows = [
        ["REGION", "region-native", 0, 12, 0.2, [2, 5], [["R", 0, 100, 100, 100]]],
        ["LINE", "trace-native", 0, "", 1, -10, 50, 110, 50, 2],
        ["COMPONENT", "component-native", 0, 2, 50, 50, 0],
        ["ATTR", "a", 0, "component-native", 3, 0, 0, "Footprint", "fp", False, False],
    ]
    b = decode_documents([("p", "p", "", "\n".join(map(json.dumps, rows)))], {"fp": ""}, {}, [])[0]
    assert {(v["object_id"], v["region_id"]) for v in findings(b)} == {
        ("trace-native", "region-native"),
        ("component-native", "region-native"),
    }
