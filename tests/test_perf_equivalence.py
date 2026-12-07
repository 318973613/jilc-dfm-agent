"""Compare indexed topology against the original complete pair predicate."""

import math
import random
from itertools import combinations

import pytest

from dfm_agent.fix.accept_moves import linked, nodes, topology
from dfm_agent.models import Board, Pad, Track, Via


def brute_topology(board):
    return {(a, b) for (a, p), (b, q) in combinations(nodes(board).items(), 2) if linked(p, q)}


@pytest.mark.parametrize('seed', range(8))
def test_track_clearance_preserves_complete_check_and_order(seed, monkeypatch):
    from dfm_agent.rules import engine

    rng = random.Random(seed)
    board = Board()
    for _ in range(12):
        points = [(rng.uniform(-3, 3), rng.uniform(-3, 3)) for _ in range(12)]
        board.tracks.append(Track(rng.choice([0., .1, .3]), rng.choice([1, 2, 12]),
                                  rng.choice(['', 'A', 'B']), points))
    # Threshold neighbours, shared endpoints with missing nets, and zero edges.
    for delta in (-1e-5, -1e-9, 0., 1e-9, 1e-5):
        board.tracks.append(Track(.2, 1, 'A', [(10., 0.), (11., 0.), (11., 0.)]))
        board.tracks.append(Track(.2, 1, 'B', [(10., .3 + delta), (11., .3 + delta)]))
    actual = engine.check(board)

    def exhaustive(self, other, limit):
        return min((engine._segment_distance(a, b, c, d)
                    for a, b in self.segments for c, d in other.segments), default=math.inf)

    monkeypatch.setattr(engine._TrackSegments, 'distance', exhaustive)
    assert actual == engine.check(board)


@pytest.mark.parametrize('limit', [0., 1e-9, .1, 2., -1., math.inf, math.nan])
def test_track_segment_index_retains_relevant_exact_minimum(limit):
    from dfm_agent.rules.engine import _segment_distance, _TrackSegments

    segments = [((0., 0.), (0., 0.)), ((-1., 0.), (1., 0.)),
                ((-10000., 2.), (10000., 2.))]
    for offset in (0., 1e-12, .05, 100.):
        other = [((x, y + offset), (u, v + offset)) for (x, y), (u, v) in segments]
        expected = min(_segment_distance(a, b, c, d) for a, b in segments for c, d in other)
        actual = _TrackSegments(segments).distance(_TrackSegments(other), limit)
        if expected <= limit or not math.isfinite(limit) or limit < 0:
            assert actual == expected
        else:
            assert actual > limit


@pytest.mark.parametrize('hole', [False, True])
def test_keepout_reuses_polygon_hits_only_within_geometry_transaction(hole, monkeypatch):
    from types import SimpleNamespace

    from dfm_agent.rules import engine, keepout

    square = [(0., 0.), (10., 0.), (10., 10.), (0., 10.)]
    rings = [square, [(1., 1.), (9., 1.), (9., 9.), (1., 9.)]] if hole else [square]
    polygon = SimpleNamespace(rings=[[(2., 2.), (3., 2.), (3., 3.), (2., 3.)]],
                              source_id='fill', kind='fill', layer=1)
    board = Board(copper_polygons=[polygon])
    board.parser_info = {'regions': [dict(id='region', rings=rings, layer=1, prohibit_types=['FILL'])]}
    rule = dict(id='keepout_violation', severity='error', source_url='source')
    calls = []
    original = engine._PreparedCopper.touches

    def counted(self, other):
        calls.append((self, other))
        return original(self, other)

    monkeypatch.setattr(engine._PreparedCopper, 'touches', counted)
    token = engine._fill_geometry_cache.set({})
    try:
        first = keepout.violations(board, rule)
        assert bool(first) is not hole
        assert keepout.violations(board, rule) == first
        assert len(calls) == 1
    finally:
        engine._fill_geometry_cache.reset(token)
    assert keepout.violations(board, rule) == first
    assert len(calls) == 2
    polygon.rings[0][:] = [(20., 20.), (21., 20.), (21., 21.), (20., 21.)]
    assert keepout.violations(board, rule) == []


@pytest.mark.parametrize('parsed', [False, True])
def test_keepout_report_cache_matches_fresh_checks_after_envelope_edits(parsed):
    from copy import deepcopy

    from dfm_agent.rules import engine, keepout

    board = Board(tracks=[Track(.2, 1, 'A', [(0., 0.), (1., 0.)])],
                  vias=[Via(.2, .4, 'A', (0., 0.))])
    board.parser_info = {'regions': [dict(id='r', rings=[[(-1., -1.), (2., -1.), (2., 2.), (-1., 2.)]],
                                        layer=1, prohibit_types=['TRACK', 'VIA'])]}
    if parsed:
        board.parser_info['keepout_objects'] = [dict(id='t', kind='TRACK', layer=1,
                                                     points=[(0., 0.), (1., 0.)], radius=.1)]
    rule = dict(id='keepout_violation', severity='error', source_url='source')
    token = engine._fill_geometry_cache.set({})
    try:
        for edit in range(6):
            if edit == 1:
                board.tracks[0].points[:] = [(10., 10.), (11., 10.)]
                board.vias[0].xy = (10., 10.)
            elif edit == 2:
                board.tracks[0].width = 40.
                board.vias[0].diameter = 40.
            elif edit == 3:
                board.tracks[0].layer = 2
                board.vias[0].layer = 2
            elif edit == 4 and parsed:
                board.parser_info['keepout_objects'][0]['points'][0] = (10., 10.)
            elif edit == 5:
                rule['severity'] = 'warning'
                board.parser_info['regions'][0]['prohibit_types'] = ['VIA']
            actual = keepout.violations(board, rule)
            expected = deepcopy(actual)
            if actual:
                actual[0]['object'] = 'post-processor annotation'
                actual[0]['location'] = ['changed']
            assert keepout.violations(board, rule) == expected
            fresh = engine._fill_geometry_cache.set(None)
            try:
                assert keepout.violations(board, rule) == expected
            finally:
                engine._fill_geometry_cache.reset(fresh)
    finally:
        engine._fill_geometry_cache.reset(token)


@pytest.mark.parametrize('seed', range(5))
def test_topology_preserves_ordered_pairs_and_wildcard_layers(seed):
    rng = random.Random(seed)
    board = Board()
    for _i in range(100):
        xy = tuple(rng.choice([-2e-6, -1e-6, 0, 1e-6, 2e-6, 1.]) + rng.choice([0, 1e-12]) for _ in range(2))
        net = rng.choice(['', 'A', 'B', 'a'])
        layer = rng.choice([1, 2, 12])
        board.tracks.append(Track(.2, layer, net, [xy, (xy[0] + .5, xy[1])]))
        board.pads.append(Pad(net, layer, xy, hole=rng.choice([None, .2])))
        board.vias.append(Via(.2, .5, net, xy, layer))
    assert topology(board) == brute_topology(board)


@pytest.mark.parametrize('x', [math.nan, math.inf, -math.inf, 1e300, 1e9 + 1])
def test_topology_retains_legacy_extreme_coordinate_behavior(x):
    board = Board(tracks=[Track(.2, 1, 'A', [(x, 0), (0, 0)]),
                          Track(.2, 1, 'A', [(x, 0), (1e-6, 0)])])
    assert topology(board) == brute_topology(board)


@pytest.mark.parametrize('seed', range(10))
def test_nearest_segment_matches_exhaustive_first_minimum(seed):
    from dfm_agent.rules.engine import _nearest_segment, _segment_box, _segment_distance

    rng = random.Random(seed)
    edges = [(tuple(rng.uniform(-20, 20) for _ in range(2)),
              tuple(rng.uniform(-20, 20) for _ in range(2))) for _ in range(60)]
    # Degenerate segments, repeated ties and the intersection tolerance boundary.
    edges += [((0., 0.), (0., 0.)), ((0., 0.), (1., 0.))] * 2
    boxes = [_segment_box(*edge) for edge in edges]
    for a, b in edges + [((0., 1e-13), (1., 1e-13)), ((100., 100.), (100., 100.))]:
        distances = [_segment_distance(a, b, c, d) for c, d in edges]
        expected = min(range(len(edges)), key=distances.__getitem__)
        assert _nearest_segment(a, b, edges, boxes) == (expected, distances[expected])


