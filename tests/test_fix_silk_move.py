"""Pad-overlap moves require aperture evidence, nearest-grid search and rechecks."""

import json
import math
from copy import deepcopy

import pytest

from dfm_agent.fix import apply_plan, plan
from dfm_agent.fix.silk_move import (
    MAX_MOVE_MM,
    MIL_MM,
    MOVE_ACTION,
    evaluate_text_move,
    move_candidates,
    text_move_reason,
)
from dfm_agent.models import Board, Pad, Text, Track
from dfm_agent.rules.engine import check, load_rules
from dfm_agent.writer.epro import _patch_action
from dfm_agent.writer.verification import _RejectedItems, validate_written

OPTIONS = (None, 2, "1oz", "2layer", "cnc", "standard")


def fixture_board():
    pad = Pad("N", 1, (5, 5), "RECT", .6, .6)
    pad.mask_expansion_mm = .1  # Explicit conservative bound, never inferred from copper.
    return Board(pads=[pad], texts=[Text(3, (5, 5), "R", .15, 1)],
                 board_outline=[[(0, 0), (12, 0), (12, 12), (0, 12), (0, 0)]])


def move_plan(board):
    return next(a for a in plan(board)["actions"] if a["rule_id"] == "silk_pad_overlap")


def test_grid_is_deterministic_quantized_and_globally_nearest():
    candidates = move_candidates()
    assert candidates == move_candidates()
    assert len(set(candidates)) == len(candidates)
    assert [math.hypot(*d) for d in candidates] == sorted(math.hypot(*d) for d in candidates)
    assert all(0 < math.hypot(*d) <= MAX_MOVE_MM for d in candidates)
    assert all(abs(v / MIL_MM - round(v / MIL_MM)) < 1e-7 for d in candidates for v in d)
    assert (MIL_MM, MIL_MM) in candidates
    assert candidates[0] == (MIL_MM, 0)


def test_plan_uses_first_safe_candidate_and_applies_without_mutating_input():
    board = fixture_board()
    original = deepcopy(board)
    action = move_plan(board)
    assert action["action"] == MOVE_ACTION
    assert action["target"] == "text:0"
    assert action["source_object"] == "text:0/pad:0"
    selected = load_rules()[1]
    baseline = check(board)["violations"]
    for delta in move_candidates():
        if list(delta) == action["after"]:
            break
        assert evaluate_text_move(board, dict(action, after=delta), selected, OPTIONS, baseline)[2]
    fixed, result = apply_plan(board, {"actions": [action]})
    assert result["actions"][0]["status"] == "applied"
    assert not text_move_reason(fixed, "text:0", .15, .15)
    assert not result["remaining_violations"]
    assert board == original and board.texts[0].xy == (5, 5)


def test_candidate_search_does_not_deepcopy_unrelated_geometry(monkeypatch):
    import copy

    board = fixture_board()
    board.texts[0].bbox_mm = [4.925, 4.925, 5.675, 6.075]
    board.tracks = [Track(.2, 1, 'N', [(8, 8), (9, 8)]) for _ in range(1000)]
    original = deepcopy(vars(board))
    copied = []
    clone = copy.deepcopy

    def measured(obj, *args):
        copied.append(obj)
        return clone(obj, *args)

    monkeypatch.setattr(copy, 'deepcopy', measured)
    action = dict(action=MOVE_ACTION, target='text:0', after=[MIL_MM, 0])
    candidate, _, reason = evaluate_text_move(board, action, load_rules()[1], OPTIONS, [])
    assert reason and 'pad:0' in reason
    assert any(obj is board.texts[0] for obj in copied)
    assert not any(obj is board or obj is board.tracks or obj is board.tracks[0] for obj in copied)
    assert vars(board) == original
    assert candidate.texts[0].xy != board.texts[0].xy
    assert candidate.texts[0].bbox_mm != board.texts[0].bbox_mm


