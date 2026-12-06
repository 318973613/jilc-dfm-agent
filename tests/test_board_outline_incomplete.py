"""Incomplete outer contours must not turn closed cutouts into board material."""

import json
import zipfile
from copy import deepcopy
from itertools import permutations, product
from math import dist

import pytest

from dfm_agent.models import Board, CopperPolygon, Text, Track, Via
from dfm_agent.parser import parse_all
from dfm_agent.parser.eprj2 import path_points
from dfm_agent.rules.engine import _outline_chains, _outline_rings, check

OUTER = [(0, 0), (20, 0), (20, 20), (0, 20), (0, 0)]
HOLE = [(8, 8), (12, 8), (12, 12), (8, 12), (8, 8)]


def findings(board):
    return {v['rule_id']: v for v in check(board)['violations']}


@pytest.mark.parametrize('gap', [0.0000254, .02086058, .0266, 1])
def test_open_outer_with_closed_hole_is_unknown_not_outside(gap):
    outer = OUTER[:-1] + [(0, gap)]
    board = Board(board_outline=[outer, HOLE],
                  tracks=[Track(.2, 1, 'A', [(2, 2), (3, 2)])],
                  vias=[Via(.3, .6, 'A', (4, 4))],
                  texts=[Text(3, (2, 4), 'R', .2, 1)])
    before = deepcopy(board.board_outline)
    result = findings(board)
    assert set(result) == {'unclosed_board_outline'}
    diagnostic = result['unclosed_board_outline']
    assert diagnostic['severity'] == 'error'
    assert diagnostic['tier'] == 'invalid_geometry'
    assert diagnostic['open_chain_count'] == diagnostic['closed_ring_count'] == 1
    assert diagnostic['open_chain_endpoints_mm'] == [[(0, 0), (0, gap)]]
    assert board.board_outline == before  # No snapping, closing, or invented boundary.
    assert not _outline_rings(board.board_outline)


@pytest.mark.parametrize('complete', [False, True])
def test_known_edge_distances_remain_enforced(complete):
    outer = OUTER if complete else OUTER[:-1] + [(0, .01)]
    board = Board(board_outline=[outer, HOLE],
                  tracks=[Track(.2, 1, 'A', [(2, .2), (3, .2)])],
                  vias=[Via(.3, .6, 'A', (4, .2))],
                  texts=[Text(3, (5, .1), 'R', .2, 1)],
                  copper_polygons=[CopperPolygon('B', 2, [[(6, .1), (7, .1), (7, .4), (6, .4), (6, .1)]])])
    result = findings(board)
    assert result['copper_to_board_edge']['measured_mm'] == pytest.approx(.1)
    assert result['drill_to_board_edge']['measured_mm'] == pytest.approx(.05)
    assert result['silk_on_board_edge']['measured_mm'] == 0
    silk = result['silk_on_board_edge']
    assert silk['threshold_mm'] == .2
    assert silk['source'] == '经验值'
    assert silk['tier'] == 'below_recommended'
    assert silk['severity'] == 'warning'
    assert silk['limit_mm'] is silk['limit_source_url'] is None
    assert '需人工复核' in silk['consequence']
    assert ('unclosed_board_outline' in result) is not complete


def test_complete_fragmented_outline_retains_cutouts_islands_and_real_outside():
    # Shuffled and reversed segments form an exact outer contour.
    fragments = [[OUTER[2], OUTER[1]], [OUTER[0], OUTER[3]],
                 [OUTER[0], OUTER[1]], [OUTER[3], OUTER[2]]]
    island = [(30, 0), (40, 0), (40, 10), (30, 10), (30, 0)]
    paths = fragments + [HOLE, island]
    rings, unclosed = _outline_chains(paths)
    assert len(rings) == 3 and not unclosed
    for point, outside in [((2, 2), False), ((9, 9), True), ((25, 2), True), ((32, 2), False)]:
        x, y = point
        board = Board(board_outline=paths,
                      tracks=[Track(.2, 1, 'A', [(x, y), (x+.1, y)])],
                      vias=[Via(.3, .6, 'A', point)], texts=[Text(3, point, 'R', .2, 1)])
        result = findings(board)
        assert 'unclosed_board_outline' not in result
        for rule in ['outside_board', 'drill_to_board_edge', 'silk_outside_board']:
            assert (rule in result) is outside