@pytest.mark.parametrize('seed', range(10))
def test_boundary_distance_matches_complete_cartesian_minimum(seed):
    from dfm_agent.rules.engine import _boundary_distance, _segment_box, _segment_distance

    rng = random.Random(seed)
    for count in (0, 1, 30):
        segments = [(tuple(rng.uniform(-20, 20) for _ in range(2)),
                     tuple(rng.uniform(-20, 20) for _ in range(2))) for _ in range(count)]
        for edges in ([], segments, [((0., -50.), (0., 50.))],
                      [((100., 100.), (100., 100.)), ((99., 99.), (99., 99.))]):
            expected = min((_segment_distance(a, b, c, d) for a, b in segments for c, d in edges),
                           default=math.inf)
            assert _boundary_distance(segments, edges, [_segment_box(*e) for e in edges]) == expected


@pytest.mark.parametrize('seed', range(8))
def test_prepared_fill_preserves_legacy_geometry_predicates(seed):
    from dfm_agent.rules.engine import (
        _copper_rings,
        _inside,
        _point_segment,
        _polygon_distance,
        _PreparedCopper,
        _ring_segments,
        _segment_polygon_distance,
    )

    rng = random.Random(seed)
    # Include holes, disconnected rings, self intersections, repeated points and
    # zero edges: no validity repair or changed winding semantics is permitted.
    values = [
        [],
        [(0., 0.), (4., 0.), (4., 4.), (0., 4.)],
        [[(0., 0.), (4., 0.), (4., 4.), (0., 4.)], [(1., 1.), (3., 1.), (3., 3.), (1., 3.)]],
        [(0., 0.), (4., 4.), (0., 4.), (4., 0.), (4., 0.)],
        [[(10., 10.), (11., 10.), (10., 11.)], [(0., 0.), (1., 0.), (0., 1.)]],
        [tuple(rng.uniform(-5, 5) for _ in range(2)) for _ in range(30)],
    ]
    prepared = [_PreparedCopper(_copper_rings(v)) for v in values]
    points = [tuple(rng.uniform(-6, 12) for _ in range(2)) for _ in range(30)]
    points += [(x, y + delta) for x, y in values[1] for delta in (0., 1e-12, 0.999e-8, 1.001e-8)]
    points += [(2., y) for y in (-2., 0., 2., 4., 6.)]
    for copper in prepared:
        for point in points:
            assert copper.inside(point) == _inside(point, copper.rings)
            expected = (0. if _inside(point, copper.rings) else
                        min((_point_segment(point, a, b) for a, b in _ring_segments(copper.rings)), default=math.inf))
            assert copper.point_distance(point) == expected
        for a, b in zip(points, points[1:], strict=False):
            assert copper.segment_distance(a, b) == _segment_polygon_distance(a, b, copper.rings)
        for other in prepared:
            assert copper.touches(other) == (_polygon_distance(copper.rings, other.rings) <= 1e-9)


def test_fill_cache_is_scoped_and_rebuilt_after_caller_edits():
    from dfm_agent.fix.via_clearance import clearance_transaction
    from dfm_agent.rules.engine import _prepared_copper

    value = [(0., 0.), (1., 0.), (0., 1.)]

    @clearance_transaction
    def prepare():
        copper = _prepared_copper(value)
        assert _prepared_copper(value) is copper
        return copper

    first = prepare()
    value[1] = (10., 0.)
    second = prepare()
    assert first.box != second.box
    assert _prepared_copper(value) is not second


@pytest.mark.parametrize('gap', [-1e-8, 0., 1e-12, 0.999e-9, 1.001e-9, 0.999e-8, 1.001e-8])
def test_indexed_keepout_retains_contact_tolerances(gap):
    from dfm_agent.rules.engine import _copper_rings, _polygon_distance, _PreparedCopper

    a = _copper_rings([(0., 0.), (1., 0.), (1., 1.), (0., 1.)])
    b = _copper_rings([(1. + gap, 0.), (2., 0.), (2., 1.), (1. + gap, 1.)])
    assert _PreparedCopper(a).touches(_PreparedCopper(b)) == (_polygon_distance(a, b) <= 1e-9)


@pytest.mark.parametrize('seed', range(8))
def test_large_fill_vertex_index_matches_full_containment_and_contact(seed):
    from dfm_agent.rules.engine import _copper_rings, _polygon_distance, _PreparedCopper

    rng = random.Random(seed)
    # Exercise both indexed operands, holes, disconnected rings, and exact
    # contact/inside tolerance boundaries against the exhaustive predicates.
    ring = [(10 * math.cos(i * math.tau / 96), 10 * math.sin(i * math.tau / 96)) for i in range(96)]
    fill = _PreparedCopper(_copper_rings([ring, [(20., 20.), (21., 20.), (20., 21.)]]))
    probes = []
    probes.append([[(-2., -2.), (2., -2.), (2., 2.), (-2., 2.)],
                   [(-1., -1.), (1., -1.), (1., 1.), (-1., 1.)]])
    probes += [[(10. + gap, -1.), (11., -1.), (11., 1.), (10. + gap, 1.)]
               for gap in (-1e-8, 0., 1e-12, .999e-9, 1.001e-9, .999e-8, 1.001e-8)]
    probes += [[(x + dx, y + dy) for dx, dy in ((0., 0.), (.1, 0.), (.1, .1), (0., .1))]
               for x, y in [(rng.uniform(-22, 22), rng.uniform(-22, 22)) for _ in range(8)]]
    probes += [ring, [(x + 100, y) for x, y in ring]]
    for value in probes:
        other = _PreparedCopper(_copper_rings(value))
        for a, b in ((fill, other), (other, fill)):
            expected = any(b.inside(p) for r in a.rings for p in r)
            assert a._vertex_inside(b) == expected
            assert a.touches(b) == (_polygon_distance(a.rings, b.rings) <= 1e-9)
    assert fill.vertex_index is not None


@pytest.mark.parametrize('height', [False, True])
@pytest.mark.parametrize('expansion', [None, .1, -.1, math.nan, True])
def test_silk_proposals_match_uncached_search_and_refresh_after_edits(monkeypatch, height, expansion):
    from copy import deepcopy

    import dfm_agent.fix.silk_move as silk
    from dfm_agent.rules.engine import check, load_rules
    from tests.test_fix_silk_move import OPTIONS, fixture_board
    from tests.test_text_height_move import board_fixture

    board = board_fixture() if height else fixture_board()
    if height:
        board.pads.append(Pad('N', 1, (5, 5), 'RECT', .6, .6))
    board.pads[0].mask_expansion_mm = expansion
    selected = load_rules()[1]
    baseline = check(board)['violations']
    finding = (dict(object='text:0', rule_id='min_silk_height', threshold_mm=1.) if height
               else dict(object='text:0/pad:0', rule_id='silk_pad_overlap'))
    propose = silk.propose_height_move if height else silk.propose_text_move
    original = deepcopy(board)
    builds = []
    build = silk._pad_obstacle

    def measured(pad, i):
        builds.append(i)
        return build(pad, i)

    monkeypatch.setattr(silk, '_pad_obstacle', measured)
    fast = propose(board, finding, selected, OPTIONS, baseline)
    assert builds == [0]
    assert silk._pad_obstacles.get() is None
    # A new proposal must observe in-place pad/mask edits. Compare its full
    # selected action/rejection reasons to an exhaustive uncached search.
    board.pads[0].mask_expansion_mm = .2
    board.pads[0].rotation_degrees = 35
    changed = propose(board, finding, selected, OPTIONS, baseline)
    assert builds == [0, 0]
    monkeypatch.setattr(silk, '_cached_pad_obstacle', measured)
    assert propose(original, finding, selected, OPTIONS, baseline) == fast
    assert propose(board, finding, selected, OPTIONS, baseline) == changed
    if not height and (expansion is None or expansion == .1):
        assert len(builds) > 4  # Repeated candidates used to rebuild the same pad.