@pytest.mark.parametrize('blocked', [False, True])
def test_candidate_search_matches_full_board_copy_oracle(monkeypatch, blocked):
    import copy

    board = fixture_board()
    board.texts[0].bbox_mm = [4.925, 4.925, 5.675, 6.075]
    if blocked:
        board.pads[0].width = board.pads[0].height = 10
    fast = move_plan(board)
    # Restore the expensive full-board candidate context without changing any
    # gate, candidate ordering or whole-board verification.
    monkeypatch.setattr(copy, 'copy', deepcopy)
    assert move_plan(board) == fast


@pytest.mark.parametrize("obstacle", ["pad", "text", "edge", "outside"])
def test_full_envelope_gates(obstacle):
    board = fixture_board()
    board.texts[0].xy = (7, 7)
    if obstacle == "pad":
        # The anchor is clear, but the right hand glyph envelope overlaps.
        board.pads[0].xy = (7.6, 7.8)
    elif obstacle == "text":
        board.texts.append(Text(3, (7.5, 7.2), "R", .15, 1))
    elif obstacle == "edge":
        board.texts[0].xy = (11.2, 7)
    else:
        board.texts[0].xy = (12, 7)
    assert text_move_reason(board, "text:0", .2, .15)


def test_other_side_text_and_pad_do_not_block():
    board = fixture_board()
    board.pads[0].layer = 2
    board.texts.append(Text(4, (5, 5), "R", .15, 1))
    assert text_move_reason(board, "text:0", .2, .15) is None


@pytest.mark.parametrize("missing", ["outline", "native_font", "text_size"])
def test_missing_evidence_requires_specific_manual_reason(missing):
    board = fixture_board()
    if missing == "outline":
        board.board_outline = []
        expected = "板框"
    elif missing == "native_font":
        board.pcb_index = 1
        expected = "bbox_mm"
    else:
        board.texts[0].height = None
        expected = "包围盒"
    if missing == "text_size":
        _, result = apply_plan(board, {"actions": [dict(action=MOVE_ACTION, target="text:0", after=[.254, 0])]})
        action = result["actions"][0]
        assert action["status"] == "manual_review"
    else:
        action = move_plan(board)
        assert action["action"] == "manual_review"
    assert expected in action["reason"]


def test_no_safe_candidate_reports_obstacles_and_two_mm_limit():
    board = fixture_board()
    board.pads[0].width = board.pads[0].height = 10
    action = move_plan(board)
    assert action["action"] == "manual_review"
    assert "2 mm" in action["reason"] and "pad:0" in action["reason"]


@pytest.mark.parametrize("delta", [[3, 0], [0, 0], [.123, 0], [.254, .508], [float("nan"), 0]])
def test_external_invalid_move_is_manual(delta):
    board = fixture_board()
    fixed, result = apply_plan(board, {"actions": [dict(action=MOVE_ACTION, target="text:0", after=delta)]})
    assert result["actions"][0]["status"] == "manual_review"
    assert fixed == board


def test_stale_and_cumulative_plans_cannot_move_twice():
    board = fixture_board()
    action = move_plan(board)
    fixed, result = apply_plan(board, {"actions": [action, deepcopy(action)]})
    assert [a["status"] for a in result["actions"]] == ["applied", "manual_review"]
    assert "原位置已变化" in result["actions"][1]["reason"]
    assert fixed.texts[0].xy != board.texts[0].xy


def test_tracks_are_never_targets_for_overlap_moves():
    board = fixture_board()
    board.tracks.append(Track(.15, 3, "", [(5, 5), (6, 5)]))
    fixed, result = apply_plan(board, {"actions": [dict(action=MOVE_ACTION, target="track:0", after=[.254, 0])]})
    assert result["actions"][0]["status"] == "manual_review"
    assert "STRING" in result["actions"][0]["reason"]
    assert fixed == board


