"""Via recommendation repairs require copper/edge clearance on every layer."""

import json
import subprocess
import sys
from copy import deepcopy

import pytest

from dfm_agent.fix import apply_plan, plan
from dfm_agent.models import Board, CopperPolygon, Pad, Track, Via
from dfm_agent.rules.engine import check


def via_action(proposed, target="via:0"):
    return next(
        a
        for a in proposed["actions"]
        if a["target"] == target
        and (a["action"] == "increase_via_diameter" or a.get("suggested_action") == "increase_via_diameter")
    )


def test_recommended_ring_safe_resize_preserves_source():
    board = Board(vias=[Via(0.3, 0.4, "A", (0, 0))])
    original = deepcopy(board.to_dict())
    proposed = plan(board, profile="4layer")
    action = via_action(proposed)
    assert action["tier"] == "below_recommended"
    assert action["after"] == pytest.approx(0.45)
    fixed, result = apply_plan(board, proposed, profile="4layer")
    assert result["actions"][0]["status"] == "applied"
    assert fixed.vias[0].diameter == pytest.approx(0.45)
    assert board.to_dict() == original
    assert not check(fixed, profile="4layer")["violations"]


@pytest.mark.parametrize("layer", [1, 2, 15, 16])
def test_new_track_clearance_below_multilayer_limit_is_manual(layer):
    board = Board(vias=[Via(0.3, 0.4, "A", (0, 0))], tracks=[Track(0.1, layer, "X", [(-1, 0.355), (1, 0.355)])])
    action = via_action(plan(board, profile="4layer"))
    assert action["action"] == "manual_review"
    assert "net X 走线" in action["reason"]
    assert "0.08 < 0.09" in action["reason"]


@pytest.mark.parametrize("kind", ["pad", "via", "polygon", "pour", "edge"])
def test_resize_checks_all_neighbor_types(kind):
    board = Board(vias=[Via(0.3, 0.4, "A", (0, 0))])
    if kind == "pad":
        board.pads = [Pad("X", 15, (0, 0.405), "ROUND", 0.2, 0.2)]
    elif kind == "via":
        board.vias.append(Via(0.1, 0.2, "X", (0, 0.405)))
    elif kind in ("polygon", "pour"):
        rings = [[(-1, 0.305), (1, 0.305), (1, 1), (-1, 1), (-1, 0.305)]]
        if kind == "polygon":
            board.copper_polygons = [CopperPolygon("X", 15, rings)]
        else:
            board.pours = [{"net": "X", "layer": 15, "fill_points": [rings]}]
    else:
        board.board_outline = [[(-1, -0.52), (1, -0.52), (1, 1), (-1, 1), (-1, -0.52)]]
    action = via_action(plan(board, profile="4layer"))
    assert action["action"] == "manual_review"
    assert ("板边" if kind == "edge" else "net X") in action["reason"]
    assert "<" in action["reason"]


def test_new_below_recommended_clearance_also_rejects():
    # 0.13 before -> 0.11 after: exceeds 0.10 limit, misses 0.127 recommendation.
    board = Board(vias=[Via(0.3, 0.46, "A", (0, 0))], tracks=[Track(0.2, 1, "X", [(-1, 0.46), (1, 0.46)])])
    action = via_action(plan(board))
    assert action["action"] == "manual_review"
    assert "0.11 < 0.127" in action["reason"]


def test_same_net_copper_and_silk_do_not_block():
    board = Board(
        vias=[Via(0.3, 0.4, "A", (0, 0))],
        tracks=[Track(0.1, 15, "A", [(-1, 0), (1, 0)]), Track(0.15, 3, "", [(-1, 0), (1, 0)])],
        pads=[Pad("A", 12, (0, 0), "ROUND", 0.5, 0.5)],
        pours=[{"net": "A", "layer": 15}],
    )
    assert via_action(plan(board, profile="4layer"))["action"] == "increase_via_diameter"


def test_unknown_net_and_uncached_pour_require_manual_review():
    board = Board(vias=[Via(0.3, 0.4, "", (0, 0))], pours=[{"net": "", "layer": 15}])
    action = via_action(plan(board, profile="4layer"))
    assert action["action"] == "manual_review"
    assert "填充缓存" in action["reason"]


