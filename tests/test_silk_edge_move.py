"""Edge moves use the existing 2 mm grid and full safety gates."""

import json
import zipfile

import pytest

from dfm_agent.fix import apply_plan, plan
from dfm_agent.fix.silk_move import evaluate_text_move
from dfm_agent.models import Board, Text, Track
from dfm_agent.parser import parse_all
from dfm_agent.rules.engine import check, load_rules
from dfm_agent.writer import write_applied_actions
from dfm_agent.writer.epro import _patch_action


def edge_board():
    return Board(texts=[Text(3, (5, .1), 'R', .15, 1)],
                 board_outline=[[(0, 0), (12, 0), (12, 12), (0, 12), (0, 0)]])


def test_edge_move_eliminates_target_and_keeps_point_two_margin():
    board = edge_board()
    action = next(a for a in plan(board)['actions'] if a['rule_id'] == 'silk_on_board_edge')
    assert action['action'] == 'move_silk_text'
    fixed, result = apply_plan(board, {'actions': [action]})
    assert result['actions'][0]['status'] == 'applied'
    assert fixed.texts[0].xy[1] - .075 >= .2
    assert not check(fixed)['violations']
    assert board.texts[0].xy == (5, .1)
    forged = dict(action, after=[.0254, 0])
    assert evaluate_text_move(board, forged, load_rules()[1],
                              (None, 2, '1oz', '2layer', 'cnc', 'standard'), check(board)['violations'])[2]


def test_unclosed_outline_and_tracks_stay_manual():
    board = edge_board()
    board.board_outline[0].pop()
    assert all(a['action'] == 'manual_review' for a in plan(board)['actions'])
    board = edge_board()
    board.texts = []
    board.tracks = [Track(.15, 3, '', [(5, .1), (6, .1)])]
    assert all(a['action'] == 'manual_review' for a in plan(board)['actions'])


@pytest.mark.parametrize('primitive', ['STRING', 'ATTR'])
def test_legacy_outside_translation_signed_coordinates(primitive):
    row = (['STRING', 's', 0, 3, -100, -100, 'R', '', 40, 6] if primitive == 'STRING' else
           ['ATTR', 's', 0, '', 3, -100, -100, 'Ref', 'R', False, True, '', 40, 6])
    lines = [json.dumps(row) + '\r\n']
    _patch_action(lines, {'text': [(0, 9, 8)]},
                  dict(action='translate_silk', target='text:0', after=[.254, -.254]))
    expected = row.copy()
    x, y = (4, 5) if primitive == 'STRING' else (5, 6)
    expected[x], expected[y] = -90, -110
    assert json.loads(lines[0]) == expected and lines[0].endswith('\r\n')


@pytest.mark.parametrize('outside', [False, True])
def test_native_edge_and_old_outside_move_reparse(tmp_path, outside):
    edges = [((0, 0), (500, 0)), ((500, 0), (500, 500)),
             ((500, 500), (0, 500)), ((0, 500), (0, 0))]
    rows = [['LINE', f'e{i}', 0, '', 11, *a, *b, 0] for i, (a, b) in enumerate(edges)]
    rows += [['STRING', 's', 0, 3, 200, -5 if outside else 5, 'R', '', 40, 6]]
    source = tmp_path / 'source.epro'
    with zipfile.ZipFile(source, 'w') as z:
        z.writestr('project.json', '{"pcbs":{"pcb":"PCB"}}')
        z.writestr('PCB/pcb.epcb', '["DOCTYPE","PCB","1.8"]\n' + '\n'.join(map(json.dumps, rows)))
    board = parse_all(source)[0]
    actions = plan(board)
    _, verification = apply_plan(board, actions)
    assert any(a['status'] == 'applied' for a in verification['actions'])
    output = tmp_path / 'fixed.epro'
    write_applied_actions(source, output, [(board, {'verification': verification})])
    assert not check(parse_all(output)[0])['violations']