def test_budget_defers_and_limit_mode_preserves_recommended_items():
    board = fixture_board()
    assert all(a["action"] == "manual_review" for a in plan(board, max_auto_actions=0)["actions"])
    assert move_plan(board)["action"] == MOVE_ACTION


@pytest.mark.parametrize("primitive", ["STRING", "ATTR"])
def test_legacy_writer_only_patches_text_coordinates(primitive):
    row = (["STRING", "s", 0, 3, 100, 100, "R", "", 40, 6] if primitive == "STRING" else
           ["ATTR", "s", 0, "component", 3, 100, 100, "Designator", "R", False, True, "", 40, 6])
    lines = [json.dumps(row) + "\r\n", '["opaque"]\n']
    original = lines.copy()
    _patch_action(lines, {"text": [(0, 9, 8)]}, dict(action=MOVE_ACTION, target="text:0", after=[.254, -.254]))
    expected = row.copy()
    x, y = (4, 5) if primitive == "STRING" else (5, 6)
    expected[x], expected[y] = 110, 90
    assert json.loads(lines[0]) == expected
    assert lines[0].endswith("\r\n") and lines[1] == original[1]


def test_written_move_rechecks_geometry_and_actual_coordinates():
    board = fixture_board()
    action = move_plan(board)
    fixed, _ = apply_plan(board, {"actions": [action]})
    mapping = {MOVE_ACTION: "silk_pad_overlap"}
    validate_written((1, "pcb"), board, fixed, [action], check, mapping, OPTIONS)
    fixed.texts[0].xy = (9, 9)  # A safe but incorrect writer result is rejected too.
    with pytest.raises(_RejectedItems, match="坐标与计划不符"):
        validate_written((1, "pcb"), board, fixed, [action], check, mapping, OPTIONS)


def test_written_move_uses_default_for_missing_mask_evidence():
    board = fixture_board()
    action = move_plan(board)
    fixed, _ = apply_plan(board, {"actions": [action]})
    del fixed.pads[0].mask_expansion_mm
    validate_written((1, "pcb"), board, fixed, [action], check, {MOVE_ACTION: "silk_pad_overlap"}, OPTIONS)


def test_final_audit_rejects_a_faulty_local_move(monkeypatch):
    import importlib

    module = importlib.import_module("dfm_agent.fix.apply")
    board = fixture_board()
    action = move_plan(board)
    unsafe = deepcopy(board)
    # Faulty local acceptance leaves the text on the pad, while claiming success.
    monkeypatch.setattr(module, "evaluate_text_move", lambda *args: (unsafe, [], None))
    fixed, result = apply_plan(board, {"actions": [action]})
    assert fixed == board
    assert result["actions"][0]["status"] == "manual_review"
    assert "阻焊" in result["actions"][0]["reason"]


def test_limit_mode_does_not_apply_recommended_overlap():
    board = fixture_board()
    report = check(board)
    for v in report["violations"]:
        v["tier"] = "below_recommended"
    proposed = plan(board, _report=report, tier="limit")
    assert all(a["action"] == "manual_review" for a in proposed["actions"])


@pytest.mark.parametrize("fmt", ["eprj2", "epro2", "eprj3", "epro"])
def test_actual_native_writeback_rejects_forged_overlap_move(tmp_path, fmt):
    from dfm_agent.parser import parse_all
    from dfm_agent.writer import write_applied_actions
    from tests.test_fix_silk import make_source, snapshot

    if fmt == "epro":
        from tests.test_writer_epro import make_project

        source = make_project(tmp_path / "source.epro")
    else:
        source = make_source(tmp_path, fmt, "STRING", "height")
    original = snapshot(source)
    board = parse_all(source)[0]
    # Missing board outlines still reject an externally supplied native move.
    action = dict(action=MOVE_ACTION, target="text:0", after=[.254, 0], status="applied")
    output = tmp_path / ("rejected." + fmt)
    with pytest.raises(ValueError, match="板框"):
        write_applied_actions(source, output, [(board, {"verification": {"actions": [action]}})])
    assert not output.exists()
    assert snapshot(source) == original