def test_legacy_epro_preserves_outline_gaps_arcs_units_and_independent_pcbs(tmp_path):
    project = tmp_path / 'synthetic.epro'
    # Native mil coordinates, one open outline and one closed circular cutout.
    native = [1000, -1000, 'L', 1800, -1000, 1800, -1800, 1000, -1800, 1000, -1000.001]
    with zipfile.ZipFile(project, 'w') as archive:
        archive.writestr('project.json', json.dumps({'pcbs': {'a': 'first', 'b': 'second'}}))
        for uid, paths in [('a', [native, ['CIRCLE', 1400, -1400, 100]]),
                           ('b', [['R', 4000, 0, 100, 100, 0]])]:
            records = [['DOCTYPE', 'PCB', '1.8']] + [
                ['POLY', f'e{i}', 0, '', 11, 10, path, 1] for i, path in enumerate(paths)
            ]
            archive.writestr(f'PCB/{uid}.epcb', '\n'.join(json.dumps(r) for r in records))
    first, second = parse_all(project)
    assert first.board_outline[0] == path_points(native)[0]
    assert first.board_outline[0][0] == pytest.approx((25.4, -25.4))
    assert findings(first)['unclosed_board_outline']['open_chain_count'] == 1
    assert not findings(second)
    assert len(_outline_rings(second.board_outline)) == 1
    # Signed arc flattening also joins at exact endpoints without inferred gaps.
    arc_paths = path_points([0, 0, 'ARC', 180, 100, 0]) + path_points([100, 0, 'L', 0, 0])
    assert len(_outline_rings(arc_paths)) == 1


def test_incomplete_outline_still_flags_copper_crossing_known_edge():
    board = Board(board_outline=[OUTER[:-1]],
                  tracks=[Track(.2, 1, 'A', [(3, -1), (3, 1)])],
                  copper_polygons=[CopperPolygon('B', 2, [[(5, -1), (6, -1), (6, 1), (5, 1), (5, -1)]])])
    result = check(board)['violations']
    assert any(v['rule_id'] == 'unclosed_board_outline' for v in result)
    crossing = next(v for v in result if v['rule_id'] == 'outside_board')
    assert crossing['object'] == 'track:0'
    assert crossing['measured_mm'] == pytest.approx(-.1)
    assert any(v['rule_id'] == 'copper_to_board_edge' and v['measured_mm'] == 0 for v in result)


def test_openemg_pcb1_source_outline_has_real_gap_in_every_path_order():
    # PCB c4b56d39d127c626 in 01-OpenEMG_v0.01_DualBoard.epro2.
    # Native mil paths: 18d546bf6831bb79, 2c0d7bd5eb9f79aa, e1f759e04d6d5b82.
    native = [
        [-9.7244, -520.3088, 'L', -9.7244, -74.7637, 'ARC', -90, 61.1417, -3.8976,
         'L', 1616.2599, -3.8976, 'ARC', -90, 1687.126, -74.7637, 'L', 1687.126, -1370.0394,
         'ARC', -90, 1616.2599, -1440.9055, 'L', 61.1417, -1440.9055,
         'ARC', -90, -9.7244, -1370.0394, 'L', -9.7244, -916.5114],
        [12.0668, -902.4472, 'L', 4.3398, -902.4472, 'ARC', 90, -9.7244, -916.5114],
        [12.0668, -534.373, 'L', 4.3398, -534.373, 'ARC', -90, -9.7244, -520.3088],
    ]
    paths = [path_points(p)[0] for p in native]
    assert dist(paths[0][0], paths[2][-1]) == 0
    assert dist(paths[0][-1], paths[1][-1]) == 0
    assert dist(paths[1][0], paths[2][0]) == pytest.approx(9.34908468)
    before = deepcopy(paths)
    for order in permutations(range(3)):
        for reverse in product((False, True), repeat=3):
            fragments = [paths[i][::-1] if rev else paths[i] for i, rev in zip(order, reverse, strict=True)]
            rings, unclosed = _outline_chains(fragments)
            assert not rings and len(unclosed) == 1
            assert dist(unclosed[0][0], unclosed[0][-1]) == pytest.approx(9.34908468)
    assert paths == before
    diagnostic = findings(Board(board_outline=paths))['unclosed_board_outline']
    assert diagnostic['open_chain_count'] == 1
    assert diagnostic['closed_ring_count'] == 0
