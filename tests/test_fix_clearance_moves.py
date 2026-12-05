"""Conservative vertical moves for isolated tracks with clearance findings."""

import json
import sqlite3
import zipfile
from copy import deepcopy

import pytest

from dfm_agent.fix import apply_plan, plan
from dfm_agent.fix.accept_moves import clearance_move_reason, edge_reason, propose
from dfm_agent.fix.quantization import CLEARANCE_MARGIN_MM
from dfm_agent.fix.suggestions import manual_suggestions
from dfm_agent.models import Board, CopperPolygon, Pad, Track, Via
from dfm_agent.parser import parse_all
from dfm_agent.rules.engine import check, load_rules
from dfm_agent.writer import write_applied_actions
from dfm_agent.writer.verification import _RejectedItems, validate_written


def _board(track, pads=(), vias=(), tracks=()):
    return Board(
        board_outline=[[(0, 0), (12, 0), (12, 10), (0, 10), (0, 0)]],
        tracks=[track, *tracks],
        pads=list(pads),
        vias=list(vias),
    )


def _suggestion(board, rule, object_pair):
    violation = {"rule_id": rule, "object": object_pair, "threshold_mm": 0.127}
    return manual_suggestions(board, [violation], [{"action": "manual_review"}])[0]


def test_parallel_tracks_vertical_minimum_and_quantization_margin():
    board = _board(Track(.2, 1, "A", [(2, 4), (8, 4)]), tracks=[Track(.2, 1, "B", [(2, 4.25), (8, 4.25)])])
    suggestion = _suggestion(board, "min_clearance", "track:0/track:1")

    assert suggestion["status"] == "computed"
    assert suggestion["move"]["delta_mm"][0] == 0
    assert suggestion["move"]["delta_mm"][1] == pytest.approx(-.078)
    candidate, updates = propose(board, suggestion)
    _, selected = load_rules()
    assert edge_reason(candidate, updates, selected) is None
    assert clearance_move_reason(board, candidate, suggestion, selected) is None
    assert check(candidate)["violations"] == []
    assert candidate.tracks[1] == board.tracks[1]


def test_pad_track_suggestion_moves_track_and_accepts_under_full_gate():
    board = _board(
        Track(.2, 1, "A", [(2, 5), (6, 5)]),
        pads=[Pad("B", 1, (4, 5.25), "RECT", .4, .4)],
    )
    violation = next(v for v in check(board)["violations"] if v["rule_id"] == "pad_track_clearance")
    suggestion = manual_suggestions(board, [violation], [{"action": "manual_review"}])[0]
    assert suggestion["status"] == "computed"
    assert suggestion["move"]["target"] == "track:0"
    assert suggestion["move"]["delta_mm"][1] < 0
    assert suggestion["reason"].find(f"{CLEARANCE_MARGIN_MM:.3f} mm") >= 0

    original = deepcopy(board)
    plan = {
        "actions": [{"action": "manual_review", "target": violation["object"],
                     "rule_id": violation["rule_id"], "reason": "manual"}],
        "manual_suggestions": [suggestion],
    }
    fixed, verification = apply_plan(board, plan, accept_moves=True)
    assert verification["violations_before"] == 1
    assert verification["violations_after"] == 0
    assert verification["actions"][0]["status"] == "applied"
    assert verification["network_unchanged"]
    assert fixed.pads == board.pads and fixed.vias == board.vias
    assert board == original


def test_endpoint_connected_to_fixed_pad_is_unavailable():
    board = _board(
        Track(.2, 1, "A", [(2, 5), (6, 5)]),
        pads=[Pad("A", 1, (2, 5), "RECT", .5, .5), Pad("B", 1, (4, 5.25), "RECT", .4, .4)],
    )
    suggestion = _suggestion(board, "pad_track_clearance", "pad:1/track:0")
    assert suggestion["status"] == "unavailable"
    assert "端点连接固定焊盘" in suggestion["reason"]


def test_endpoint_connected_to_fixed_via_is_unavailable():
    board = _board(
        Track(.2, 1, "A", [(2, 5), (6, 5)]),
        vias=[Via(.3, .6, "A", (2, 5))],
        pads=[Pad("B", 1, (4, 5.25), "RECT", .4, .4)],
    )
    suggestion = _suggestion(board, "pad_track_clearance", "pad:0/track:0")
    assert suggestion["status"] == "unavailable"
    assert "端点连接固定过孔" in suggestion["reason"]


def test_accept_gate_rejects_short_or_horizontal_move():
    board = _board(
        Track(.2, 1, "A", [(2, 5), (6, 5)]),
        pads=[Pad("B", 1, (4, 5.25), "RECT", .4, .4)],
    )
    violation = next(v for v in check(board)["violations"] if v["rule_id"] == "pad_track_clearance")
    suggestion = manual_suggestions(board, [violation], [{"action": "manual_review"}])[0]
    suggestion["move"]["delta_mm"] = [0, -.1]
    candidate, _ = propose(board, suggestion)
    _, selected = load_rules()
    reason = clearance_move_reason(board, candidate, suggestion, selected)
    assert reason and "0.001 mm" in reason

    suggestion["move"]["delta_mm"] = [.1, 0]
    with pytest.raises(ValueError, match="垂直平移"):
        propose(board, suggestion)