def test_native_bbox_moves_with_anchor_and_is_used_for_all_obstacles():
    board = fixture_board()
    board.pcb_index = 1
    board.texts[0].bbox_mm = [4.9, 4.9, 5.8, 6.1]
    action = move_plan(board)
    assert action['action'] == MOVE_ACTION
    fixed, result = apply_plan(board, {'actions': [action]})
    assert result['actions'][0]['status'] == 'applied'
    dx, dy = action['after']
    assert fixed.texts[0].bbox_mm == pytest.approx([4.9 + dx, 4.9 + dy, 5.8 + dx, 6.1 + dy])
    assert board.texts[0].bbox_mm == [4.9, 4.9, 5.8, 6.1]
    # A remote anchor cannot hide a transformed envelope on the candidate.
    board.texts.append(Text(3, (10, 10), 'R', .15, 1, fixed.texts[0].bbox_mm))
    _, _, reason = evaluate_text_move(board, action, load_rules()[1], OPTIONS, check(board)['violations'])
    assert '其它丝印文字' in reason


def test_missing_mask_defaults_and_explicit_expansion_is_not_clamped():
    board = fixture_board()
    board.pads[0].mask_expansion_mm = None
    default = move_plan(board)
    assert default['action'] == MOVE_ACTION and '默认值 0.05 mm' in default['reason']
    board.pads[0].mask_expansion_mm = .05
    explicit = move_plan(board)
    assert explicit['after'] == default['after'] and '默认值' not in explicit['reason']
    board.pads[0].mask_expansion_mm = .5
    larger = move_plan(board)
    assert math.hypot(*larger['after']) > math.hypot(*default['after'])


@pytest.mark.parametrize('expansion', [-.01, float('nan'), float('inf'), 'unknown', True])
def test_invalid_mask_is_manual_not_default(expansion):
    board = fixture_board()
    board.pads[0].mask_expansion_mm = expansion
    action = move_plan(board)
    assert action['action'] == 'manual_review' and '无效' in action['reason']


@pytest.mark.parametrize('box', [None, [1, 1, 1, 2], [1, 1, float('inf'), 2], [1, 2, 3]])
def test_native_missing_or_invalid_bbox_cannot_fall_back_to_anchor(box):
    board = fixture_board()
    board.pcb_index = 1
    board.texts[0].bbox_mm = box
    assert move_plan(board)['action'] == 'manual_review'


@pytest.mark.parametrize('layer', [3, 5])
def test_silk_lines_and_standalone_mask_openings_block(layer):
    board = fixture_board()
    board.texts[0].bbox_mm = [7, 7, 8, 8]
    board.tracks.append(Track(.15, layer, '', [(7.5, 7.5), (8.5, 7.5)]))
    assert 'track:0' in text_move_reason(board, 'text:0', .2, .15)
    board.tracks[-1].layer += 1
    assert text_move_reason(board, 'text:0', .2, .15) is None


def test_parsed_bbox_controls_board_edge_even_when_anchor_estimate_is_clear():
    board = fixture_board()
    board.texts[0].bbox_mm = [11.7, 7, 12.1, 8]
    assert '板边' in text_move_reason(board, 'text:0', .2, .15)


def test_default_mask_keeps_missing_unrelated_geometry_manual():
    board = fixture_board()
    board.pads[0].mask_expansion_mm = None
    board.pcb_index = 1
    action = move_plan(board)
    assert action['action'] == 'manual_review'
    assert 'bbox_mm' in action['reason'] and '默认值' in action['reason']