def test_silk_obstacle_cache_is_cleared_when_search_raises(monkeypatch):
    import dfm_agent.fix.silk_move as silk
    from tests.test_fix_silk_move import OPTIONS, fixture_board

    def fail(*args):
        raise RuntimeError('interrupted proposal')

    monkeypatch.setattr(silk, 'text_move_reason', fail)
    with pytest.raises(RuntimeError, match='interrupted proposal'):
        silk.propose_text_move(fixture_board(), {'object': 'text:0/pad:0'}, [], OPTIONS, [])
    assert silk._pad_obstacles.get() is None


@pytest.mark.parametrize('seed', range(8))
def test_manufacturing_index_matches_full_outline_predicates(seed, monkeypatch):
    from dfm_agent.models import Text
    from dfm_agent.rules import manufacturing
    from dfm_agent.rules.engine import _segment_distance, load_rules

    rng = random.Random(seed)
    board = Board(
        board_outline=[[(0., 0.), (10., 0.), (10., 10.), (6., 10.), (6., 3.),
                        (4., 3.), (4., 10.), (0., 10.), (0., 0.)],
                       [(1., 1.), (2., 1.), (2., 2.), (1., 2.), (1., 1.)]],
        texts=[Text(3, (rng.uniform(-1, 11), rng.uniform(-1, 11)), 'AB', .1, .8)
               for _ in range(30)] + [Text(3, (x, y), 'T', .0, .5)
                                     for x, y in [(0., 0.), (4., 3.), (1., 1.), (1., 1. + 1e-9)]],
    )
    rules = {r['kind']: r for r in load_rules()[1]}
    actual = manufacturing.violations(board, rules)
    original = manufacturing._box_outside
    monkeypatch.setattr(manufacturing, '_box_outside', lambda rect, rings, prepared: original(rect, rings))
    monkeypatch.setattr(manufacturing, '_boundary_distance',
                        lambda segments, edges, boxes: min(_segment_distance(a, b, c, d)
                                                          for a, b in segments for c, d in edges))
    manufacturing._text_outline.cache_clear()
    assert actual == manufacturing.violations(board, rules)


def test_text_outline_cache_observes_geometry_and_rule_edits(monkeypatch):
    from copy import deepcopy

    from dfm_agent.models import Text
    from dfm_agent.rules import manufacturing
    from dfm_agent.rules.engine import load_rules

    board = Board(board_outline=[[(0., 0.), (10., 0.), (10., 10.), (0., 10.), (0., 0.)]],
                  texts=[Text(3, (.05, 2.), 'AB', .1, .8)])
    rules = {r['kind']: r for r in load_rules()[1]}
    original = manufacturing._text_outline
    original.cache_clear()
    snapshots = []
    for edit in range(4):
        if edit == 1:
            rules = deepcopy(rules)
            rules['silk_on_board_edge']['threshold_mm'] = 2.
        elif edit == 2:
            board.board_outline[0][0] = (-1., 0.)
        elif edit == 3:
            board.texts[0].xy = (11., 2.)
        actual = manufacturing.violations(board, rules)
        assert manufacturing.violations(board, rules) == actual
        with monkeypatch.context() as patch:
            patch.setattr(manufacturing, '_text_outline', original.__wrapped__)
            assert manufacturing.violations(board, rules) == actual
        snapshots.append(actual)
    assert snapshots[0] != snapshots[1]
    assert snapshots[2] != snapshots[3]


@pytest.mark.parametrize('invalid_index', [None, 0, 90, 199])
def test_silk_pad_index_preserves_scan_reason_and_transaction_edits(invalid_index, monkeypatch):
    from copy import copy

    from dfm_agent.fix import silk_move as silk
    from dfm_agent.models import Text

    rng = random.Random(305)
    board = Board(board_outline=[[(0., 0.), (20., 0.), (20., 20.), (0., 20.), (0., 0.)]],
                  pads=[Pad('A', rng.choice([1, 2, 12]), (rng.uniform(1, 19), rng.uniform(1, 19)),
                            'RECT', .5, .5) for _ in range(200)])
    if invalid_index is not None:
        board.pads[invalid_index].mask_expansion_mm = -1
    positions = [(rng.uniform(1, 19), rng.uniform(1, 19)) for _ in range(100)]

    @silk._obstacle_transaction
    def reasons():
        result = []
        for xy in positions:
            candidate = copy(board)
            candidate.texts = [Text(3, xy, 'T', .1, .5)]
            result.append(silk.text_move_reason(candidate, 'text:0', .1, .15))
        return result

    for _ in range(2):
        actual = reasons()
        with monkeypatch.context() as patch:
            patch.setattr(silk, '_near_pad_obstacles', lambda board, *args: enumerate(board.pads))
            assert actual == reasons()
        board.pads[0].xy = positions[0]
        board.pads[0].mask_expansion_mm = .2
        board.pads[0].layer = 1
    assert silk._pad_obstacles.get() is None


@pytest.mark.parametrize('regions', [[], [dict(region_type='OTHER')]])
def test_keepout_without_prohibitions_skips_geometry(regions, monkeypatch):
    from dfm_agent.models import CopperPolygon
    from dfm_agent.rules import engine, keepout

    board = Board(copper_polygons=[CopperPolygon('A', 1, [[(0., 0.), (1., 0.), (0., 1.)]])])
    board.parser_info = {'regions': regions}

    def unexpected(value):
        pytest.fail('no prohibition requires polygon preparation')

    monkeypatch.setattr(engine, '_prepared_copper', unexpected)
    assert keepout.violations(board, {}) == []


# HEAD exhaustive oracle: retain its arithmetic and error messages independently
# of the cached proof, so geometry/tolerance changes cannot validate themselves.
def _legacy_outline_constraints(board, target, margin, envelope=None):
    from dfm_agent.fix.silk_move import _geometry
    from dfm_agent.rules.engine import _outline_rings

    rings = _outline_rings(board.board_outline)
    if len(rings) != 1:
        raise ValueError("板框缺失或包含多轮廓/挖孔，无法证明安全平移")
    ring = rings[0]
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:], strict=False))
    if abs(area) < 1e-12:
        raise ValueError("板框面积为零")
    if envelope is None:
        _objects, points, radius = _geometry(board, target)
    else:
        x0, y0, x1, y1 = envelope
        points, radius = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], 0.0
    required = margin + radius
    result = []
    sign = 1 if area > 0 else -1
    for a, b in zip(ring, ring[1:], strict=False):
        length = math.dist(a, b)
        if length < 1e-12:
            continue
        nx, ny = sign * (a[1] - b[1]) / length, sign * (b[0] - a[0]) / length
        if any(nx * (p[0] - a[0]) + ny * (p[1] - a[1]) < -1e-8 for p in ring):
            raise ValueError("凹板框暂不支持可靠的最短平移")
        bound = max(required + 1e-6 - nx * (p[0] - a[0]) - ny * (p[1] - a[1]) for p in points)
        result.append((nx, ny, bound))
    if len(result) < 3:
        raise ValueError("板框几何不足，无法证明安全平移")
    return result