def test_application_rechecks_external_and_cumulative_via_actions():
    # Both pass alone, but accepting both leaves 0.08 instead of 0.09 mm.
    board = Board(vias=[Via(0.2, 0.4, "A", (0, 0)), Via(0.2, 0.4, "B", (0.53, 0))])
    proposed = plan(board, profile="4layer")
    assert all(via_action(proposed, f"via:{i}")["action"] == "increase_via_diameter" for i in range(2))
    fixed, result = apply_plan(board, proposed, profile="4layer")
    assert [
        a["status"]
        for a in result["actions"]
        if a["target"] in ("via:0", "via:1") and a.get("suggested_action") == "increase_via_diameter"
    ] == ["applied", "manual_review"]
    assert fixed.vias[1].diameter == 0.4
    assert "net A 过孔" in via_action(result, "via:1")["reason"]
    # A caller supplying a plan directly must pass exactly the same gate.
    unsafe = Board(vias=[Via(0.3, 0.4, "A", (0, 0))], tracks=[Track(0.1, 15, "X", [(-1, 0.355), (1, 0.355)])])
    action = dict(proposed["actions"][0])
    unchanged, rejected = apply_plan(unsafe, {"actions": [action]}, profile="4layer")
    assert unchanged.to_dict() == unsafe.to_dict()
    assert rejected["actions"][0]["status"] == "manual_review"


def test_limit_tier_filters_candidates_and_external_plans():
    board = Board(vias=[Via(0.3, 0.38, "A", (0, 0)), Via(0.3, 0.4, "B", (5, 0))])
    proposed = plan(board, profile="4layer", tier="limit")
    fixed, result = apply_plan(board, proposed, profile="4layer", tier="limit")
    assert fixed.vias[0].diameter == pytest.approx(0.45)
    assert fixed.vias[1].diameter == 0.4
    assert [a["status"] for a in result["actions"]] == ["applied", "manual_review"]
    external = plan(board, profile="4layer")
    unchanged, _ = apply_plan(board, external, profile="4layer", tier="limit")
    assert unchanged.to_dict() == fixed.to_dict()


def test_cli_limit_help_validation_and_default(tmp_path):
    source = tmp_path / "board.json"
    Board(vias=[Via(0.3, 0.38, "A", (0, 0)), Via(0.3, 0.4, "B", (5, 0))]).to_json(source)
    base = [sys.executable, "-m", "dfm_agent", "fix"]
    help_result = subprocess.run([*base, "--help"], capture_output=True, text=True, check=True)
    assert "--tier {all,limit}" in help_result.stdout
    for tier, count in [("all", 2), ("limit", 1)]:
        output = subprocess.run(
            [*base, str(source), "--profile", "4layer", "--dry-run", "--tier", tier],
            capture_output=True,
            text=True,
            check=True,
        )
        data = json.loads(output.stdout)
        assert sum(a["status"] == "applied" for a in data["verification"]["actions"]) == count
    invalid = subprocess.run([*base, str(source), "--tier", "invalid"], capture_output=True, text=True)
    assert invalid.returncode == 2
    # Ordinary API calls remain independent of the CLI tier.
    assert (
        via_action(plan(Board(vias=[Via(0.3, 0.4, "A", (0, 0))]), profile="4layer"))["action"]
        == "increase_via_diameter"
    )


def test_final_audit_catches_later_track_growth_near_accepted_via():
    board = Board(vias=[Via(0.3, 0.4, "A", (0, 0))], tracks=[Track(0.08, 15, "X", [(-1, 0.36), (1, 0.36)])])
    actions = [
        dict(action="increase_via_diameter", target="via:0", after=0.45),
        dict(action="widen_track", target="track:0", after=0.1),
    ]
    # Each individual local gate passes; together the final clearance is 0.085.
    fixed, result = apply_plan(board, {"actions": actions}, profile="4layer")
    assert fixed.to_dict() == board.to_dict()
    assert all(a["status"] == "manual_review" for a in result["actions"])
    assert all("0.085 < 0.09" in a["reason"] for a in result["actions"])