@pytest.mark.parametrize('fmt', ['eprj2', 'epro', 'epro2', 'eprj3'])
@pytest.mark.parametrize('primitive', ['STRING', 'ATTR'])
def test_native_bbox_copy_writeback_succeeds_and_preserves_source(tmp_path, fmt, primitive):
    import sqlite3
    import zipfile

    from dfm_agent.parser import parse_all
    from dfm_agent.writer import write_applied_actions
    from tests.test_fix_silk import snapshot
    from tests.test_writer_epro2 import record

    edges = [((0, 0), (500, 0)), ((500, 0), (500, 500)),
             ((500, 500), (0, 500)), ((0, 500), (0, 0))]
    if fmt in ('eprj2', 'epro'):
        rows = [['LINE', f'e{i}', 0, '', 11, *a, *b, 0] for i, (a, b) in enumerate(edges)]
        rows += [['PAD', 'p', 0, 'N', 1, '1', 200, 200, 0, None, ['RECT', 24, 24]],
                 (['STRING', 's', 0, 3, 200, 200, 'R', '', 40, 6] if primitive == 'STRING' else
                  ['ATTR', 's', 0, '', 3, 200, 200, 'Ref', 'R', False, True, '', 40, 6])]
        payload = '\n'.join(map(json.dumps, rows)) + '\n'
        source = tmp_path / ('source.' + fmt)
        if fmt == 'eprj2':
            with sqlite3.connect(source) as db:
                db.execute('CREATE TABLE documents (uuid TEXT, docType INTEGER, dataStr TEXT)')
                db.execute("INSERT INTO documents VALUES ('pcb', 3, ?)", (payload,))
        else:
            with zipfile.ZipFile(source, 'w') as archive:
                archive.writestr('project.json', '{"pcbs":{"pcb":"PCB"}}')
                archive.writestr('PCB/pcb.epcb', '["DOCTYPE","PCB","1.8"]\n' + payload)
    else:
        payload = record('DOCHEAD', dict(docType='PCB', uuid='pcb'))
        payload += ''.join(record('LINE', dict(layerId=11, startX=a[0], startY=a[1],
                                              endX=b[0], endY=b[1], width=0), f'e{i}')
                           for i, (a, b) in enumerate(edges))
        payload += record('PAD', dict(layerId=1, netName='N', centerX=200, centerY=200,
                                     defaultPad={'padType': 'RECT', 'width': 24, 'height': 24}), 'p')
        payload += record(primitive, dict(layerId=3, x=200, y=200, text='R', key='Ref', value='R',
                                         valueVisible=True, fontSize=40, strokeWidth=6, origin='CENTER_MIDDLE'), 's')
        source = tmp_path / ('source.' + fmt)
        if fmt == 'epro2':
            with zipfile.ZipFile(source, 'w') as archive:
                archive.writestr('project2.json', '{"version":3}')
                archive.writestr('pcb.epru', payload)
        else:
            (source / 'pcb').mkdir(parents=True)
            (source / 'project.eprj3').write_text('{}')
            (source / 'pcb' / 'pcb.epcb2').write_text(payload)
    original = snapshot(source)
    board = parse_all(source)[0]
    assert board.texts[0].bbox_mm is not None
    action = move_plan(board)
    assert action['action'] == MOVE_ACTION
    _, verification = apply_plan(board, {'actions': [action]})
    assert verification['actions'][0]['status'] == 'applied'
    output = tmp_path / ('fixed.' + fmt)
    write_applied_actions(source, output, [(board, {'verification': verification})])
    reparsed = parse_all(output)[0]
    assert snapshot(source) == original
    expected = [v + d for v, d in zip(board.texts[0].xy, action['after'], strict=True)]
    assert reparsed.texts[0].xy == pytest.approx(expected)
    assert text_move_reason(reparsed, 'text:0', .2, .15) is None
    assert not check(reparsed)['violations']


def test_through_hole_pad_blocks_both_silk_sides_even_with_surface_layer_id():
    board = fixture_board()
    board.texts[0].layer = 4
    board.pads[0].hole = .3
    board.pads[0].mask_expansion_mm = None
    reason = text_move_reason(board, 'text:0', .2, .15)
    assert 'pad:0' in reason and '默认值' in reason