@pytest.mark.parametrize('reverse', [False, True])
def test_cached_outline_constraints_match_exhaustive_and_observe_edits(reverse):
    from dfm_agent.fix import silk_move
    from dfm_agent.models import Text

    ring = [(10 * math.cos(i * math.tau / 96), 10 * math.sin(i * math.tau / 96)) for i in range(96)]
    ring += [ring[0], ring[0]]  # Closing and zero-length edges are retained.
    if reverse:
        ring.reverse()
    board = Board(board_outline=[ring], texts=[Text(3, (1., 2.), 'ABC', .1, .5)],
                  tracks=[Track(.1, 3, '', [(0., 0.), (1., 1.)])])
    silk_move._convex_planes.cache_clear()
    for target in ('text:0', 'track:0'):
        for margin in (0., .1, .100000001):
            for envelope in (None, (-1., -1., 1., 1.), (9.99999999, 0., 10., .1)):
                assert silk_move._constraints(board, target, margin, envelope) == _legacy_outline_constraints(
                    board, target, margin, envelope)
    assert silk_move._convex_planes.cache_info().misses == 1
    assert silk_move._convex_planes.cache_info().hits == 17
    # In-place path/point edits must invalidate even with the same Board identity.
    board.board_outline[0][:] = [[0., 0.], [10., 0.], [10., 10.], [0., 10.], [0., 0.]]
    for corner in (10., 11.):
        board.board_outline[0][1][0] = corner
        assert silk_move._constraints(board, 'text:0', .1) == _legacy_outline_constraints(board, 'text:0', .1)
    assert silk_move._convex_planes.cache_info().misses == 3
    # Concave, degenerate, open and multi-ring rejection must match as well.
    for outline in ([[[0., 0.], [2., 0.], [1., 1.], [2., 2.], [0., 2.], [0., 0.]]],
                    [[(0., 0.), (1., 0.), (0., 0.)]], [[(0., 0.), (1., 0.)]],
                    [ring, [(0., 0.), (1., 0.), (0., 1.), (0., 0.)]]):
        board.board_outline = outline
        with pytest.raises(ValueError) as old:
            _legacy_outline_constraints(board, 'text:0', .1)
        with pytest.raises(ValueError) as new:
            silk_move._constraints(board, 'text:0', .1)
        assert str(new.value) == str(old.value)
        misses = silk_move._convex_planes.cache_info().misses
        with pytest.raises(ValueError, match=str(old.value)):
            silk_move._constraints(board, 'text:0', .1)
        assert silk_move._convex_planes.cache_info().misses == misses


def test_rounded_outline_plan_and_apply_match_exhaustive_constraints(monkeypatch):
    from dfm_agent.fix import apply_plan, plan, silk_move
    from dfm_agent.models import Text

    ring = [(10 * math.cos(i * math.tau / 24), 10 * math.sin(i * math.tau / 24)) for i in range(24)]
    ring.append(ring[0])
    board = Board(board_outline=[ring], texts=[Text(3, (9., 0.), 'ABC', .05, .5),
                                             Text(3, (0., 0.), 'R', .1, .5)])
    proposed = plan(board)
    fixed, result = apply_plan(board, proposed)
    monkeypatch.setattr(silk_move, '_constraints', _legacy_outline_constraints)
    expected = plan(board)
    expected_board, expected_result = apply_plan(board, expected)
    assert proposed == expected
    assert result == expected_result
    assert fixed.to_dict() == expected_board.to_dict()


def _legacy_shortest_translation(constraints):
    candidates = [(0.0, 0.0)]
    for nx, ny, bound in constraints:
        candidates.append((nx * bound, ny * bound))
    for i, (nx, ny, bound) in enumerate(constraints):
        for mx, my, other in constraints[:i]:
            det = nx * my - ny * mx
            if abs(det) > 1e-12:
                candidates.append(((bound * my - ny * other) / det, (nx * other - bound * mx) / det))
    feasible = [(dx, dy) for dx, dy in candidates
                if all(nx * dx + ny * dy >= bound - 1e-10 for nx, ny, bound in constraints)]
    if not feasible:
        raise ValueError("对象尺寸与板框边距约束无可行平移")
    return min(feasible, key=lambda delta: math.hypot(*delta))


@pytest.mark.parametrize('seed', range(12))
def test_shortest_translation_preserves_exhaustive_candidate_and_tie_order(seed):
    from dfm_agent.fix.silk_move import _shortest_translation

    rng = random.Random(seed)
    cases = [[], [(0., 0., 1.)], [(1., 0., 1.), (-1., 0., 1.)],
             [(1., 0., 1.), (0., 1., 1.), (1., 0., 1.)]]
    cases += [[(1., 0., bound), (1., 1e-13, bound), (0., 1., -1.)]
              for bound in (-1e-10, 0., 1e-10, 1.001e-10, 1.)]
    for count in (3, 12, 48):
        normals = [(math.cos(i * math.tau / count), math.sin(i * math.tau / count)) for i in range(count)]
        for offset in (0., 1., 10.):
            cases.append([(nx, ny, nx * offset - rng.uniform(.1, 3.)) for nx, ny in normals])
        cases.append([(nx, ny, rng.uniform(-2., 2.)) for nx, ny in normals])
    for constraints in cases:
        rng.shuffle(constraints)
        try:
            expected = _legacy_shortest_translation(constraints)
        except ValueError as error:
            with pytest.raises(ValueError, match=str(error)):
                _shortest_translation(constraints)
        else:
            assert _shortest_translation(constraints) == expected


def test_rounded_plan_and_apply_match_exhaustive_translation(monkeypatch):
    from dfm_agent.fix import apply_plan, plan, silk_move
    from dfm_agent.models import Text

    ring = [(10 * math.cos(i * math.tau / 64), 10 * math.sin(i * math.tau / 64)) for i in range(64)]
    ring.append(ring[0])
    board = Board(board_outline=[ring], texts=[Text(3, (9., 3.), 'ABC', .05, .5),
                                             Text(3, (0., 0.), 'R', .1, .5)])
    proposed = plan(board)
    fixed, result = apply_plan(board, proposed)
    monkeypatch.setattr(silk_move, '_shortest_translation', _legacy_shortest_translation)
    expected = plan(board)
    expected_board, expected_result = apply_plan(board, expected)
    assert proposed == expected
    assert result == expected_result
    assert fixed.to_dict() == expected_board.to_dict()


@pytest.mark.parametrize('reverse', [False, True])
def test_rounded_outline_full_check_matches_exhaustive_containment(reverse, monkeypatch):
    from dfm_agent.models import CopperPolygon
    from dfm_agent.rules import engine

    ring = [(10 * math.cos(i * math.tau / 96), 10 * math.sin(i * math.tau / 96)) for i in range(96)]
    ring.append(ring[0])
    if reverse:
        ring.reverse()
    board = Board(board_outline=[ring, [(0., 0.), (1., 0.), (0., 1.), (0., 0.)]])
    for delta in (-1e-8, -1e-12, 0., 1e-12, 1e-8, .1):
        board.tracks.append(Track(.1, 1, 'A', [(10. + delta, 0.), (9., 1.)]))
        board.copper_polygons.append(CopperPolygon('A', 1, [[(10. + delta, 0.), (9., 1.), (9., -1.)]]))
    actual = engine.check(board)
    monkeypatch.setattr(engine._PreparedCopper, 'inside', lambda self, point: engine._inside(point, self.rings))
    assert actual == engine.check(board)
    board.board_outline[0][1] = (8., 0.)
    expected = engine.check(board)
    monkeypatch.undo()
    assert engine.check(board) == expected


@pytest.mark.parametrize('value', [math.nan, math.inf, -math.inf, 1e150])
def test_nearest_segment_seeding_retains_unusual_arithmetic(value):
    from dfm_agent.rules.engine import _nearest_segment, _segment_box, _segment_distance

    edges = [((float(i), 0.), (float(i), 1.)) for i in range(40)]
    edges.insert(0, ((0., 0.), (value, 1.)))
    a, b = (2., 2.), (3., 3.)
    distances = [_segment_distance(a, b, c, d) for c, d in edges]
    expected = min(range(len(edges)), key=distances.__getitem__)
    index, distance = _nearest_segment(a, b, edges, [_segment_box(*edge) for edge in edges])
    assert index == expected
    assert distance == distances[expected] or math.isnan(distance) and math.isnan(distances[expected])