def test_writer_reparsed_via_clearance_rejects_forged_applied_status(tmp_path):
    from dfm_agent.parser import parse_all
    from dfm_agent.writer.eprj2 import write_applied_actions
    from tests.test_writer_eprj2 import make_project

    rows = [
        ["DOCTYPE", "PCB"],
        ["VIA", "v", 0, "A", 1, 0, 0, 0.3 / 0.0254, 0.4 / 0.0254],
        ["LINE", "t", 0, "X", 15, -100, 0.355 / 0.0254, 100, 0.355 / 0.0254, 0.1 / 0.0254, 0],
    ]
    source = make_project(tmp_path / "source.eprj2", "".join(json.dumps(r) + "\n" for r in rows))
    original = source.read_bytes()
    board = parse_all(source)[0]
    forged = {
        "verification": {
            "actions": [dict(action="increase_via_diameter", target="via:0", after=0.45, status="applied")]
        }
    }
    output = tmp_path / "unsafe.eprj2"
    with pytest.raises(ValueError, match="写回复检过孔间距未通过"):
        write_applied_actions(source, output, [(board, forged)], profile="4layer")
    assert not output.exists()
    assert source.read_bytes() == original


def test_existing_edge_warning_cannot_become_below_limit():
    board = Board(
        vias=[Via(0.3, 0.4, "A", (0, 0))], board_outline=[[(-1, -0.405), (1, -0.405), (1, 1), (-1, 1), (-1, -0.405)]]
    )
    baseline = check(board, profile="4layer")["violations"]
    edge = next(v for v in baseline if v["rule_id"] == "via_board_edge")
    assert edge["tier"] == "below_recommended"
    action = via_action(plan(board, profile="4layer"))
    assert action["action"] == "manual_review"
    assert "0.18 < 0.3" in action["reason"]


def test_same_rule_object_tier_upgrade_is_a_new_violation():
    from dfm_agent.fix.planner import new_violations

    warning = dict(rule_id="min_clearance", object="via:0/track:0", tier="below_recommended")
    error = dict(warning, tier="below_limit")
    assert new_violations([warning], [error]) == [error]
    assert new_violations([error], [warning]) == []


@pytest.mark.parametrize('shape', ['POLY', 'POLYGON'])
@pytest.mark.parametrize('net', ['X', ''])
@pytest.mark.parametrize('location,safe', [((1, 1), True), ((0.5, 0.5), True),
                                         ((0.5, 0.4), False), ((0.1, 1), False)])
def test_via_resize_uses_concave_pad_copper(shape, net, location, safe):
    # L copper leaves a large concave notch. Center and dimensions cannot
    # represent its distance; shape with no rectangle dimensions is sufficient.
    polygon = [(0, 0), (2, 0), (2, 0.1), (0.1, 0.1), (0.1, 2), (0, 2)]
    board = Board(vias=[Via(0.3, 0.4, 'A', location)],
                  pads=[Pad(net, 1, (1, 1), shape, polygon=polygon)])
    proposed = plan(board, profile='4layer')
    action = via_action(proposed)
    assert (action['action'] == 'increase_via_diameter') == safe
    fixed, result = apply_plan(board, proposed, profile='4layer')
    assert (via_action(result)['status'] == 'applied') == safe
    assert fixed.vias[0].diameter == pytest.approx(0.45 if safe else 0.4)
    if not safe:
        assert '焊盘 pad:0' in action['reason']
        assert '尺寸缺失' not in action['reason']
    assert board.vias[0].diameter == 0.4


@pytest.mark.parametrize('shape', ['POLY', 'POLYGON'])
def test_polygon_missing_outline_still_requires_manual_even_with_dimensions(shape):
    board = Board(vias=[Via(0.3, 0.4, 'A', (0, 0))],
                  pads=[Pad('X', 1, (100, 100), shape, 1, 1)])
    action = via_action(plan(board, profile='4layer'))
    assert action['action'] == 'manual_review'
    assert '尺寸缺失' in action['reason']


def test_parsed_rotated_polygon_blocks_via_at_real_edge():
    from dfm_agent.parser.eprj2 import SCALE_MM, _pad

    # A bottom-side footprint rotated 90 degrees: (x,y) -> (10+y,20+x).
    pad = _pad(['PAD', 'p', 0, 'X', 1, '1', 0, 0, 45, None,
                ['POLY', [0, 0, 'L', 100, 0, 0, 40]]],
               ['COMPONENT', 'c', 0, 2, 10, 20, 90])
    board = Board(vias=[Via(0.3, 0.4, 'A', (10 * SCALE_MM - 0.31, 60 * SCALE_MM))], pads=[pad])
    action = via_action(plan(board, profile='4layer'))
    assert action['action'] == 'manual_review'
    assert '0.085 < 0.09' in action['reason']
    # JSON retains transformed copper for future apply/write verification.
    clone = Board.from_dict(board.to_dict())
    assert via_action(plan(clone, profile='4layer'))['reason'] == action['reason']
