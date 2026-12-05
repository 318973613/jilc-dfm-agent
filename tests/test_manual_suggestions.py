"""Manual advice is reviewable geometry, never an automatically applied action."""

import json
import math
import subprocess
import sys
from copy import deepcopy

import pytest

from dfm_agent.fix import apply_plan, plan
from dfm_agent.fix.suggestions import manual_suggestions, suggestion_text
from dfm_agent.models import Board, Pad, Track, Via
from dfm_agent.parser import parse_all
from dfm_agent.quickstart import generate_demo_eprj3
from dfm_agent.report_html import create_report
from dfm_agent.rules.engine import check


@pytest.fixture
def demo(tmp_path):
    path = generate_demo_eprj3(tmp_path / 'demo.eprj3')
    return path, parse_all(path)[0]


def _suggestion(board, rule, target):
    return next(s for s in plan(board)['manual_suggestions'] if s['rule_id'] == rule and s['object'] == target)


def _apply_and_check(board, suggestion):
    candidate = deepcopy(board)
    move = suggestion['move']
    kind, index = move['target'].split(':')
    obj = getattr(candidate, {'via': 'vias', 'track': 'tracks', 'pad': 'pads'}[kind])[int(index)]
    if kind == 'track':
        obj.points = [tuple(p) for p in move['target_mm']]
    else:
        obj.xy = tuple(move['target_mm'][0])
    assert not any(v['rule_id'] == suggestion['rule_id'] and v['object'] == suggestion['object']
                   for v in check(candidate)['violations'])


def test_try_eprj3_via_direction_value_and_recheck(demo):
    _, board = demo
    before = board.to_dict()
    s = _suggestion(board, 'drill_to_board_edge', 'via:0')
    assert s['move']['delta_mm'] == pytest.approx([0, -25.8524], abs=1.01e-6)
    assert s['move']['target_mm'][0] == pytest.approx([38.1, -.4524], abs=1.01e-6)
    assert s['move']['target_mil'][0] == pytest.approx([1500, -.4524 / .0254], abs=1.01e-6)
    _apply_and_check(board, s)
    fixed, _ = apply_plan(board, plan(board))
    assert fixed.vias[0].xy == board.vias[0].xy
    assert board.to_dict() == before


def test_try_eprj3_track_direction_endpoints_and_recheck(demo):
    _, board = demo
    s = _suggestion(board, 'outside_board', 'track:0')
    assert s['move']['delta_mm'] == pytest.approx([0, -2.5654], abs=1.01e-6)
    for actual, expected in zip(s['move']['target_mil'], [[100, -1], [1000, -1]], strict=True):
        assert actual == pytest.approx(expected, abs=1.01e-6)
    assert [p['endpoint'] for p in s['move']['outside_points']] == ['start', 'end']
    assert [p['outside_distance_mm'] for p in s['move']['outside_points']] == pytest.approx([2.54, 2.54])
    _apply_and_check(board, s)


def test_track_single_outside_endpoint(demo):
    _, board = demo
    board.tracks[0].points = [(2.54, -2.54), (-.254, -2.54)]
    s = _suggestion(board, 'outside_board', 'track:0')
    assert s['move']['delta_mm'] == pytest.approx([.2794, 0], abs=1.01e-6)
    assert s['move']['outside_points'][0]['point_index'] == 1
    assert s['move']['outside_points'][0]['outside_distance_mm'] == pytest.approx(.254)
    _apply_and_check(board, s)


def test_hole_spacing_shortest_translation():
    board = Board(vias=[Via(.3, .5, 'A', (1, 1)), Via(.3, .5, 'B', (1.4, 1))])
    s = next(s for s in plan(board)['manual_suggestions'] if 'spacing' in s['rule_id'])
    assert s['status'] == 'computed'
    assert s['move']['delta_mm'][1] == 0
    assert s['move']['delta_mm'][0] > 0
    _apply_and_check(board, s)


def test_parallel_track_spacing_and_pad_movement():
    board = Board(tracks=[Track(.2, 1, 'A', [(0, 0), (3, 0)]), Track(.2, 1, 'B', [(0, .25), (3, .25)])])
    s = _suggestion(board, 'min_clearance', 'track:0/track:1')
    assert s['move']['delta_mm'] == pytest.approx([0, -.077])
    _apply_and_check(board, s)
    board = Board(pads=[Pad('P', 1, (1, .55), 'RECT', 1, 1)],
                  tracks=[Track(.2, 1, 'T', [(0, 0), (3, 0)])])
    s = _suggestion(board, 'pad_track_clearance', 'pad:0/track:0')
    assert s['move']['delta_mm'][1] > 0
    _apply_and_check(board, s)