@pytest.mark.parametrize('seed', range(8))
def test_large_fill_distance_tree_matches_exhaustive_geometry(seed):
    from dfm_agent.rules.engine import (
        _copper_rings,
        _inside,
        _point_segment,
        _PreparedCopper,
        _segment_polygon_distance,
    )

    rng = random.Random(seed)
    ring = [(10 * math.cos(i * math.tau / 96), 10 * math.sin(i * math.tau / 96)) for i in range(96)]
    # A hole, disconnected part, repeated vertices and self intersections all
    # retain the original containment and exact distance arithmetic.
    values = [[ring], [ring, [(x / 2, y / 2) for x, y in ring]],
              [ring, [(20., 20.), (22., 20.), (20., 22.)]],
              [ring[::2] + ring[1::2] + [ring[0], ring[0]]]]
    points = [(rng.uniform(-25, 25), rng.uniform(-25, 25)) for _ in range(25)]
    points += [(10. + gap, 0.) for gap in (-1e-8, 0., 1e-12, .999e-8, 1.001e-8)]
    for value in values:
        copper = _PreparedCopper(_copper_rings(value))
        for point in points:
            expected = (0. if _inside(point, copper.rings) else
                        min(_point_segment(point, a, b) for a, b in copper.edges))
            assert copper.point_distance(point) == expected
        for a, b in zip(points, points[1:], strict=False):
            assert copper.segment_distance(a, b) == _segment_polygon_distance(a, b, copper.rings)
        assert copper.distance_index is not None


def test_nearest_tree_retains_ties_and_observes_in_place_edits():
    from dfm_agent.rules.engine import _nearest_segment, _segment_box, _segment_distance

    # The first minimum is deliberately in the farther-first tree branch.
    edges = [((1., -1.), (1., 1.)), ((-1., -1.), (-1., 1.))]
    edges += [((float(i), 10.), (float(i), 11.)) for i in range(100)]
    for delta in (0., 1e-12, -1e-12):
        edges[0] = ((1. + delta, -1.), (1. + delta, 1.))
        a = b = (0., 0.)
        distances = [_segment_distance(a, b, c, d) for c, d in edges]
        expected = min(range(len(edges)), key=distances.__getitem__)
        assert _nearest_segment(a, b, edges, [_segment_box(*e) for e in edges]) == (expected, distances[expected])


def test_distance_tree_prunes_distant_edges_without_changing_predicates(monkeypatch):
    from dfm_agent.rules import engine

    ring = [(10 * math.cos(i * math.tau / 2048), 10 * math.sin(i * math.tau / 2048)) for i in range(2048)]
    copper = engine._PreparedCopper(engine._copper_rings(ring))
    original = engine._point_segment
    point = (11., 0.)
    expected = min(original(point, a, b) for a, b in copper.edges)
    calls = []

    def counted(*args):
        calls.append(args)
        return original(*args)

    monkeypatch.setattr(engine, '_point_segment', counted)
    assert copper.point_distance(point) == expected
    assert len(calls) < 64  # Structural bound; independent of machine speed.


@pytest.mark.parametrize('value', [math.nan, math.inf, -math.inf, 1e150])
def test_large_fill_distance_tree_retains_exceptional_query_arithmetic(value):
    from dfm_agent.rules import engine

    ring = [(10 * math.cos(i * math.tau / 64), 10 * math.sin(i * math.tau / 64)) for i in range(64)]
    copper = engine._PreparedCopper(engine._copper_rings(ring))
    point = (value, 0.)
    # HEAD starts at inf and folds min(best, value); NaN therefore stays inf.
    expected = 0. if copper.inside(point) else math.inf
    if expected:
        for (a, b), bound in zip(copper.edges, copper.boxes, strict=True):
            if engine._box_distance((*point, *point), bound) <= expected + 1e-8:
                expected = min(expected, engine._point_segment(point, a, b))
    actual = copper.point_distance(point)
    assert actual == expected or math.isnan(actual) and math.isnan(expected)
    expected = engine._segment_polygon_distance(point, (11., 1.), copper.rings)
    actual = copper.segment_distance(point, (11., 1.))
    assert actual == expected or math.isnan(actual) and math.isnan(expected)


def test_geometry_copy_retains_mutable_isolation_and_cross_field_aliases():
    from copy import deepcopy

    from dfm_agent.fix.apply import _copy_board
    from dfm_agent.fix.planner import _geometry_copy_memo
    from dfm_agent.models import CopperPolygon

    points = [(0., 0.), (2., 0.), (0., 2.), (0., 0.)]
    mutable = [[0., 0.], [1., 1.]]
    board = Board(board_outline=[points], tracks=[Track(.1, 1, 'A', points)],
                  copper_polygons=[CopperPolygon('A', 1, [points, mutable])],
                  pours=[dict(points=points, fill_points=[points, mutable])])
    board.extra_alias = points
    for cloned in (_copy_board(board), deepcopy(board, _geometry_copy_memo(board))):
        assert vars(cloned) == vars(deepcopy(board))
        copied = cloned.board_outline[0]
        assert copied is cloned.tracks[0].points is cloned.extra_alias
        assert copied is cloned.copper_polygons[0].rings[0] is cloned.pours[0]['fill_points'][0]
        copied.append((3., 3.))
        cloned.copper_polygons[0].rings[1][0][0] = 9.
        assert len(points) == 4 and mutable[0][0] == 0.


def test_nested_pour_copy_seeds_numeric_leaves_and_preserves_aliases():
    from copy import deepcopy

    from dfm_agent.fix.apply import _copy_board
    from dfm_agent.fix.planner import _geometry_copy_memo

    class Coordinate(tuple):
        pass

    ring = [(0., 0.), (1., 0.), (0., 0.)]
    unusual = [Coordinate((2., 3.)), [4., 5.]]
    rings = [ring, unusual, ring]
    board = Board(pours=[dict(points=rings, fill_points=[rings, [ring]])])
    board.alias = ring
    memo = _geometry_copy_memo(board)
    assert memo[id(ring)] == ring and memo[id(ring)] is not ring
    assert id(unusual) not in memo and id(rings) not in memo
    for cloned in (_copy_board(board), deepcopy(board, memo)):
        assert vars(cloned) == vars(deepcopy(board))
        pour = cloned.pours[0]
        assert pour['points'] is pour['fill_points'][0]
        assert pour['points'][0] is pour['points'][2] is pour['fill_points'][1][0] is cloned.alias
        assert pour['points'][0] is not ring
        assert type(pour['points'][1][0]) is Coordinate
        assert pour['points'][1][0] is not unusual[0]
        pour['points'][1][1][0] = 99.
        assert unusual[1][0] == 4.


def test_nested_pour_copy_retains_container_cycles():
    from copy import deepcopy

    from dfm_agent.fix.planner import _geometry_copy_memo

    cycle = []
    cycle.append(cycle)
    board = Board(pours=[dict(points=cycle)])
    cloned = deepcopy(board, _geometry_copy_memo(board))
    assert cloned.pours[0]['points'][0] is cloned.pours[0]['points']
    assert cloned.pours[0]['points'] is not cycle


@pytest.mark.parametrize('seed', range(5))
def test_point_boundary_index_matches_original_complete_minimum(seed):
    from dfm_agent.rules.engine import _point_boundary_distance, _point_segment, _segment_box

    rng = random.Random(seed)
    edges = [(tuple(rng.uniform(-10, 10) for _ in range(2)),
              tuple(rng.uniform(-10, 10) for _ in range(2))) for _ in range(96)]
    edges += [((0., 0.), (0., 0.))] * 2
    for selected in ([], edges[:4], edges):
        boxes = [_segment_box(a, b) for a, b in selected]
        for point in [(0., 0.), (1e-12, 0.), (100., 100.), (math.inf, 0.), (math.nan, 0.)]:
            expected = min((_point_segment(point, a, b) for a, b in selected), default=math.inf)
            actual = _point_boundary_distance(point, selected, boxes)
            assert actual == expected or math.isnan(actual) and math.isnan(expected)