@pytest.mark.parametrize("reference", ["via", "fill", "rotated_pad"])
def test_reference_copper_and_all_displayed_forms_keep_margin(reference):
    board = _board(Track(.2, 1, "A", [(2, 5), (6, 5)]))
    if reference == "via":
        board.vias = [Via(.2, .4, "B", (4, 5.25))]
        pair = "track:0/via:0"
        rule = "min_clearance"
    elif reference == "fill":
        board.copper_polygons = [CopperPolygon("B", 1, [[
            (3, 5.15), (5, 5.15), (5, 6), (3, 6), (3, 5.15)
        ]], source_id="copper")]
        pair = "track:0/fill:copper"
        rule = "min_clearance"
    else:
        board.pads = [Pad("B", 1, (4, 5.25), "RECT", .4, .3, rotation_degrees=30)]
        pair = "pad:0/track:0"
        rule = "pad_track_clearance"
    suggestion = _suggestion(board, rule, pair)
    assert suggestion["status"] == "computed"
    _, selected = load_rules()
    for unit, suffix in [(1, "_mm"), (.0254, "_mil")]:
        for field in ("delta", "target"):
            candidate = deepcopy(board)
            move = suggestion["move"]
            candidate.tracks[0].points = [
                tuple(p[i] + move["delta" + suffix][i] * unit for i in range(2))
                for p in board.tracks[0].points
            ] if field == "delta" else [tuple(x * unit for x in p) for p in move["target" + suffix]]
            assert clearance_move_reason(board, candidate, suggestion, selected) is None


def test_nonconvex_reference_is_unavailable():
    board = _board(Track(.2, 1, "A", [(2, 5), (6, 5)]))
    board.copper_polygons = [CopperPolygon("B", 1, [[
        (3, 5.1), (5, 5.1), (4, 5.3), (5, 6), (3, 6), (3, 5.1)
    ]], source_id="concave")]
    suggestion = _suggestion(board, "min_clearance", "track:0/fill:concave")
    assert suggestion["status"] == "unavailable"
    assert "凸多边形" in suggestion["reason"]


def test_interior_same_net_contact_is_unavailable():
    board = _board(
        Track(.2, 1, "A", [(2, 5), (6, 5)]),
        pads=[Pad("A", 1, (4, 5), "RECT", .4, .4), Pad("B", 1, (5, 5.25), "RECT", .4, .4)],
    )
    suggestion = _suggestion(board, "pad_track_clearance", "pad:1/track:0")
    assert suggestion["status"] == "unavailable"
    assert "线段内部连接" in suggestion["reason"]


@pytest.mark.parametrize("accepted", [None, False, "track:1", "track:0", True])
def test_clearance_confirmation_selects_actual_moved_track(accepted):
    board = _board(Track(.2, 1, "A", [(2, 4), (8, 4)]),
                   tracks=[Track(.2, 1, "B", [(2, 4.25), (8, 4.25)])])
    fixed, result = apply_plan(board, plan(board), accept_moves=accepted)
    applied = accepted is True or accepted == "track:0"
    assert result["violations_after"] == (0 if applied else 1)
    assert (fixed != board) == applied
    assert fixed.tracks[1] == board.tracks[1]
    if applied:
        action = result["actions"][0]
        assert action["target"] == "track:0"
        assert action["source_object"] == "track:0/track:1"


@pytest.mark.parametrize("failure", ["margin", "new_violation", "budget"])
def test_clearance_application_keeps_gates(failure):
    board = _board(Track(.2, 1, "A", [(2, 4), (8, 4)]),
                   tracks=[Track(.2, 1, "B", [(2, 4.25), (8, 4.25)])])
    if failure == "new_violation":
        board.tracks.append(Track(.2, 1, "C", [(2, 3.6), (8, 3.6)]))
    proposed = plan(board)
    if failure == "margin":
        proposed["manual_suggestions"][0]["move"]["delta_mm"] = [0, -.0775]
    fixed, result = apply_plan(board, proposed, accept_moves="track:0",
                               max_auto_actions=0 if failure == "budget" else None)
    assert fixed == board
    assert all(a["status"] == "manual_review" for a in result["actions"])
    assert any({"margin": "0.001 mm", "new_violation": "新增违规", "budget": "上限"}[failure]
               in a["reason"] for a in result["actions"])