def test_unavailable_geometry_has_reason():
    violation = {'rule_id': 'drill_to_board_edge', 'object': 'via:0', 'threshold_mm': .3}
    actions = [{'action': 'manual_review', 'reason': 'manual'}]
    for board in [Board(), Board(vias=[Via(.3, .5, 'A', (0, 0))])]:
        s = manual_suggestions(board, [violation], actions)[0]
        assert s['status'] == 'unavailable' and s['reason']
    board = Board(vias=[Via(.3, .5, 'A', (0, 0)), Via(.3, .5, 'B', (0, 0))])
    assert any(s['status'] == 'unavailable' and '重合' in s['reason'] for s in plan(board)['manual_suggestions'])


def test_cli_json_backward_compatible_and_reports(demo, tmp_path):
    path, board = demo
    args = [sys.executable, '-m', 'dfm_agent', 'fix', str(path), '--dry-run']
    output = subprocess.run(args, capture_output=True, text=True, check=True)
    result = json.loads(output.stdout)
    assert {'plan', 'verification', 'profile', 'profile_source', 'detected_copper_layer_count'} <= result.keys()
    expected = {'actions', 'violations_before', 'violations_after', 'network_unchanged', 'remaining_violations'}
    assert expected <= result['verification'].keys()
    assert result['manual_suggestions'] == result['plan']['manual_suggestions']
    assert all('target' in a and 'action' in a and 'before' in a and 'after' in a for a in result['plan']['actions'])
    text = subprocess.run(args + ['--format', 'text'], capture_output=True, text=True, check=True).stdout
    html = create_report(board, path, tmp_path / 'report.html').read_text()
    for report in (text, html):
        assert '人工处理建议' in report and 'dx=' in report and 'mil' in report and '越出' in report


def test_negative_zero_and_six_decimal_output(demo):
    _, board = demo
    for item in plan(board)['manual_suggestions']:
        if item['status'] != 'computed':
            continue
        move = item['move']
        values = move['delta_mm'] + move['delta_mil']
        values += [x for key in ('target_mm', 'target_mil') for point in move[key] for x in point]
        assert all(value == round(value, 6) for value in values)
        assert all(math.copysign(1, value) == 1 for value in values if value == 0)
        assert '-0.000000' not in suggestion_text(item)


@pytest.mark.parametrize('sign', [-1, 1])
def test_fractional_spacing_rounds_away_and_rechecks(sign):
    board = Board(tracks=[Track(.2, 1, 'A', [(0, sign * .00000031), (3, sign * .00000031)]),
                          Track(.2, 1, 'B', [(0, sign * .25000049), (3, sign * .25000049)])])
    s = _suggestion(board, 'min_clearance', 'track:0/track:1')
    assert s['status'] == 'computed'
    move = s['move']
    assert sign * move['delta_mm'][1] < 0
    assert abs(move['target_mm'][0][1] - sign * .25000049) >= .327
    _apply_and_check(board, s)
    candidate = deepcopy(board)
    candidate.tracks[0].points = [tuple(p[i] + move['delta_mm'][i] for i in range(2))
                                 for p in candidate.tracks[0].points]
    assert not any(v['rule_id'] == 'min_clearance' for v in check(candidate)['violations'])


@pytest.mark.parametrize('coordinate', [(.30000031, .30000047), (1.90000031, 1.90000047)])
def test_oblique_outline_rounded_destinations_recheck(coordinate):
    board = Board(vias=[Via(.3, .5, 'A', coordinate)],
                  board_outline=[[(0, 0), (4, 0), (0, 4), (0, 0)]])
    s = _suggestion(board, 'drill_to_board_edge', 'via:0')
    assert s['status'] == 'computed'
    _apply_and_check(board, s)


@pytest.mark.parametrize('unit', [1.0, .0254])
@pytest.mark.parametrize('field', ['delta', 'target'])
def test_displayed_advice_all_units_recheck(demo, unit, field):
    _, board = demo
    for s in plan(board)['manual_suggestions']:
        if s['status'] != 'computed':
            continue
        candidate = deepcopy(board)
        move = s['move']
        kind, index = move['target'].split(':')
        obj = getattr(candidate, {'via': 'vias', 'pad': 'pads', 'track': 'tracks'}[kind])[int(index)]
        suffix = '_mm' if unit == 1 else '_mil'
        if field == 'delta':
            points = obj.points if kind == 'track' else [obj.xy]
            targets = [[p[i] + move['delta' + suffix][i] * unit for i in range(2)] for p in points]
        else:
            targets = [[x * unit for x in p] for p in move['target' + suffix]]
        if kind == 'track':
            obj.points = [tuple(p) for p in targets]
        else:
            obj.xy = tuple(targets[0])
        assert not any(v['rule_id'] == s['rule_id'] and v['object'] == s['object']
                       for v in check(candidate)['violations'])