@pytest.mark.parametrize('seed', range(5))
def test_envelope_constraints_preserve_complete_corner_arithmetic(seed):
    from dfm_agent.fix.silk_move import _constraints
    from dfm_agent.models import Text

    rng = random.Random(seed)
    ring = [(10 * math.cos(i * math.tau / 64), 10 * math.sin(i * math.tau / 64)) for i in range(64)]
    ring.append(ring[0])
    board = Board(board_outline=[ring], texts=[Text(3, (0., 0.), 'R', .1, .5)])
    for _ in range(50):
        x, y = rng.uniform(-20, 20), rng.uniform(-20, 20)
        envelope = (x, y, x + rng.random(), y + rng.random())
        for margin in (0., .1, .100000001):
            assert _constraints(board, 'text:0', margin, envelope) == _legacy_outline_constraints(
                board, 'text:0', margin, envelope)


@pytest.mark.parametrize('seed', range(8))
def test_via_proof_index_matches_complete_scan_and_observes_edits(seed, monkeypatch):
    from dfm_agent.fix import via_clearance
    from dfm_agent.rules.engine import _inside, _point_segment, load_rules

    rng = random.Random(seed)
    ring = [(10 * math.cos(i * math.tau / 64), 10 * math.sin(i * math.tau / 64)) for i in range(64)]
    ring.append(ring[0])
    board = Board(board_outline=[ring])
    for _ in range(60):
        points = [(rng.uniform(-12, 12), rng.uniform(-12, 12)) for _ in range(rng.choice([0, 1, 2, 4]))]
        board.tracks.append(Track(rng.choice([0., .1, .5]), rng.choice([1, 2, 3, None]),
                                  rng.choice(['', 'A', 'B']), points))
    board.pads = [Pad('B', 1, (0., 0.), 'POLY')]
    board.vias = [Via(.2, .4, 'A', (x, y), 1) for x, y in [(0., 0.), (9.9, 0.), (20., 20.)]]
    selected = load_rules()[1]
    for edit in range(4):
        if edit == 1:
            board.tracks[0].points[:] = [(0., 0.), (1., 0.)]
            board.tracks[0].net, board.tracks[0].layer = 'B', 1
        elif edit == 2:
            board.tracks[0].width = 20.
            board.board_outline[0][0] = (11., 0.)
        elif edit == 3:
            board.tracks[0].points[0] = (math.nan, 0.)
        for index in range(len(board.vias)):
            for diameter in (.4, .8, 1.2):
                actual = via_clearance.via_resize_reason(board, index, diameter, selected)
                with monkeypatch.context() as patch:
                    patch.setattr(via_clearance, '_near_tracks', lambda board, point, margin: enumerate(board.tracks))
                    patch.setattr(via_clearance, '_point_boundary_distance',
                                  lambda point, edges, boxes, tree: min(
                                      (_point_segment(point, a, b) for a, b in edges), default=math.inf))
                    patch.setattr(via_clearance._PreparedCopper, 'inside',
                                  lambda self, point: _inside(point, self.rings))
                    assert via_clearance.via_resize_reason(board, index, diameter, selected) == actual


def test_via_proof_index_preserves_threshold_neighbors_and_first_failure(monkeypatch):
    from dfm_agent.fix import via_clearance
    from dfm_agent.rules.engine import load_rules

    selected = load_rules()[1]
    clearance = next(r['threshold_mm'] for r in selected if r['kind'] == 'clearance')
    for delta in (-1e-8, -1e-12, 0., 1e-12, 1e-8):
        y = .4 + clearance + via_clearance.CLEARANCE_MARGIN_MM + delta
        board = Board(vias=[Via(.2, .4, 'A', (0., 0.))],
                      tracks=[Track(.4, 1, 'B', [(-1., y), (1., y)])] * 2)
        actual = via_clearance.via_resize_reason(board, 0, .4, selected)
        with monkeypatch.context() as patch:
            patch.setattr(via_clearance, '_near_tracks', lambda board, point, margin: enumerate(board.tracks))
            assert actual == via_clearance.via_resize_reason(board, 0, .4, selected)


@pytest.mark.parametrize('seed', range(8))
def test_polygon_pair_index_retains_complete_check_and_finding_order(seed, monkeypatch):
    from dfm_agent.models import CopperPolygon
    from dfm_agent.rules import engine

    rng = random.Random(seed)
    board = Board()
    for _ in range(30):
        x, y = rng.uniform(-4, 4), rng.uniform(-4, 4)
        ring = [(x, y), (x + 1., y), (x + 1., y + 1.), (x, y + 1.)]
        board.copper_polygons.append(CopperPolygon(rng.choice(['', 'A', 'B']), rng.choice([1, 2, 12]), [ring]))
    for delta in (-1e-8, -1e-12, 0., 1e-12, 1e-8):
        board.tracks.append(Track(.2, 1, 'A', [(0., 1. + delta), (1., 1. + delta)]))
        board.pads.append(Pad('B', 1, (1., 1.), 'POLY', 1., 1.,
                              polygon=[(0., 0.), (1., 0.), (1., 1.), (0., 1.)]))
    actual = engine.check(board)
    monkeypatch.setattr(engine._PolygonIndex, 'query', lambda self, box, margin=0.: range(len(self.boxes)))
    assert engine.check(board) == actual


@pytest.mark.parametrize('value', [math.nan, math.inf, -math.inf, 1e150])
def test_polygon_pair_index_falls_back_for_exceptional_bounds(value):
    from dfm_agent.rules.engine import _PolygonIndex

    assert list(_PolygonIndex([(value, 0., value, 1.)]).query((0., 0., 1., 1.))) == [0]
    index = _PolygonIndex([(0., 0., 1., 1.)])
    assert list(index.query((value, 0., value, 1.))) == [0]
    assert list(index.query((0., 0., 1., 1.), value)) == [0]


@pytest.mark.parametrize('limit', [0., 1e-9, .1, 2., -1., math.inf, math.nan])
def test_native_line_pair_fast_path_keeps_exact_relevant_minimum(limit):
    from dfm_agent.rules.engine import _segment_distance, _TrackSegments

    a = ((0., 0.), (1., 0.))
    for offset in (0., 1e-12, .05, .100000001, 100.):
        for b in [((0., offset), (1., offset)), ((.5, offset), (.5, offset)),
                  ((.5, -offset), (.5, offset))]:
            expected = _segment_distance(*a, *b)
            actual = _TrackSegments([a]).distance(_TrackSegments([b]), limit)
            if expected <= limit or not math.isfinite(limit) or limit < 0:
                assert actual == expected
            else:
                assert actual > limit


@pytest.mark.parametrize('chain', [False, True])
@pytest.mark.parametrize('blocked', [False, True])
def test_jog_trial_reuse_preserves_every_suggestion_field(chain, blocked, monkeypatch):
    from dfm_agent.fix import suggestions
    from dfm_agent.rules.engine import check, load_rules
    from tests.test_fix_jog_moves import board as jog_board
    from tests.test_fix_jog_moves import chain_board

    board = chain_board() if chain else jog_board()
    if blocked:
        board.tracks.extend([Track(.2, 1, 'C', [(2, 3.6), (8, 3.6)]),
                             Track(.2, 1, 'D', [(2, 4.6), (8, 4.6)])])
    selected = load_rules()[1]
    violations = check(board)['violations']
    actions = [dict(action='manual_review', reason='manual') for _ in violations]
    calls = []
    original = suggestions._track_reference_gap

    def counted(*args):
        calls.append(None)
        return original(*args)

    monkeypatch.setattr(suggestions, '_track_reference_gap', counted)
    actual = suggestions.manual_suggestions(board, violations, actions, selected)
    fast_calls = len(calls)
    calls.clear()

    def exhaustive(track, reference, copper):
        return lambda points: counted(type(track)(track.width, track.layer, track.net, points), reference, copper)

    monkeypatch.setattr(suggestions, '_memoized_gap', exhaustive)
    assert suggestions.manual_suggestions(board, violations, actions, selected) == actual
    assert fast_calls < len(calls)


