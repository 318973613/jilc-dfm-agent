"""Rounded shortest silk translations must retain the original margin gates."""

import math
from copy import deepcopy

import pytest

from dfm_agent.fix import apply_plan, plan
from dfm_agent.fix.quantization import coordinate_mm
from dfm_agent.fix.silk_move import apply_translation, silk_move_is_valid, silk_translation
from dfm_agent.models import Board, Pad, Text, Track
from dfm_agent.rules.engine import check


def margin_board(kind, side, angle=0):
    # The exact delta ends in .35 micrometres, rounding towards the outside.
    x = -.20000035 if side == 'low' else 4.20000035
    obj = (Text(3, (x, 1), 'R', .15, 1) if kind == 'text'
           else Track(.2, 3, '', [(x, 1), (x, 2)]))
    board = Board(texts=[obj] if kind == 'text' else [], tracks=[obj] if kind == 'track' else [],
                  board_outline=[[(0, 0), (4, 0), (4, 4), (0, 4), (0, 0)]])
    if angle:
        def rotate(p):
            c, s = math.cos(angle), math.sin(angle)
            return (c * p[0] - s * p[1], s * p[0] + c * p[1])
        board.board_outline = [[rotate(p) for p in board.board_outline[0]]]
        obj.points = [rotate(p) for p in obj.points]
    return board, f'{kind}:0'


@pytest.mark.parametrize('kind', ['text', 'track'])
@pytest.mark.parametrize('side', ['low', 'high'])
def test_rounded_translation_is_feasible_on_actual_coordinates(kind, side):
    board, target = margin_board(kind, side)
    original = deepcopy(board)
    delta = silk_translation(board, target, .2)
    assert delta == [round(v, 6) for v in delta]
    apply_translation(board, target, delta)
    assert silk_move_is_valid(board, target, .2)
    # Native writer precision must also leave a feasible result.
    if kind == 'text':
        board.texts[0].xy = tuple(coordinate_mm(v) for v in board.texts[0].xy)
    else:
        board.tracks[0].points = [tuple(coordinate_mm(v) for v in p) for p in board.tracks[0].points]
    assert silk_move_is_valid(board, target, .2)
    assert not check(board)['violations']
    assert board != original


@pytest.mark.parametrize('angle', [.17, .73, 1.2, 2.7])
def test_oblique_outline_keeps_quantized_move_feasible(angle):
    board, target = margin_board('track', 'low', angle)
    delta = silk_translation(board, target, .2)
    apply_translation(board, target, delta)
    assert silk_move_is_valid(board, target, .2)
    assert not check(board)['violations']


def test_already_feasible_rounded_shortest_move_is_preserved():
    board, target = margin_board('track', 'low')
    board.tracks[0].points = [(-.2, 1), (-.2, 2)]
    assert silk_translation(board, target, .2) == [.500001, 0]


def test_original_validity_threshold_still_rejects_rounding_residual():
    board, target = margin_board('track', 'low')
    apply_translation(board, target, [.500001, 0])
    assert not silk_move_is_valid(board, target, .2)


def test_plan_apply_and_full_check_preserve_source_and_resolve_target():
    board, target = margin_board('text', 'low')
    original = deepcopy(board)
    proposed = plan(board)
    action = next(a for a in proposed['actions'] if a['target'] == target)
    assert action['action'] == 'translate_silk'
    fixed, result = apply_plan(board, proposed)
    assert result['actions'][0]['status'] == 'applied'
    assert result['remaining_violations'] == check(fixed)['violations'] == []
    assert board == original


def test_quantized_candidate_still_rejects_new_pad_overlap():
    board, target = margin_board('text', 'low')
    board.pads = [Pad('GND', 1, (.4, 1.15), 'RECT', .2, .2)]
    action = next(a for a in plan(board)['actions'] if a['target'] == target)
    assert action['action'] == 'manual_review'
    assert '新增违规' in action['reason']
    external = dict(action='translate_silk', target=target, after=silk_translation(board, target, .2))
    fixed, result = apply_plan(board, {'actions': [external]})
    assert fixed == board
    assert result['actions'][0]['status'] == 'manual_review'


def test_infeasible_and_concave_outlines_remain_rejected():
    board, target = margin_board('track', 'low')
    with pytest.raises(ValueError, match='无可行平移'):
        silk_translation(board, target, 2)
    board.board_outline = [[(0, 0), (4, 0), (2, 2), (4, 4), (0, 4), (0, 0)]]
    with pytest.raises(ValueError, match='凹板框'):
        silk_translation(board, target, .2)


def test_two_active_edges_and_clockwise_outline():
    board, target = margin_board('text', 'low')
    board.texts[0].xy = (-.20000035, -.10000035)
    board.board_outline[0].reverse()
    delta = silk_translation(board, target, .2)
    assert all(v > 0 for v in delta)
    apply_translation(board, target, delta)
    assert silk_move_is_valid(board, target, .2)
    assert not check(board)['violations']


@pytest.mark.parametrize('object_kind', ['text', 'line'])
def test_fractional_native_coordinates_survive_copy_writeback(tmp_path, object_kind):
    import json
    import sqlite3

    from dfm_agent.parser import parse_all
    from dfm_agent.writer import write_applied_actions
    from tests.test_fix_silk import make_move_source, snapshot

    source = make_move_source(tmp_path, 'eprj2', object_kind)
    with sqlite3.connect(source) as db:
        rows = [json.loads(row) for row in db.execute('SELECT dataStr FROM documents').fetchone()[0].splitlines()]
        rows[-1][4 if object_kind == 'text' else 5] = -100.00001
        db.execute('UPDATE documents SET dataStr=?', ('\n'.join(map(json.dumps, rows)) + '\n',))
    original = snapshot(source)
    board = parse_all(source)[0]
    _, verification = apply_plan(board, plan(board))
    action = next(a for a in verification['actions'] if a['action'] == 'translate_silk')
    assert action['status'] == 'applied'
    output = tmp_path / 'fixed.eprj2'
    write_applied_actions(source, output, [(board, {'verification': verification})])
    reparsed = parse_all(output)[0]
    assert silk_move_is_valid(reparsed, action['target'], .2)
    assert not check(reparsed)['violations']
    assert snapshot(source) == original