@pytest.mark.parametrize("rule", ["min_clearance", "pad_track_clearance"])
def test_written_clearance_margin_is_independent_of_rule_report(rule):
    board = _board(Track(.2, 1, "A", [(2, 4), (8, 4)]),
                   tracks=[Track(.2, 1, "B", [(2, 4.25), (8, 4.25)])])
    pair = "track:0/track:1"
    if rule == "pad_track_clearance":
        board.tracks.pop()
        board.pads = [Pad("B", 1, (4, 4.25), "RECT", .2, .2)]
        pair = "pad:0/track:0"
    after = deepcopy(board)
    after.tracks[0].points = [(2, 3.9225), (8, 3.9225)]
    assert check(after)["violations"] == []  # Above .127, below the .128 safety gate.
    action = dict(action="move", target="track:0", source_object=pair, rule_id=rule,
                  after={"track:0": after.tracks[0].points}, status="applied")
    with pytest.raises(_RejectedItems, match="0.001 mm"):
        validate_written((1, "pcb"), board, after, [action], lambda *a, **kw: {"violations": []},
                         {}, (None, 2, "1oz", None, "cnc", "standard"))


def _clearance_source(tmp_path, fmt, pair):
    from dfm_agent.parser.epru import _array_record
    from dfm_agent.quickstart import _demo_records
    from tests.test_writer_epro2 import record

    def mil(value):
        return value / .0254
    rows = [row for row in _demo_records() if row[1] == "outline"]
    rows.append(("LINE", "moving", dict(netName="A", layerId=1, startX=mil(2), startY=mil(4),
                                        endX=mil(8), endY=mil(4), width=mil(.2))))
    if pair == "tracks":
        rows.append(("LINE", "fixed", dict(netName="B", layerId=1, startX=mil(2), startY=mil(4.25),
                                           endX=mil(8), endY=mil(4.25), width=mil(.2))))
    else:
        rows.append(("PAD", "fixed", dict(netName="B", layerId=1, centerX=mil(4), centerY=mil(4.25),
                                          padAngle=0, plated=True,
                                          hole={"holeType": "ROUND", "width": 0, "height": 0},
                                          defaultPad={"padType": "RECT", "width": mil(.2), "height": mil(.2)})))
    source = tmp_path / ("source." + fmt)
    if fmt == "eprj2":
        payload = "\n".join(json.dumps(_array_record({"type": kind, "id": ident}, value))
                            for kind, ident, value in rows) + "\n"
        with sqlite3.connect(source) as db:
            db.execute("CREATE TABLE documents (uuid TEXT, docType INTEGER, dataStr TEXT)")
            db.execute("INSERT INTO documents VALUES ('pcb', 3, ?)", (payload,))
    else:
        payload = record("DOCHEAD", dict(docType="PCB", uuid="pcb"))
        payload += "".join(record(kind, value, ident) for kind, ident, value in rows)
        if fmt == "epro2":
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr("project2.json", '{"version":3}')
                archive.writestr("pcb.epru", payload)
        else:
            (source / "pcb").mkdir(parents=True)
            (source / "project.eprj3").write_text("{}")
            (source / "pcb" / "pcb.epcb2").write_text(payload)
    return source


@pytest.mark.parametrize("fmt", ["eprj2", "epro2", "eprj3"])
@pytest.mark.parametrize("pair", ["tracks", "pad"])
def test_clearance_native_writeback_and_original_unchanged(tmp_path, fmt, pair):
    from tests.test_fix_silk import snapshot

    source = _clearance_source(tmp_path, fmt, pair)
    original = snapshot(source)
    board = parse_all(source)[0]
    fixed, verification = apply_plan(board, plan(board), accept_moves="track:0")
    assert verification["violations_before"] == 1
    assert verification["violations_after"] == 0
    result = {"verification": verification}
    output = tmp_path / ("fixed." + fmt)
    assert write_applied_actions(source, output, [(board, result)]) == output
    after = parse_all(output)[0]
    assert after.tracks[0].points == fixed.tracks[0].points
    assert after.pads == board.pads and after.vias == board.vias
    assert not check(after)["violations"]
    assert not result["writeback"]["manual_actions"]
    assert snapshot(source) == original


@pytest.mark.parametrize("fmt", ["eprj2", "epro2", "eprj3"])
def test_written_clearance_rejects_missing_coordinate_edit(tmp_path, monkeypatch, fmt):
    from dfm_agent.writer import eprj2, eprj3, epro2
    from tests.test_fix_silk import snapshot

    source = _clearance_source(tmp_path, fmt, "tracks")
    original = snapshot(source)
    board = parse_all(source)[0]
    _, verification = apply_plan(board, plan(board), accept_moves=True)
    writer = {"eprj2": eprj2, "eprj3": eprj3, "epro2": epro2}[fmt]
    real_parse = writer.parse_all

    def lose_move(path):
        boards = real_parse(path)
        boards[0].tracks[0].points = board.tracks[0].points.copy()
        return boards

    monkeypatch.setattr(writer, "parse_all", lose_move)
    output = tmp_path / ("fixed." + fmt)
    with pytest.raises(ValueError, match="写回复检"):
        write_applied_actions(source, output, [(board, {"verification": verification})])
    assert verification["actions"][0]["status"] == "manual_review"
    assert not output.exists()
    assert snapshot(source) == original