@pytest.mark.parametrize('seed', range(6))
def test_via_polygon_candidates_and_distance_reuse_match_complete_proof(seed, monkeypatch):
    from dfm_agent.fix import via_clearance as proof
    from dfm_agent.models import CopperPolygon
    from dfm_agent.rules.engine import _prepared_copper, load_rules

    rng = random.Random(seed)
    board = Board(vias=[Via(.2, .4, 'A', (x, 0.)) for x in (0., 1., 10.)])
    for _ in range(40):
        x, y = rng.uniform(-15, 15), rng.uniform(-15, 15)
        ring = [(x, y), (x + 1., y), (x + 1., y + 1.), (x, y)]
        board.copper_polygons.append(CopperPolygon(rng.choice(['', 'A', 'B']),
                                                   rng.choice([1, 2, 12, None]), [ring]))
    board.copper_polygons += [CopperPolygon('B', 1, []),
                              CopperPolygon('B', 1, [[(-1., -.01), (1., -.01), (1., .01), (-1., -.01)]])]
    selected = load_rules()[1]

    @proof.clearance_transaction
    def evaluate():
        return [proof.via_resize_reason(board, i, diameter, selected)
                for _ in range(2) for i in range(3) for diameter in (.4, .8)]

    for edit in range(3):
        if edit == 1:
            board.copper_polygons.reverse()
        elif edit == 2:
            board.copper_polygons[0].rings[:] = [[(100., 100.), (101., 100.), (100., 101.)]]
            board.vias[0].xy = (100., 100.)
        actual = evaluate()
        with monkeypatch.context() as patch:
            patch.setattr(proof, '_near_polygons', lambda board, *args: enumerate(board.copper_polygons))
            patch.setattr(proof, '_polygon_point_distance',
                          lambda value, point, limit=None: _prepared_copper(value).point_distance(point))
            assert evaluate() == actual


def test_via_polygon_broad_phase_prunes_far_fills_and_keeps_invalid_order():
    from dfm_agent.fix import via_clearance as proof
    from dfm_agent.models import CopperPolygon

    board = Board(copper_polygons=[CopperPolygon('B', 1, [[(i, 100.), (i + 1., 100.), (i, 101.)]])
                                  for i in range(100)])
    board.copper_polygons[7].rings = []
    board.copper_polygons[20].rings = [[(0., 0.), (1., 0.), (0., 1.)]]

    @proof.clearance_transaction
    def evaluate():
        for poly in board.copper_polygons:
            proof._geometry(poly.rings)
        assert [i for i, _ in proof._near_polygons(board, (0., 0.), .1)] == [7, 20]
        assert len(list(proof._near_polygons(board, (math.nan, 0.), .1))) == 100
        assert len(list(proof._near_polygons(board, (0., 0.), math.inf))) == 100

    evaluate()


@pytest.mark.parametrize('seed', range(5))
def test_neck_distance_reuse_preserves_complete_scan_and_observes_edits(seed, monkeypatch):
    from dfm_agent.fix import track_neck as neck
    from dfm_agent.rules.engine import _segment_distance, load_rules

    rng = random.Random(seed)
    board = Board(tracks=[Track(.2, 1, 'A', [(0., 0.), (1., 0.)])])
    for _ in range(50):
        board.tracks.append(Track(.2, 1, 'B',
                                  [[rng.uniform(-3, 3), rng.uniform(-3, 3)] for _ in range(4)]))
    thresholds = neck._thresholds(load_rules()[1])
    neck._cached_segment_distance.cache_clear()
    for edit in range(3):
        if edit == 1:
            board.tracks[1].points[0][0] = 100.
            board.tracks[2].width = .8
        elif edit == 2:
            board.tracks[0].points[0] = (2., 0.)
            board.tracks[1].net = 'A'
        actual = list(neck._copper(board, 0, thresholds))
        assert list(neck._copper(board, 0, thresholds)) == actual
        with monkeypatch.context() as patch:
            patch.setattr(neck, '_segment_distance', _segment_distance)
            assert list(neck._copper(board, 0, thresholds)) == actual
    assert neck._cached_segment_distance.cache_info().hits > 0


@pytest.mark.parametrize('reverse', [False, True])
def test_lazy_silk_gate_matches_all_original_constraints(reverse, monkeypatch):
    from dfm_agent.fix import silk_move as silk
    from dfm_agent.models import Text

    rng = random.Random(314)
    ring = [(10 * math.cos(i * math.tau / 64), 10 * math.sin(i * math.tau / 64)) for i in range(64)]
    ring.append(ring[0])
    if reverse:
        ring.reverse()
    board = Board(board_outline=[ring], texts=[Text(3, (0., 0.), 'R', .1, .5)])
    for _ in range(100):
        board.texts[0].xy = (rng.uniform(-12, 12), rng.uniform(-12, 12))
        actual = silk.text_move_reason(board, 'text:0', .1, .1)
        with monkeypatch.context() as patch:
            patch.setattr(silk, '_constraint_values', _legacy_outline_constraints)
            assert silk.text_move_reason(board, 'text:0', .1, .1) == actual


@pytest.mark.parametrize('seed', range(8))
def test_neck_minimum_bound_preserves_cap_and_first_overlap(seed):
    from dfm_agent.fix import track_neck as neck
    from dfm_agent.rules.engine import load_rules

    rng = random.Random(seed)
    board = Board(tracks=[Track(.2, 1, 'A', [(0., 0.), (1., 0.)])])
    for _ in range(80):
        board.tracks.append(Track(rng.uniform(0., .8), 1, 'B',
                                  [tuple(rng.uniform(-20, 20) for _ in range(2)) for _ in range(4)]))
    thresholds = neck._thresholds(load_rules()[1])
    exhaustive = list(neck._copper(board, 0, thresholds))
    pruned = list(neck._copper(board, 0, thresholds, minimum=True))
    assert min(2 * (d - t - neck.CLEARANCE_MARGIN_MM) for d, t, _ in exhaustive) == min(
        2 * (d - t - neck.CLEARANCE_MARGIN_MM) for d, t, _ in pruned)
    assert next((label for d, _, label in exhaustive if d < -1e-12), None) == next(
        (label for d, _, label in pruned if d < -1e-12), None)


@pytest.mark.parametrize('hole', [False, True])
def test_via_threshold_edge_query_keeps_exact_failure_distance(hole):
    from dfm_agent.fix import via_clearance as proof
    from dfm_agent.rules.engine import _prepared_copper

    ring = [(10 * math.cos(i * math.tau / 96), 10 * math.sin(i * math.tau / 96)) for i in range(96)]
    value = [ring, [(x / 2, y / 2) for x, y in ring]] if hole else [ring]
    for x in (0., 4.9, 5., 5.01, 9.99, 10., 10.1, 11., 100.):
        for limit in (0., .1 - 1e-12, .1, .1 + 1e-12, 1., math.inf):
            point = (x, 0.)
            expected = _prepared_copper(value).point_distance(point)
            actual = proof.clearance_transaction(
                lambda point=point, limit=limit: proof._polygon_point_distance(value, point, limit))()
            if expected <= limit:
                assert actual == expected
            else:
                assert actual > limit


@pytest.mark.parametrize('slot', [False, True])
def test_drill_boundary_cache_preserves_all_fields_after_edits(slot, monkeypatch):
    from dfm_agent.rules import drill, engine

    pad = Pad('A', 1, (.1, .1), 'RECT', 1., 1., hole=.4)
    if slot:
        pad.hole_shape = 'SLOT'
        pad.hole_width_mm, pad.hole_height_mm = .4, 1.2
        pad.hole_rotation_degrees = 35.
    board = Board(pads=[pad], board_outline=[[(0., 0.), (10., 0.), (10., 10.), (0., 10.), (0., 0.)]])
    rules = {r['kind']: r for r in engine.load_rules()[1]}
    original = drill._nearest_segment
    calls = []

    def counted(*args):
        calls.append(None)
        return original(*args)

    monkeypatch.setattr(drill, '_nearest_segment', counted)
    token = engine._fill_geometry_cache.set({})
    try:
        for edit in range(5):
            if edit == 1:
                pad.xy = (9.9, 9.9)
            elif edit == 2:
                pad.hole = .8
                if slot:
                    pad.hole_rotation_degrees = 90.
            elif edit == 3:
                board.board_outline[0][1] = (11., 0.)
            elif edit == 4:
                rules['drill_edge'] = dict(rules['drill_edge'], severity='warning')
            actual = drill.violations(board, rules)
            count = len(calls)
            assert drill.violations(board, rules) == actual
            assert len(calls) == count
            fresh = engine._fill_geometry_cache.set(None)
            try:
                assert drill.violations(board, rules) == actual
                assert len(calls) > count
            finally:
                engine._fill_geometry_cache.reset(fresh)
    finally:
        engine._fill_geometry_cache.reset(token)


@pytest.mark.parametrize('seed', range(8))
def test_pad_resize_bounds_match_exact_gap_gate(seed, monkeypatch):
    from dfm_agent.fix import pad_clearance

    rng = random.Random(seed)
    board = Board()
    for i in range(25):
        board.pads.append(Pad(str(i % 3), 1, (rng.uniform(-5, 5), rng.uniform(-5, 5)),
                              width=rng.uniform(.1, 2), height=rng.uniform(.1, 2),
                              shape=rng.choice(['RECT', 'ROUND', 'OVAL', 'CUSTOM']),
                              rotation_degrees=rng.uniform(-180, 180)))
        board.tracks.append(Track(.2, 1, str(i % 3),
                                  [(rng.uniform(-5, 5), rng.uniform(-5, 5)) for _ in range(3)]))
        board.vias.append(Via(.2, .5, str(i % 3), (rng.uniform(-5, 5), rng.uniform(-5, 5))))
    trials = [(i, clearance) for i in range(5) for clearance in (0., .1, 1., math.inf, math.nan)]
    actual = [pad_clearance.pad_resize_has_clearance(board, i, .8, 1., c) for i, c in trials]
    monkeypatch.setattr(pad_clearance, '_box_distance', lambda a, b: 0.)
    assert actual == [pad_clearance.pad_resize_has_clearance(board, i, .8, 1., c) for i, c in trials]


@pytest.mark.parametrize('offset', [-1e-8, -1e-12, 0., 1e-12, 1e-8, 1., math.inf, math.nan])
def test_pad_resize_bounds_preserve_threshold_and_exceptional_coordinates(offset, monkeypatch):
    from dfm_agent.fix import pad_clearance

    board = Board(pads=[Pad('A', 1, (0., 0.), width=1., height=1., shape='RECT'),
                        Pad('B', 1, (1.1 + offset, 0.), width=1., height=1., shape='RECT')])
    actual = pad_clearance.pad_resize_has_clearance(board, 0, 1., 1., .1)
    monkeypatch.setattr(pad_clearance, '_box_distance', lambda a, b: 0.)
    assert actual == pad_clearance.pad_resize_has_clearance(board, 0, 1., 1., .1)


def test_shared_connectivity_matches_complete_signatures_after_edits():
    from copy import deepcopy

    from dfm_agent.fix.incremental import _same_connectivity, connectivity, resized

    board = Board(tracks=[Track(.2, 1, 'A', [(0., 0.), (1., 0.)])],
                  pads=[Pad('A', 1, (0., 0.), hole=.2)], vias=[Via(.2, .4, 'A', (0., 0.))])
    candidate = resized(board, dict(action='widen_track', target='track:0', after=.3))
    assert _same_connectivity(board, candidate)
    for collection, attr, value in [('tracks', 'net', 'B'), ('tracks', 'layer', 2),
                                    ('tracks', 'points', [[0., 0.], [2., 0.]]),
                                    ('vias', 'xy', (1., 0.)), ('pads', 'hole', .3)]:
        candidate = deepcopy(board)
        setattr(getattr(candidate, collection)[0], attr, value)
        assert _same_connectivity(board, candidate) == (connectivity(board) == connectivity(candidate))
    candidate.pads.clear()
    assert not _same_connectivity(board, candidate)


def test_outline_preparation_observes_nested_coordinate_edits(monkeypatch):
    from dfm_agent.rules import engine

    board = Board(tracks=[Track(.2, 1, 'A', [(1., 1.), (2., 1.)])],
                  board_outline=[[[0., 0.], [3., 0.], [3., 3.], [0., 3.], [0., 0.]]])
    original = engine._outline_prepared
    for value in (3., 1.5, 4.):
        board.board_outline[0][1][0] = value
        board.board_outline[0][2][0] = value
        actual = engine.check(board)
        monkeypatch.setattr(engine, '_outline_prepared', engine._PreparedCopper)
        assert engine.check(board) == actual
        monkeypatch.setattr(engine, '_outline_prepared', original)


def test_text_candidate_preserves_deepcopy_geometry_and_input(monkeypatch):
    from copy import deepcopy

    from dfm_agent.fix import silk_move
    from dfm_agent.models import Text

    board = Board(texts=[Text(3, (1., 2.), 'R1', width=.1, height=1., bbox_mm=[1., 2., 2., 3.])])
    original = deepcopy(board)
    expected = deepcopy(board)
    silk_move.apply_translation(expected, 'text:0', (.0254, 0.))
    monkeypatch.setattr(silk_move, 'text_move_reason', lambda *args: 'gate')
    candidate, _, reason = silk_move.evaluate_text_move(
        board, dict(target='text:0', after=[.0254, 0.]), [], (), [])
    assert reason == 'gate'
    assert vars(candidate.texts[0]) == vars(expected.texts[0])
    assert vars(board.texts[0]) == vars(original.texts[0])
    candidate.texts[0].bbox_mm[0] = 100.
    assert vars(board.texts[0]) == vars(original.texts[0])


@pytest.mark.parametrize('hole', [False, True])
def test_transaction_distances_match_complete_geometry_and_observe_later_edits(hole):
    from dfm_agent.fix.via_clearance import clearance_transaction
    from dfm_agent.rules import engine

    outer = [[0., 0.], [4., 0.], [4., 4.], [0., 4.], [0., 0.]]
    value = [outer, [(1., 1.), (3., 1.), (3., 3.), (1., 3.), (1., 1.)]] if hole else [outer]
    others = [[], [[(2., 2.), (2.5, 2.), (2., 2.5), (2., 2.)]]]
    others += [[[(4. + gap, 0.), (5., 0.), (5., 1.), (4. + gap, 0.)]]
               for gap in (-1e-8, 0., 1e-12, 1e-9, 1e-8)]

    @clearance_transaction
    def evaluate():
        copper = engine._prepared_copper(value)
        for _ in range(2):
            for other in others:
                prepared = engine._prepared_copper(other)
                assert copper.distance(prepared) == engine._polygon_distance(copper.rings, prepared.rings)
            # Reuse and then edit the same mutable query coordinates.
            a, b = [-1., 2.], [5., 2.]
            for x in (-1., -1., 2., 10., 10.):
                a[0] = x
                assert copper.segment_distance(a, b) == engine._segment_polygon_distance(a, b, copper.rings)

    evaluate()
    outer[1][0] = outer[2][0] = 8.
    evaluate()
